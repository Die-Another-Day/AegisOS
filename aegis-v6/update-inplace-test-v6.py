#!/usr/bin/env python3
"""In-place update test for AegisOS v6 (apt + signed patch bundles).

Boots a COPY of the shipped image in QEMU (serial console) and proves
the 2026-12-12 in-place updater end to end, with all fixtures served
from the host at 10.0.2.2:18082 (sandbox guests have no egress):

  * Fake Debian repo (suite trixie-security) with aegis-test-dummy
    1.0 + 1.1. Guest installs 1.0; `check` must report 1 Debian
    update (1 security) AND the signed patch bundle; `apply` must
    upgrade the dummy to 1.1 AND apply the patch in place.
  * Signed 6.0.0 -> 6.0.1 patch bundle built by tools/make-patch.py
    (changes /usr/local/bin/aegis-status, post_apply restarts
    aegis.service), signed with a THROWAWAY test keypair. The guest
    updater is the real src/bin/aegis-update with only the baked
    public key swapped for the test key (installed directly, not via
    bootstrap — bootstrap delivery of the genuine updater is proven
    by bootstrap-test-v6.py). The real signing key is never used here.
  * Backup exists, /etc/aegis-version becomes 6.0.1, service active.
  * `rollback` restores the original file + 6.0.0 (apt dummy stays
    1.1 — apt updates are documented as not rolled back); a second
    rollback finds no backup.
  * Bad-signature bundle (signed with the wrong key) is rejected
    whole, nothing applied — with apt sources deliberately broken
    first, proving apt failure warns and continues to the patch step.
  * Tampered-payload bundle (valid signature, flipped file bytes) is
    rejected on hash mismatch, nothing applied.
  * Good bundle applies again after rollback (recovery).
  * A release with no bundle falls back to the streamed full image
    (STOP, staged .xz, version unchanged).
  * Offline check/apply fail gracefully (no traceback).

Usage: update-inplace-test-v6.py <image> <logfile>
"""
import hashlib
import io
import json
import os
import pty
import re
import select
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

IMG, LOG = sys.argv[1], sys.argv[2]
SRC = Path(__file__).resolve().parent
SERVE = Path("/tmp/aegis-inplace-test-serve")
PORT = 18082
HOST_URL = f"http://10.0.2.2:{PORT}"
MARKER = "AEGIS_6_0_1_TEST_MARKER"

if SERVE.exists():
    shutil.rmtree(SERVE)
SERVE.mkdir(parents=True)
WORK = SERVE / "work"
WORK.mkdir()


def sh(*args, **kw):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kw)


# --- Test keypairs (throwaway; never the real signing key) ------------------
for name in ("test", "wrong"):
    sh("openssl", "genpkey", "-algorithm", "ED25519",
       "-out", str(WORK / f"{name}-priv.pem"))
    sh("openssl", "pkey", "-in", str(WORK / f"{name}-priv.pem"),
       "-pubout", "-out", str(WORK / f"{name}-pub.pem"))

# Guest updater: genuine source, test public key baked in.
updater_src = (SRC / "src/bin/aegis-update").read_text()
test_pub = (WORK / "test-pub.pem").read_text()
updater_test, n = re.subn(r'PATCH_PUBKEY_PEM = """.*?"""',
                          'PATCH_PUBKEY_PEM = """' + test_pub + '"""',
                          updater_src, flags=re.S)
assert n == 1 and test_pub.strip() in updater_test
(SERVE / "aegis-update-test").write_text(updater_test)

# --- Patch bundles via the real builder -------------------------------------
old_tree, new_tree = WORK / "old-src", WORK / "new-src"
shutil.copytree(SRC / "src", old_tree)
shutil.copytree(SRC / "src", new_tree)
status = new_tree / "bin/aegis-status"
status.write_text(status.read_text() + f"\n# {MARKER}\n")
(new_tree / "VERSION").write_text("6.0.1\n")


def make_bundle(key, out):
    r = sh(sys.executable, str(SRC / "tools/make-patch.py"),
           "--old", str(old_tree), "--new", str(new_tree),
           "--from", "6.0.0", "--to", "6.0.1",
           "--key", str(key), "--out", str(out),
           "--post-apply", "systemctl restart aegis.service")
    print("[inplace-test] " + r.stdout.strip().splitlines()[0], flush=True)


make_bundle(WORK / "test-priv.pem", WORK / "bundle-good.tar.gz")
make_bundle(WORK / "wrong-priv.pem", WORK / "bundle-badsig.tar.gz")
# Tampered: genuine manifest+signature, flipped payload bytes.
with tarfile.open(WORK / "bundle-good.tar.gz") as t:
    members = {m.name: t.extractfile(m).read() for m in t.getmembers()}
members["files/usr/local/bin/aegis-status"] = b"#!/bin/sh\necho tampered\n"
with tarfile.open(WORK / "bundle-tampered.tar.gz", "w:gz") as t:
    for name, data in members.items():
        info = tarfile.TarInfo(name)
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))

# --- Fake Debian repo (trixie-security) --------------------------------------
repo = SERVE / "apt-repo"
pool = repo / "pool/main/a/aegis-test-dummy"
pool.mkdir(parents=True)
packages = []
for ver in ("1.0", "1.1"):
    pkgroot = WORK / f"dummy-{ver}"
    (pkgroot / "DEBIAN").mkdir(parents=True)
    (pkgroot / "usr/share/aegis-test-dummy").mkdir(parents=True)
    (pkgroot / "DEBIAN/control").write_text(
        f"Package: aegis-test-dummy\nVersion: {ver}\nArchitecture: amd64\n"
        f"Maintainer: AegisOS test <test@example.invalid>\n"
        f"Description: dummy package for updater tests\n")
    (pkgroot / "usr/share/aegis-test-dummy/version.txt").write_text(ver + "\n")
    for d in (pkgroot, pkgroot / "DEBIAN", pkgroot / "usr",
              pkgroot / "usr/share", pkgroot / "usr/share/aegis-test-dummy"):
        d.chmod(0o755)
    deb = pool / f"aegis-test-dummy_{ver}_amd64.deb"
    sh("dpkg-deb", "--build", "--root-owner-group", str(pkgroot), str(deb))
    data = deb.read_bytes()
    packages.append(
        f"Package: aegis-test-dummy\nVersion: {ver}\nArchitecture: amd64\n"
        f"Maintainer: AegisOS test <test@example.invalid>\n"
        f"Filename: pool/main/a/aegis-test-dummy/{deb.name}\n"
        f"Size: {len(data)}\nMD5sum: {hashlib.md5(data).hexdigest()}\n"
        f"SHA256: {hashlib.sha256(data).hexdigest()}\n"
        f"Description: dummy package for updater tests\n")
bindir = repo / "dists/trixie-security/main/binary-amd64"
bindir.mkdir(parents=True)
pkg_text = "\n".join(packages)
(bindir / "Packages").write_text(pkg_text)
rel = (f"Origin: AegisOS test\nLabel: AegisOS test\n"
       f"Suite: trixie-security\nCodename: trixie-security\n"
       f"Architectures: amd64\nComponents: main\n"
       f"MD5Sum:\n {hashlib.md5(pkg_text.encode()).hexdigest()} "
       f"{len(pkg_text)} main/binary-amd64/Packages\n"
       f"SHA256:\n {hashlib.sha256(pkg_text.encode()).hexdigest()} "
       f"{len(pkg_text)} main/binary-amd64/Packages\n")
(repo / "dists/trixie-security/Release").write_text(rel)

# --- Fake full image (fallback release v6.0.2) -------------------------------
raw = WORK / "fake.img"
raw.write_bytes(os.urandom(1024 * 1024))
sh("xz", "-k", "-f", str(raw))
xz_data = (WORK / "fake.img.xz").read_bytes()
xz_hash = hashlib.sha256(xz_data).hexdigest()
half = len(xz_data) // 2
sums = ""
for i, chunk in enumerate((xz_data[:half], xz_data[half:])):
    name = f"aegis-v6.img.xz.part-{i:02d}"
    (SERVE / name).write_bytes(chunk)
    sums += f"{hashlib.sha256(chunk).hexdigest()}  {name}\n"
(SERVE / "SHA256SUMS.txt").write_text(sums)

api_dir = SERVE / "repos/Die-Another-Day/AegisOS/releases"
api_dir.mkdir(parents=True)


def swap_patch(bundle_file):
    shutil.copyfile(bundle_file, SERVE / "v6.0.1-patch.tar.gz")
    size = (SERVE / "v6.0.1-patch.tar.gz").stat().st_size
    release = {"tag_name": "v6.0.1", "body": "Fake patch release.",
               "assets": [{"name": "v6.0.1-patch.tar.gz", "size": size,
                           "browser_download_url":
                               f"{HOST_URL}/v6.0.1-patch.tar.gz"}]}
    (api_dir / "latest").write_text(json.dumps(release))


def swap_full_image():
    assets = []
    for i in (0, 1):
        name = f"aegis-v6.img.xz.part-{i:02d}"
        assets.append({"name": name, "size": (SERVE / name).stat().st_size,
                       "browser_download_url": f"{HOST_URL}/{name}"})
    assets.append({"name": "SHA256SUMS.txt", "size": len(sums),
                   "browser_download_url": f"{HOST_URL}/SHA256SUMS.txt"})
    release = {"tag_name": "v6.0.2",
               "body": f"Fake release.\n\nCompressed .xz SHA256: {xz_hash}\n",
               "assets": assets}
    (api_dir / "latest").write_text(json.dumps(release))


swap_patch(WORK / "bundle-good.tar.gz")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(SERVE), **kw)

    def log_message(self, *a):
        pass


httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
print(f"[inplace-test] serving fixtures at {HOST_URL}", flush=True)

# --- Boot a copy --------------------------------------------------------------
TEST_IMG = IMG + ".test"
print(f"[inplace-test] booting a copy: {TEST_IMG}", flush=True)
shutil.copyfile(IMG, TEST_IMG)
logf = open(LOG, "wb", buffering=0)


def emit(b):
    logf.write(b)
    sys.stdout.buffer.write(b)
    sys.stdout.buffer.flush()


master, slave = pty.openpty()
q = subprocess.Popen(
    ["qemu-system-x86_64", "-m", "2048", "-machine", "pc", "-cpu", "qemu64",
     "-drive", f"file={TEST_IMG},format=raw,if=ide",
     "-netdev", "user,id=net0,hostfwd=tcp::18000-:8000",
     "-device", "e1000,netdev=net0",
     "-display", "none", "-serial", "stdio", "-monitor", "none"],
    stdin=slave, stdout=slave, stderr=slave, close_fds=True)
os.close(slave)
buf = b""


def wait_for(pat, timeout, label):
    global buf
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([master], [], [], 5)
        if r:
            try:
                data = os.read(master, 65536)
            except OSError:
                break
            if not data:
                break
            emit(data)
            buf += data
            if re.search(pat, buf):
                print(f"\n[inplace-test] MATCH {label}\n", flush=True)
                return True
        if q.poll() is not None:
            print(f"\n[inplace-test] QEMU EXITED rc={q.returncode}\n", flush=True)
            return False
    print(f"\n[inplace-test] TIMEOUT {label}: {pat}\n", flush=True)
    return False


def send(s):
    os.write(master, s.encode())
    time.sleep(1.0)


_drain_n = [0]


def drain(label, timeout=300):
    _drain_n[0] += 1
    m = f"INPDRAIN{_drain_n[0]}_{label}"
    send(f"echo {m}\n")
    pat = re.compile(m.encode() + rb"\r+\n.*?analyst@aegis", re.DOTALL)
    return wait_for(pat, timeout, f"drain {label}")


seg_start = [0]
checks = [0, 0]  # passed, total


def mark():
    seg_start[0] = len(buf)


def check(pat, label):
    global ok
    checks[1] += 1
    found = re.search(pat, buf[seg_start[0]:])
    print(f"[inplace-test] {'PASS' if found else 'FAIL'} {label}", flush=True)
    if found:
        checks[0] += 1
    ok = ok and bool(found)
    return bool(found)


def check_absent(pat, label):
    global ok
    checks[1] += 1
    found = re.search(pat, buf[seg_start[0]:])
    print(f"[inplace-test] {'PASS' if not found else 'FAIL'} {label} (absent)",
          flush=True)
    if not found:
        checks[0] += 1
    ok = ok and not found
    return not found


ok = True
SUDO = "echo secure | sudo -S"
API = f"AEGIS_API_BASE={HOST_URL}"
ok &= wait_for(rb"aegis login:", 600, "login prompt")
if ok:
    send("analyst\n")
    ok &= wait_for(rb"Password:", 60, "password prompt")
if ok:
    send("secure\n")
    ok &= wait_for(rb"analyst@aegis", 60, "shell prompt")
if ok:
    # Setup: test-key updater, fake apt repo, dummy 1.0 installed.
    mark()
    send(f"echo MARK_SETUP; curl -fsSL {HOST_URL}/aegis-update-test -o /tmp/aegis-update-test && {SUDO} install -m 755 /tmp/aegis-update-test /usr/local/bin/aegis-update && command -v openssl && openssl version; cat /etc/aegis-version; grep -c {MARKER} /usr/local/bin/aegis-status || echo MARKER_ABSENT_PRE; {SUDO} sh -c 'printf \"deb [trusted=yes] {HOST_URL}/apt-repo trixie-security main\\n\" > /etc/apt/sources.list; rm -f /etc/apt/sources.list.d/*'; {SUDO} apt-get update; {SUDO} apt-get install -y aegis-test-dummy=1.0; dpkg-query -W -f='DUMMY=${{Version}}\\n' aegis-test-dummy\n")
    ok &= drain("setup")
    check(rb"OpenSSL 3", "openssl present in shipped image")
    check(rb"6\.0\.0", "installed version 6.0.0")
    check(rb"MARKER_ABSENT_PRE", "patch marker absent before update")
    check(rb"DUMMY=1\.0", "dummy package 1.0 installed")
if ok:
    # check: both update kinds visible.
    mark()
    send(f"echo MARK_CHECK; {API} aegis-update check; echo CHECK_RC=$?\n")
    ok &= drain("check")
    check(rb"Debian updates: 1 available \(1 security\)",
          "check reports 1 Debian update (1 security)")
    check(rb"Update available: v6\.0\.1 \(signed patch bundle",
          "check reports signed patch bundle")
    check(rb"CHECK_RC=0", "check exit 0")
if ok:
    # Non-root apply/rollback refuse.
    mark()
    send("echo MARK_NOROOT; aegis-update apply; echo APPLY_NOROOT_RC=$?; aegis-update rollback; echo RB_NOROOT_RC=$?\n")
    ok &= drain("noroot")
    check(rb"APPLY_NOROOT_RC=2", "non-root apply refused exit 2")
    check(rb"RB_NOROOT_RC=2", "non-root rollback refused exit 2")
if ok:
    # apply: apt upgrade + patch in place.
    mark()
    send(f"echo MARK_APPLY; {SUDO} env {API} aegis-update apply; echo APPLY_RC=$?; cat /etc/aegis-version; grep -c {MARKER} /usr/local/bin/aegis-status; dpkg-query -W -f='DUMMY=${{Version}}\\n' aegis-test-dummy; {SUDO} ls /var/lib/aegis/backup/6.0.0/; systemctl is-active aegis.service\n")
    ok &= drain("apply")
    check(rb"Debian package updates installed", "apt step installed updates")
    check(rb"signature verified", "patch signature verified")
    check(rb"updated /usr/local/bin/aegis-status", "patch file applied")
    check(rb"post_apply: systemctl restart aegis\.service",
          "post_apply ran through allowlist")
    check(rb"AegisOS updated in place: 6\.0\.0 -> 6\.0\.1",
          "in-place update reported")
    check(rb"APPLY_RC=0", "apply exit 0")
    check(rb"6\.0\.1", "version file is 6.0.1")
    check(rb"DUMMY=1\.1", "dummy upgraded to 1.1 by apt step")
    check(rb"backup-manifest\.json", "backup manifest exists")
    check(rb"\nactive\r+\n", "aegis.service active after post_apply restart")
if ok:
    # rollback: file + version restored, apt dummy stays.
    mark()
    send(f"echo MARK_ROLLBACK; {SUDO} aegis-update rollback; echo RB_RC=$?; cat /etc/aegis-version; grep -c {MARKER} /usr/local/bin/aegis-status || echo MARKER_ABSENT_RB; dpkg-query -W -f='DUMMY=${{Version}}\\n' aegis-test-dummy; {SUDO} aegis-update rollback; echo RB2_RC=$?\n")
    ok &= drain("rollback")
    check(rb"Rolled back to 6\.0\.0", "rollback reported")
    check(rb"RB_RC=0", "rollback exit 0")
    check(rb"MARKER_ABSENT_RB", "original file restored by rollback")
    check(rb"DUMMY=1\.1", "apt update not rolled back (documented)")
    check(rb"no patch backup found", "second rollback finds no backup")
    check(rb"RB2_RC=1", "second rollback exit 1")
if ok:
    # Bad signature + broken apt: warn-and-continue, bundle rejected.
    swap_patch(WORK / "bundle-badsig.tar.gz")
    print("[inplace-test] host: swapped to bad-signature bundle", flush=True)
    mark()
    send(f"echo MARK_BADSIG; {SUDO} sh -c 'printf \"deb [trusted=yes] {HOST_URL}/nope-repo trixie-security main\\n\" > /etc/apt/sources.list'; {SUDO} env {API} aegis-update apply; echo BADSIG_RC=$?; cat /etc/aegis-version; grep -c {MARKER} /usr/local/bin/aegis-status || echo MARKER_ABSENT_BADSIG\n")
    ok &= drain("badsig")
    check(rb"WARNING apt-get update failed",
          "apt failure warns and continues")
    check(rb"signature verification FAILED", "bad signature rejected")
    check(rb"BADSIG_RC=1", "bad-signature apply exit 1")
    check(rb"MARKER_ABSENT_BADSIG", "bad-signature bundle applied nothing")
if ok:
    # Tampered payload: valid signature, flipped bytes.
    swap_patch(WORK / "bundle-tampered.tar.gz")
    print("[inplace-test] host: swapped to tampered-payload bundle", flush=True)
    mark()
    send(f"echo MARK_TAMPER; {SUDO} sh -c 'printf \"deb [trusted=yes] {HOST_URL}/apt-repo trixie-security main\\n\" > /etc/apt/sources.list'; {SUDO} env {API} aegis-update apply; echo TAMPER_RC=$?; cat /etc/aegis-version; grep -c {MARKER} /usr/local/bin/aegis-status || echo MARKER_ABSENT_TAMPER; grep -c tampered /usr/local/bin/aegis-status || echo TAMPER_NOT_APPLIED\n")
    ok &= drain("tamper")
    check(rb"hash mismatch for /usr/local/bin/aegis-status",
          "tampered payload rejected on hash mismatch")
    check(rb"TAMPER_RC=1", "tampered apply exit 1")
    check(rb"TAMPER_NOT_APPLIED", "tampered payload not applied")
if ok:
    # Recovery: good bundle applies again after rollback + rejections.
    swap_patch(WORK / "bundle-good.tar.gz")
    print("[inplace-test] host: swapped back to good bundle", flush=True)
    mark()
    send(f"echo MARK_REAPPLY; {SUDO} env {API} aegis-update apply; echo REAPPLY_RC=$?; cat /etc/aegis-version; grep -c {MARKER} /usr/local/bin/aegis-status\n")
    ok &= drain("reapply")
    check(rb"AegisOS updated in place: 6\.0\.0 -> 6\.0\.1",
          "good bundle re-applies after rollback")
    check(rb"REAPPLY_RC=0", "re-apply exit 0")
if ok:
    # No-bundle release: streamed full-image fallback.
    swap_full_image()
    print("[inplace-test] host: swapped to full-image v6.0.2", flush=True)
    mark()
    send(f"echo MARK_FULL; {SUDO} env {API} aegis-update apply; echo FULL_RC=$?; cat /etc/aegis-version; {SUDO} ls /var/lib/aegis/update/v6.0.2/\n")
    ok &= drain("full")
    check(rb"aegis-v6\.img\.xz\.part-00: OK", "fallback streamed part-00")
    check(rb"STOP", "fallback prints STOP")
    check(rb"FULL_RC=0", "fallback apply exit 0")
    check(rb"aegis-v6\.img\.xz", "fallback staged the image")
if ok:
    # Offline: graceful, no traceback.
    mark()
    send("echo MARK_OFFLINE; AEGIS_API_BASE=http://10.0.2.2:9 aegis-update check; echo OFF_CHECK_RC=$?; echo secure | sudo -S env AEGIS_API_BASE=http://10.0.2.2:9 aegis-update apply; echo OFF_APPLY_RC=$?\n")
    ok &= drain("offline")
    check(rb"cannot reach the GitHub API", "offline check graceful")
    check(rb"OFF_CHECK_RC=1", "offline check exit 1")
    check(rb"OFF_APPLY_RC=1", "offline apply exit 1")
    check_absent(rb"Traceback", "no traceback offline")
if ok:
    send("echo MARK_DONE; echo secure | sudo -S poweroff\n")
    drain("done")
try:
    q.terminate()
except Exception:
    pass
try:
    q.wait(timeout=25)
except Exception:
    q.kill()
httpd.shutdown()
print(f"[inplace-test] finished ok={ok} checks {checks[0]}/{checks[1]} "
      f"qemu_rc={q.returncode}", flush=True)
logf.close()
sys.exit(0 if ok else 1)
