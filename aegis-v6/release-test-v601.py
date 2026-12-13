#!/usr/bin/env python3
"""v6.0.1 release proof: shipped 6.0.0 image -> 6.0.1 in place.

Boots a COPY of the shipped v6.0.0 image in QEMU and runs the exact
user upgrade path for the first real signed patch release, with all
fixtures served from the host at 10.0.2.2:18083 (guests have no egress):

  1. Pre-state: no aegis-install, pre-patch aegis-update, 6.0.0.
  2. Bootstrap one-liner (fake raw server, genuine files + hashes)
     installs the patch-capable updater + aegis-install.
  3. Tampered copy of the REAL signed v6.0.1 bundle (one payload byte
     flipped) is rejected; system stays 6.0.0.
  4. Genuine release/v6.0.1-patch.tar.gz (signed with the real key,
     verified against the pubkey baked into the genuine updater —
     no key swap anywhere in this test) applies in place:
     /etc/aegis-version 6.0.1, aegis-install runnable with dual-boot
     mode present, console /api/health reports 6.0.1.
  5. Rollback returns to 6.0.0.
  6. Bootstrap re-run after patching does not downgrade the version
     file (checked between 4 and 5).

Fake apt repo (trixie-security, dummy 1.0 -> 1.1) proves the apt
step of the same `apply` run.

Usage: release-test-v601.py <image> <logfile>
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
SERVE = Path("/tmp/aegis-release-test-serve")
PORT = 18083
HOST_URL = f"http://10.0.2.2:{PORT}"
BUNDLE = SRC / "release/v6.0.1-patch.tar.gz"
assert BUNDLE.exists(), "build release/v6.0.1-patch.tar.gz first"

if SERVE.exists():
    shutil.rmtree(SERVE)
SERVE.mkdir(parents=True)
WORK = SERVE / "work"
WORK.mkdir()


def sh(*args, **kw):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kw)


# --- Bootstrap files (genuine, at raw.githubusercontent paths) ---------------
for rel in ("aegis-v6/bootstrap-update.sh", "aegis-v6/src/bin/aegis-gui",
            "aegis-v6/bin/aegis-tools", "aegis-v6/src/bin/aegis-update",
            "aegis-v6/src/bin/aegis-install"):
    dst = SERVE / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SRC / rel.removeprefix("aegis-v6/"), dst)

# --- Real bundle + tampered copy ----------------------------------------------
shutil.copyfile(BUNDLE, WORK / "bundle-good.tar.gz")
with tarfile.open(BUNDLE) as t:
    members = {m.name: t.extractfile(m).read() for m in t.getmembers()}
payload = bytearray(members["files/usr/local/bin/aegis-install"])
payload[500] ^= 0xFF
members["files/usr/local/bin/aegis-install"] = bytes(payload)
with tarfile.open(WORK / "bundle-tampered.tar.gz", "w:gz") as t:
    for name, data in members.items():
        info = tarfile.TarInfo(name)
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))

# --- Fake Debian repo (trixie-security dummy 1.0/1.1) -------------------------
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
        "Maintainer: AegisOS test <test@example.invalid>\n"
        "Description: dummy package for updater tests\n")
    (pkgroot / "usr/share/aegis-test-dummy/version.txt").write_text(ver + "\n")
    for d in (pkgroot, pkgroot / "DEBIAN", pkgroot / "usr",
              pkgroot / "usr/share", pkgroot / "usr/share/aegis-test-dummy"):
        d.chmod(0o755)
    deb = pool / f"aegis-test-dummy_{ver}_amd64.deb"
    sh("dpkg-deb", "--build", "--root-owner-group", str(pkgroot), str(deb))
    data = deb.read_bytes()
    packages.append(
        f"Package: aegis-test-dummy\nVersion: {ver}\nArchitecture: amd64\n"
        "Maintainer: AegisOS test <test@example.invalid>\n"
        f"Filename: pool/main/a/aegis-test-dummy/{deb.name}\n"
        f"Size: {len(data)}\nMD5sum: {hashlib.md5(data).hexdigest()}\n"
        f"SHA256: {hashlib.sha256(data).hexdigest()}\n"
        "Description: dummy package for updater tests\n")
bindir = repo / "dists/trixie-security/main/binary-amd64"
bindir.mkdir(parents=True)
pkg_text = "\n".join(packages)
(bindir / "Packages").write_text(pkg_text)
(repo / "dists/trixie-security/Release").write_text(
    "Origin: AegisOS test\nLabel: AegisOS test\nSuite: trixie-security\n"
    "Codename: trixie-security\nArchitectures: amd64\nComponents: main\n"
    f"MD5Sum:\n {hashlib.md5(pkg_text.encode()).hexdigest()} "
    f"{len(pkg_text)} main/binary-amd64/Packages\n"
    f"SHA256:\n {hashlib.sha256(pkg_text.encode()).hexdigest()} "
    f"{len(pkg_text)} main/binary-amd64/Packages\n")

api_dir = SERVE / "repos/Die-Another-Day/AegisOS/releases"
api_dir.mkdir(parents=True)


def swap_bundle(bundle_file):
    shutil.copyfile(bundle_file, SERVE / "v6.0.1-patch.tar.gz")
    size = (SERVE / "v6.0.1-patch.tar.gz").stat().st_size
    release = {"tag_name": "v6.0.1", "body": "AegisOS v6.0.1",
               "assets": [{"name": "v6.0.1-patch.tar.gz", "size": size,
                           "browser_download_url":
                               f"{HOST_URL}/v6.0.1-patch.tar.gz"}]}
    (api_dir / "latest").write_text(json.dumps(release))


swap_bundle(WORK / "bundle-tampered.tar.gz")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(SERVE), **kw)

    def log_message(self, *a):
        pass


httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
print(f"[release-test] serving fixtures at {HOST_URL}", flush=True)

TEST_IMG = IMG + ".test"
print(f"[release-test] booting a copy: {TEST_IMG}", flush=True)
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
                print(f"\n[release-test] MATCH {label}\n", flush=True)
                return True
        if q.poll() is not None:
            print(f"\n[release-test] QEMU EXITED rc={q.returncode}\n", flush=True)
            return False
    print(f"\n[release-test] TIMEOUT {label}: {pat}\n", flush=True)
    return False


def send(s):
    os.write(master, s.encode())
    time.sleep(1.0)


_drain_n = [0]


def drain(label, timeout=600):
    _drain_n[0] += 1
    m = f"RELDRAIN{_drain_n[0]}_{label}"
    send(f"echo {m}\n")
    pat = re.compile(m.encode() + rb"\r+\n.*?analyst@aegis", re.DOTALL)
    return wait_for(pat, timeout, f"drain {label}")


seg_start = [0]
checks = [0, 0]
ok = True


def mark():
    seg_start[0] = len(buf)


def check(pat, label):
    global ok
    checks[1] += 1
    found = re.search(pat, buf[seg_start[0]:])
    print(f"[release-test] {'PASS' if found else 'FAIL'} {label}", flush=True)
    if found:
        checks[0] += 1
    ok = ok and bool(found)
    return bool(found)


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
    mark()
    send("echo MARK_PRE; cat /etc/aegis-version 2>/dev/null || echo NO_VERSION_FILE; test -e /usr/local/bin/aegis-install && echo INSTALL_PRESENT_PRE || echo INSTALL_ABSENT_PRE; sha256sum /usr/local/bin/aegis-update\n")
    ok &= drain("pre")
    check(rb"INSTALL_ABSENT_PRE", "shipped image has no aegis-install")
    check(rb"222cf879", "shipped updater is pre-patch build")
if ok:
    mark()
    send(f"echo MARK_BOOTSTRAP; curl -fsSL {HOST_URL}/aegis-v6/bootstrap-update.sh -o /tmp/bootstrap-update.sh && {SUDO} env AEGIS_RAW_BASE={HOST_URL} bash /tmp/bootstrap-update.sh; echo BS_RC=$?; cat /etc/aegis-version; sha256sum /usr/local/bin/aegis-update /usr/local/bin/aegis-install; {SUDO} sh -c 'printf \"deb [trusted=yes] {HOST_URL}/apt-repo trixie-security main\\n\" > /etc/apt/sources.list; rm -f /etc/apt/sources.list.d/*'; {SUDO} apt-get update >/dev/null 2>&1; {SUDO} apt-get install -y aegis-test-dummy=1.0 >/dev/null 2>&1; dpkg-query -W -f='DUMMY=${{Version}}\\n' aegis-test-dummy\n")
    ok &= drain("bootstrap")
    check(rb"BS_RC=0", "bootstrap exit 0")
    check(rb"3c7e11f5", "patch-capable updater installed by bootstrap")
    check(rb"e0142bbe", "aegis-install installed by bootstrap")
    check(rb"DUMMY=1\.0", "dummy 1.0 installed")
if ok:
    mark()
    send(f"echo MARK_CHECK; {API} aegis-update check; echo CHECK_RC=$?\n")
    ok &= drain("check")
    check(rb"Update available: v6\.0\.1 \(signed patch bundle",
          "check reports v6.0.1 signed patch bundle")
    check(rb"CHECK_RC=0", "check exit 0")
if ok:
    # Tampered real bundle first: must be rejected whole.
    mark()
    send(f"echo MARK_TAMPER; {SUDO} env {API} aegis-update apply; echo TAMPER_RC=$?; cat /etc/aegis-version\n")
    ok &= drain("tamper")
    check(rb"TAMPER_RC=1", "tampered real bundle rejected exit 1")
    check(rb"\n6\.0\.0\r+\n", "still 6.0.0 after tampered bundle")
if ok:
    swap_bundle(WORK / "bundle-good.tar.gz")
    print("[release-test] host: swapped to genuine signed bundle", flush=True)
    mark()
    send(f"echo MARK_APPLY; {SUDO} env {API} aegis-update apply; echo APPLY_RC=$?; cat /etc/aegis-version; dpkg-query -W -f='DUMMY=${{Version}}\\n' aegis-test-dummy; aegis-install --help | head -5; grep -c alongside /usr/local/bin/aegis-install; sleep 3; curl -fsS http://127.0.0.1:8000/api/health | head -c 400; echo; systemctl is-active aegis.service\n")
    ok &= drain("apply")
    check(rb"signature verified", "real bundle signature verified")
    check(rb"AegisOS updated in place: 6\.0\.0 -> 6\.0\.1",
          "in-place update to 6.0.1 reported")
    check(rb"APPLY_RC=0", "apply exit 0")
    check(rb"\n6\.0\.1\r+\n", "version file is 6.0.1")
    check(rb"DUMMY=1\.1", "apt step upgraded dummy in same run")
    check(rb"--alongside", "aegis-install dual-boot mode present")
    check(rb'"version": "6\.0\.1"', "console /api/health reports 6.0.1")
    check(rb"\nactive\r+\n", "aegis.service active after post_apply")
if ok:
    # Bootstrap re-run must not downgrade the version file.
    mark()
    send(f"echo MARK_BS2; curl -fsSL {HOST_URL}/aegis-v6/bootstrap-update.sh -o /tmp/bootstrap-update.sh && {SUDO} env AEGIS_RAW_BASE={HOST_URL} bash /tmp/bootstrap-update.sh; echo BS2_RC=$?; cat /etc/aegis-version\n")
    ok &= drain("bootstrap2")
    check(rb"version left at 6\.0\.1", "bootstrap keeps newer version")
    check(rb"\n6\.0\.1\r+\n", "still 6.0.1 after bootstrap re-run")
if ok:
    mark()
    send(f"echo MARK_ROLLBACK; {SUDO} aegis-update rollback; echo RB_RC=$?; cat /etc/aegis-version; sleep 3; curl -fsS http://127.0.0.1:8000/api/health | head -c 200; echo\n")
    ok &= drain("rollback")
    check(rb"Rolled back to 6\.0\.0", "rollback reported")
    check(rb"RB_RC=0", "rollback exit 0")
    check(rb"\n6\.0\.0\r+\n", "version file back to 6.0.0")
if ok:
    send("echo MARK_DONE; echo secure | sudo -S poweroff\n")
    drain("done", timeout=120)
try:
    q.terminate()
except Exception:
    pass
try:
    q.wait(timeout=25)
except Exception:
    q.kill()
httpd.shutdown()
print(f"[release-test] finished ok={ok} checks {checks[0]}/{checks[1]} "
      f"qemu_rc={q.returncode}", flush=True)
logf.close()
sys.exit(0 if ok else 1)
