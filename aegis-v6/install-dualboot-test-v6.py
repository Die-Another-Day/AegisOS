#!/usr/bin/env python3
"""Dual-boot (install alongside Windows) test for AegisOS v6.

End-to-end QEMU proof on COPIES (shipped image untouched) using
fake-Windows GPT disks built inside the guest: ESP with dummy
Microsoft boot files, MSR, NTFS Windows partition with known files
(hashes recorded), recovery partition.

  A. Shipped source (BIOS) whole-disk installs a UEFI-bootable
     AegisOS "installer session" disk.
  B. Installer session (UEFI, persistent OVMF vars) + shrink/free/
     LUKS fake-Windows disks: build fixtures, refusals (too-small,
     too-large, wrong SHRINK confirmation — disk hash unchanged),
     then alongside install with NTFS shrink; inspect (Windows
     files + ESP Microsoft files hash-identical, GRUB menu has
     Windows, partition sizes).
  C. Shrunk disk alone under UEFI (same vars): AegisOS boots via
     the NVRAM entry, login, lab off, analyst rejected.
  D. Installer session + free-space disk + hibernated + BitLocker
     fixtures: hibernated/BitLocker refusals leave disks
     byte-identical; free-space alongside install with NO shrink
     (NTFS partition hash-identical).
  E. Free-space disk alone under UEFI: boots, login.
  F. Installer session + LUKS fake-Windows disk: alongside install
     with shrink + LUKS2.
  G. LUKS disk alone under UEFI: passphrase unlocks, login, root
     on mapper, lab off, analyst gone.

This proves the shrink mechanism on a fixture. It is NOT proof
against a real Windows installation (real Windows boot after
shrink, real BitLocker/Fast Startup states remain unproven).

Usage: install-dualboot-test-v6.py <image> <logfile>
Work dir: logs/install-work/ (apt-repo/ and ovmf/ fixtures there).
"""
import hashlib
import os
import pty
import re
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

IMG, LOG = sys.argv[1], sys.argv[2]
SRC = Path(__file__).resolve().parent
WORK = SRC / "logs" / "install-work"
WORK.mkdir(parents=True, exist_ok=True)
PORT = 18082
HOST_URL = f"http://10.0.2.2:{PORT}"

SRC_USER, SRC_PASS, SRC_HOST = "tester", "testerpass123", "aegis-source"
DUAL_PASS = "dualpass123"
FREE_PASS = "freepass123"
LUKS_USER_PASS = "luksdualpass123"
LUKS_PASS = "luksdual123"

PHASES = os.environ.get("DUALBOOT_TEST_PHASES", "ABCDEFG")
checks = [0, 0]
ok = True


def note(msg):
    print(f"[dualboot-test] {msg}", flush=True)


def check(cond, label):
    global ok
    checks[1] += 1
    if cond:
        checks[0] += 1
    print(f"[dualboot-test] {'PASS' if cond else 'FAIL'} {label}",
          flush=True)
    ok = ok and bool(cond)
    return bool(cond)


FIXTURE_SH = r"""#!/bin/bash
# Fake-Windows fixture builder/inspector, runs inside the guest.
set -u
cmd="$1"; disk="$2"; label="${3:-x}"; ntfs_gib="${4:-20}"; variant="${5:-plain}"
part() { if [[ "$disk" =~ [0-9]$ ]]; then echo "${disk}p$1"; else echo "${disk}$1"; fi; }
mount_ntfs() { mount -t ntfs3 "$1" "$2" 2>/dev/null || ntfs-3g "$1" "$2"; }
hash_file() { python3 -c 'import hashlib,sys;h=hashlib.blake2b();f=open(sys.argv[1],"rb");[h.update(c) for c in iter(lambda:f.read(8388608),b"")];print(h.hexdigest())' "$1"; }

make_esp() {
  mkfs.vfat -F 32 -n EFI "$(part 1)" >/dev/null
  mkdir -p /mnt/fix-esp && mount "$(part 1)" /mnt/fix-esp
  mkdir -p /mnt/fix-esp/EFI/Microsoft/Boot /mnt/fix-esp/EFI/BOOT
  printf 'DUMMY-BOOTMGFW-%s\n' "$label" > /mnt/fix-esp/EFI/Microsoft/Boot/bootmgfw.efi
  printf 'Windows 11' | iconv -f UTF-8 -t UTF-16LE > /mnt/fix-esp/EFI/Microsoft/Boot/BCD
  printf 'DUMMY-FALLBACK-%s\n' "$label" > /mnt/fix-esp/EFI/BOOT/BOOTX64.EFI
  sync; umount /mnt/fix-esp
}
record_esp() {
  mkdir -p /mnt/fix-esp && mount -o ro "$(part 1)" /mnt/fix-esp
  (cd /mnt/fix-esp && sha256sum EFI/Microsoft/Boot/bootmgfw.efi \
     EFI/Microsoft/Boot/BCD EFI/BOOT/BOOTX64.EFI) \
     > "/tmp/fixture-$label.esp-manifest"
  umount /mnt/fix-esp
}
make_windows_files() {
  mkdir -p /mnt/fix-win && mount_ntfs "$(part 3)" /mnt/fix-win
  mkdir -p "/mnt/fix-win/Windows/System32/config" \
           "/mnt/fix-win/Users/Test/Documents" \
           "/mnt/fix-win/Program Files/DummyApp"
  printf 'DUMMY-WINLOAD-%s\n' "$label" > /mnt/fix-win/Windows/System32/winload.efi
  printf 'DUMMY-SYSTEM-HIVE-%s\n' "$label" > /mnt/fix-win/Windows/System32/config/SYSTEM
  python3 - <<'PY'
import hashlib
for name, mib in [("/mnt/fix-win/Users/Test/Documents/bigfile.bin", 180),
                  ("/mnt/fix-win/Users/Test/Documents/notes.bin", 5),
                  ("/mnt/fix-win/Program Files/DummyApp/app.bin", 40)]:
    h = hashlib.sha256(name.encode()).digest()
    block = (h * 4096)[:131072]
    with open(name, "wb") as f:
        for _ in range(mib * 8):
            f.write(block)
PY
  if [ "$variant" = "hibernated" ]; then
    printf 'HIBERFIL-DUMMY\n' > /mnt/fix-win/hiberfil.sys
  fi
  sync; umount /mnt/fix-win
}
record_windows() {
  mkdir -p /mnt/fix-win && mount -o ro -t ntfs3 "$(part 3)" /mnt/fix-win 2>/dev/null \
    || ntfs-3g -o ro "$(part 3)" /mnt/fix-win
  (cd /mnt/fix-win && sha256sum Windows/System32/winload.efi \
     Windows/System32/config/SYSTEM \
     Users/Test/Documents/bigfile.bin \
     Users/Test/Documents/notes.bin \
     "Program Files/DummyApp/app.bin") \
     > "/tmp/fixture-$label.win-manifest"
  umount /mnt/fix-win
}

case "$cmd" in
make)
  sgdisk --zap-all "$disk" >/dev/null
  sgdisk -n "1:2048:+512M" -t 1:EF00 -c 1:"EFI System" \
         -n "2:0:+16M" -t 2:0C01 -c 2:"Microsoft reserved partition" \
         -n "3:0:+${ntfs_gib}G" -t 3:0700 -c 3:"Basic data partition" \
         -n "4:0:+1G" -t 4:2700 -c 4:"Basic data partition" "$disk" >/dev/null
  blockdev --rereadpt "$disk" 2>/dev/null || true
  udevadm settle --timeout=10 2>/dev/null || true
  sleep 1
  make_esp
  if [ "$variant" = "bitlocker" ]; then
    python3 - "$(part 3)" <<'PY'
import sys
with open(sys.argv[1], "r+b") as f:
    f.write(b"\xeb\x58\x90-FVE-FS-" + b"\x00" * 501)
PY
  else
    mkntfs -F -Q -L Windows "$(part 3)" >/dev/null 2>&1
    make_windows_files
    record_windows
  fi
  mkntfs -F -Q -L Recovery "$(part 4)" >/dev/null 2>&1
  mkdir -p /mnt/fix-rec && mount_ntfs "$(part 4)" /mnt/fix-rec
  mkdir -p /mnt/fix-rec/Recovery
  printf 'DUMMY-WINRE-%s\n' "$label" > /mnt/fix-rec/Recovery/WinRE.wim
  sync; umount /mnt/fix-rec
  record_esp
  echo skipped > "/tmp/fixture-$label.ntfs-hash"
  sfdisk --dump "$disk" > "/tmp/fixture-$label.sfdisk-before" 2>/dev/null || true
  echo "FIXTURE_MADE $label $disk"
  lsblk -b -o NAME,SIZE,TYPE,FSTYPE,PARTLABEL "$disk"
  ;;
inspect)
  echo "INSPECT $label $disk"
  lsblk -b -o NAME,SIZE,TYPE,FSTYPE,PARTLABEL "$disk"
  echo "WIN_PART_BYTES=$(blockdev --getsize64 "$(part 3)")"
  mkdir -p /mnt/fix-esp && mount -o ro "$(part 1)" /mnt/fix-esp
  if (cd /mnt/fix-esp && sha256sum -c "/tmp/fixture-$label.esp-manifest" >/dev/null 2>&1); then
    echo "ESP_MICROSOFT_OK"
  else
    echo "ESP_MICROSOFT_CHANGED"
  fi
  ls /mnt/fix-esp/EFI/AegisOS/ 2>/dev/null && echo "ESP_AEGIS_DIR_OK"
  umount /mnt/fix-esp
  mkdir -p /mnt/fix-win && mount -o ro -t ntfs3 "$(part 3)" /mnt/fix-win 2>/dev/null \
    || ntfs-3g -o ro "$(part 3)" /mnt/fix-win
  if (cd /mnt/fix-win && sha256sum -c "/tmp/fixture-$label.win-manifest" >/dev/null 2>&1); then
    echo "WINDOWS_FILES_OK"
  else
    echo "WINDOWS_FILES_CHANGED"
  fi
  umount /mnt/fix-win
  mkdir -p /mnt/fix-rec && mount -o ro -t ntfs3 "$(part 4)" /mnt/fix-rec 2>/dev/null \
    || ntfs-3g -o ro "$(part 4)" /mnt/fix-rec
  grep -q "DUMMY-WINRE-$label" /mnt/fix-rec/Recovery/WinRE.wim \
    && echo "RECOVERY_OK" || echo "RECOVERY_CHANGED"
  umount /mnt/fix-rec
  echo "NTFS_HASH_NOW=skipped"
  echo "NTFS_HASH_BEFORE=$(cat "/tmp/fixture-$label.ntfs-hash")"
  rootdev="$(lsblk -lnpo NAME,PARTLABEL "$disk" | awk '$2=="AegisOS" && $3=="root" {print $1}')"
  bootdev="$(lsblk -lnpo NAME,PARTLABEL "$disk" | awk '$2=="AegisOS" && $3=="boot" {print $1}')"
  echo "AEGIS_ROOT_DEV=$rootdev AEGIS_BOOT_DEV=$bootdev"
  grubcfg=""
  # LUKS installs have an AEGIS_BOOT partition; prefer it, because
  # blkid -L AEGIS_ROOT may resolve to the installer session's root.
  if [ -n "$bootdev" ]; then
    mkdir -p /mnt/fix-root && mount -o ro "$bootdev" /mnt/fix-root
    grubcfg=/mnt/fix-root/grub/grub.cfg
  elif [ -n "$rootdev" ]; then
    echo "AEGIS_PART_BYTES=$(blockdev --getsize64 "$rootdev")"
    mkdir -p /mnt/fix-root && mount -o ro "$rootdev" /mnt/fix-root
    grubcfg=/mnt/fix-root/boot/grub/grub.cfg
    grep -E '^(dualuser|freeuser|tester|analyst):' /mnt/fix-root/etc/passwd || true
    cat /mnt/fix-root/etc/aegis-lab/state
    cat /mnt/fix-root/etc/fstab
  fi
  if [ -n "$grubcfg" ] && [ -f "$grubcfg" ]; then
    grep -i "menuentry" "$grubcfg" | head -10
    grep -qi "bootmgfw.efi" "$grubcfg" && echo "GRUB_WINDOWS_OK" || echo "GRUB_WINDOWS_MISSING"
    grep -qi "AegisOS" "$grubcfg" && echo "GRUB_AEGIS_OK" || echo "GRUB_AEGIS_MISSING"
  fi
  umount /mnt/fix-root 2>/dev/null || true
  ;;
esac
"""

(WORK / "hash-disk.py").write_text(
    "import hashlib, sys\n"
    "h = hashlib.blake2b()\n"
    "with open(sys.argv[1], 'rb') as f:\n"
    "    for chunk in iter(lambda: f.read(8388608), b''):\n"
    "        h.update(chunk)\n"
    "print(h.hexdigest())\n")

installer_src = SRC / "src/bin/aegis-install"
installer_hash = hashlib.sha256(installer_src.read_bytes()).hexdigest()
shutil.copyfile(installer_src, WORK / "aegis-install")
(WORK / "dualboot-fixture.sh").write_text(FIXTURE_SH)
assert (WORK / "apt-repo" / "Packages").exists(), "apt-repo fixture missing"
ovmf_code = WORK / "ovmf/usr/share/OVMF/OVMF_CODE_4M.fd"
ovmf_vars_src = WORK / "ovmf/usr/share/OVMF/OVMF_VARS_4M.fd"
have_ovmf = ovmf_code.exists() and ovmf_vars_src.exists()
note(f"installer sha256 {installer_hash}; OVMF {'present' if have_ovmf else 'MISSING'}")

DISKS = {
    "source": WORK / "dualboot-source.img",
    "session": WORK / "dualboot-session.img",
    "shrink": WORK / "dualboot-shrink.img",
    "free": WORK / "dualboot-free.img",
    "luks": WORK / "dualboot-luks.img",
    "hiber": WORK / "dualboot-hiber.img",
    "bitlocker": WORK / "dualboot-bitlocker.img",
}
if "A" in PHASES:
    for name in ("dualboot-source.img", "dualboot-session.img",
                 "dualboot-shrink.img", "dualboot-free.img",
                 "dualboot-luks.img", "dualboot-hiber.img",
                 "dualboot-bitlocker.img", "shrink-vars.fd",
                 "free-vars.fd", "luks-vars.fd"):
        p = WORK / name
        if p.exists():
            p.unlink()
    note("copying shipped image to dualboot-source.img (sparse)")
    subprocess.run(["cp", "--sparse=always", IMG, str(DISKS["source"])],
                   check=True)
    src = DISKS["source"]
    with open(src, "rb") as f:
        mbr = f.read(512)
    lba = int.from_bytes(mbr[446 + 8:446 + 12], "little")
    dev = f"{src}?offset={lba * 512}"
    uuid = subprocess.run(["dumpe2fs", "-h", dev], capture_output=True,
                          text=True).stdout
    uuid = [l.split()[-1] for l in uuid.splitlines()
            if l.startswith("Filesystem UUID")][0]
    cfg = subprocess.run(["debugfs", "-R", "cat /boot/grub/grub.cfg", dev],
                         capture_output=True, text=True).stdout
    cfg = cfg.replace("root=/dev/sda1", f"root=UUID={uuid}")
    tmp = WORK / "grub.cfg.dualboot"
    tmp.write_text(cfg)
    subprocess.run(["debugfs", "-w", "-R", "rm /boot/grub/grub.cfg", dev],
                   capture_output=True)
    subprocess.run(["debugfs", "-w", "-R",
                    f"write {tmp} /boot/grub/grub.cfg", dev],
                   capture_output=True, check=True)
    note(f"source copy grub root=UUID={uuid}")
    for key, gib in (("session", 16), ("shrink", 24), ("free", 24),
                     ("luks", 24), ("hiber", 8), ("bitlocker", 8)):
        with open(DISKS[key], "wb") as f:
            f.truncate(gib * 1024 ** 3)
else:
    note(f"DUALBOOT_TEST_PHASES={PHASES}: reusing existing work disks")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WORK), **kw)

    def log_message(self, *a):
        pass


httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
note(f"serving fixtures at http://127.0.0.1:{PORT} (guest: {HOST_URL})")

logf = open(LOG, "wb", buffering=0)


def emit(b):
    logf.write(b)
    sys.stdout.buffer.write(b)
    sys.stdout.buffer.flush()


class VM:
    def __init__(self, label, drives, uefi=False, vars_name=None):
        self.label = label
        self.buf = b""
        self.seg = 0
        self.drain_n = 0
        args = ["qemu-system-x86_64", "-m", "2048", "-smp", "2",
                "-machine", "pc", "-cpu", "qemu64"]
        if uefi:
            vars_copy = WORK / (vars_name or "dualboot-vars.fd")
            if not vars_copy.exists():
                shutil.copyfile(ovmf_vars_src, vars_copy)
            args += ["-drive",
                     f"if=pflash,format=raw,readonly=on,file={ovmf_code}",
                     "-drive", f"if=pflash,format=raw,file={vars_copy}"]
        for i, (d, serial) in enumerate(drives):
            args += ["-drive", f"file={d},format=raw,if=none,id=drive{i}",
                     "-device", f"ide-hd,drive=drive{i},bus=ide.{i // 2},"
                                f"unit={i % 2},serial={serial}"]
        self.monitor_path = str(WORK / f"monitor-{label}.sock")
        if os.path.exists(self.monitor_path):
            os.unlink(self.monitor_path)
        args += ["-netdev", "user,id=net0", "-device", "e1000,netdev=net0",
                 "-display", "vnc=127.0.0.1:6",
                 "-monitor", f"unix:{self.monitor_path},server,nowait",
                 "-serial", "stdio"]
        note(f"boot {label}: drives={[(Path(d).name, s) for d, s in drives]}"
             f" uefi={uefi} vars={vars_name}")
        self.master, slave = pty.openpty()
        self.q = subprocess.Popen(args, stdin=slave, stdout=slave,
                                  stderr=slave, close_fds=True)
        os.close(slave)

    def wait_for(self, pat, timeout, label, start=0):
        end = time.time() + timeout
        while time.time() < end:
            if re.search(pat, self.buf[start:]):
                note(f"MATCH {self.label}/{label}")
                return True
            r, _, _ = select.select([self.master], [], [], 5)
            if r:
                try:
                    data = os.read(self.master, 65536)
                except OSError:
                    break
                if not data:
                    break
                emit(data)
                self.buf += data
                if re.search(pat, self.buf[start:]):
                    note(f"MATCH {self.label}/{label}")
                    return True
            if self.q.poll() is not None:
                note(f"QEMU EXITED {self.label} rc={self.q.returncode}")
                return False
        note(f"TIMEOUT {self.label}/{label}: {pat}")
        return False

    def send(self, s, pause=1.0):
        os.write(self.master, s.encode())
        time.sleep(pause)

    def mark(self):
        self.seg = len(self.buf)

    def segment(self):
        return self.buf[self.seg:]

    def check(self, pat, label):
        return check(bool(re.search(pat, self.segment())), label)

    def check_absent(self, pat, label):
        return check(not re.search(pat, self.segment()), label)

    def drain(self, label, prompt, timeout=300):
        self.drain_n += 1
        m = f"DBDR{self.drain_n}_{label}"
        self.send(f"echo {m}\n")
        pat = re.compile(m.encode() + rb"\r+\n.*?" + prompt, re.DOTALL)
        return self.wait_for(pat, timeout, f"drain {label}")

    def login(self, user, password, hostname):
        prompt = re.escape(f"{user}@{hostname}:~".encode())
        pos = max(0, len(self.buf) - 4096)
        good = self.wait_for(rb"login:", 900, "login prompt", start=pos)
        if good:
            time.sleep(2)
            pos = len(self.buf)
            self.send(user + "\n")
            good = self.wait_for(rb"Password:", 60, "password prompt",
                                 start=pos)
        if good:
            pos = len(self.buf)
            self.send(password + "\n")
            good = self.wait_for(prompt, 120, "shell prompt", start=pos)
        return good, prompt

    def poweroff(self, password):
        self.send("\n", pause=2)
        self.send(f"sync; echo {password} | sudo -S systemctl "
                  "poweroff --force --force\n")
        try:
            self.q.wait(timeout=180)
            note(f"{self.label} powered off rc={self.q.returncode}")
            return True
        except subprocess.TimeoutExpired:
            note(f"{self.label} poweroff slow; ACPI via monitor")
            self.monitor("system_powerdown")
        try:
            self.q.wait(timeout=240)
            note(f"{self.label} powered off (ACPI) rc={self.q.returncode}")
            return True
        except subprocess.TimeoutExpired:
            note(f"{self.label} poweroff timeout; terminating")
            self.kill()
            return False

    def kill(self):
        self.q.terminate()
        try:
            self.q.wait(timeout=25)
        except subprocess.TimeoutExpired:
            self.q.kill()
        note(f"{self.label} terminated rc={self.q.returncode}")

    def monitor(self, cmd):
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(10)
                s.connect(self.monitor_path)
                s.recv(4096)
                s.sendall((cmd + "\n").encode())
                time.sleep(0.5)
                return s.recv(4096)
        except OSError as e:
            note(f"monitor failed: {e}")
            return b""

    def sendkey_text(self, text):
        for ch in text:
            key = {"-": "minus", "_": "shift-minus"}.get(ch, ch)
            self.monitor(f"sendkey {key}")
            time.sleep(0.15)
        self.monitor("sendkey ret")
        time.sleep(1)


def start_interactive(vm, sudo_pass, marker, rc_name):
    vm.send(f"echo {marker}; sudo aegis-install; echo {rc_name}=$?\n")
    end = time.time() + 240
    answered = False
    while time.time() < end:
        r, _, _ = select.select([vm.master], [], [], 5)
        if r:
            try:
                data = os.read(vm.master, 65536)
            except OSError:
                break
            if not data:
                break
            emit(data)
            vm.buf += data
            if not answered and b"[sudo] password" in vm.buf[vm.seg:]:
                vm.send(sudo_pass + "\n")
                answered = True
            if b"Target disk" in vm.buf[vm.seg:]:
                return True
        if vm.q.poll() is not None:
            return False
    return False


def disk_var(serial):
    return f"$(readlink -f /dev/disk/by-id/ata-QEMU_HARDDISK_{serial})"


def setup_guest(vm, prompt, sudo_pass, apt_sources=True):
    """Deliver installer + fixture script; point apt at fixture repo."""
    vm.mark()
    cmd = (f"echo MARK_SETUP; curl -fsSL {HOST_URL}/aegis-install "
           f"-o /tmp/aegis-install && echo {sudo_pass} | sudo -S "
           "install -m 755 /tmp/aegis-install /usr/local/bin/aegis-install"
           f" && curl -fsSL {HOST_URL}/dualboot-fixture.sh "
           "-o /tmp/dualboot-fixture.sh && chmod +x /tmp/dualboot-fixture.sh"
           f" && curl -fsSL {HOST_URL}/hash-disk.py -o /tmp/hash-disk.py"
           f"; echo {sudo_pass} | sudo -S dpkg --configure -a "
           ">/tmp/dpkg-configure.log 2>&1; echo DPKG_CONFIGURE_RC=$?"
           " && sha256sum /usr/local/bin/aegis-install")
    if apt_sources:
        cmd += (f"; echo {sudo_pass} | sudo -S sh -c 'printf "
                f"\"deb [trusted=yes] {HOST_URL}/apt-repo/ ./\\n\" "
                "> /etc/apt/sources.list; "
                "rm -f /etc/apt/sources.list.d/*'")
    cmd += "; lsblk -dn -o NAME,SIZE,TYPE\n"
    vm.send(cmd)
    good = vm.drain("setup", prompt, 900)
    vm.check(re.escape(installer_hash).encode(),
             "aegis-install delivered to guest (hash match)")
    return good


def host_hash(vm, prompt, sudo_pass, path, label, offset=0, length=None):
    """Hash a disk image (or slice) on the host: guest syncs, VM is
    paused via monitor so the image is quiescent. Far faster than
    hashing 24 GiB inside the emulated guest, same byte-identity
    proof."""
    vm.mark()
    vm.send(f"echo MARK_HOSTHASH_{label}; sync; "
            f"echo {sudo_pass} | sudo -S sync; echo SYNCED_{label}\n")
    vm.drain(f"hosthash-{label}", prompt, timeout=300)
    vm.monitor("stop")
    time.sleep(1)
    h = hashlib.blake2b()
    remaining = length
    with open(path, "rb") as f:
        f.seek(offset)
        while remaining is None or remaining > 0:
            want = 8 * 1024 * 1024
            if remaining is not None:
                want = min(want, remaining)
            chunk = f.read(want)
            if not chunk:
                break
            h.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
    vm.monitor("cont")
    digest = h.hexdigest()
    note(f"host hash {label}: {digest}")
    return digest


# --- Phase A: whole-disk install the UEFI installer-session disk -------------
if "A" in PHASES:
    vm = VM("A-source", [(DISKS["source"], "SOURCE"),
                         (DISKS["session"], "SESSION")])
    good, prompt = vm.login("analyst", "secure", "aegis")
    ok &= good
    if ok:
        ok &= setup_guest(vm, prompt, "secure")
    if ok:
        vm.mark()
        vm.send("echo MARK_SESSION_INSTALL; SESSION_DISK="
                + disk_var("SESSION")
                + "; echo SESSION_DISK=$SESSION_DISK; "
                "echo secure | sudo -S env "
                f"AEGIS_INSTALL_PASSWORD={SRC_PASS} aegis-install "
                "--disk $SESSION_DISK --user tester "
                "--hostname aegis-source --timezone Asia/Kolkata "
                "--no-encrypt --yes; echo SESSION_RC=$?\n")
        ok &= vm.drain("session-install", prompt, timeout=1800)
        vm.check(rb"AegisOS installed on /dev/sd.",
                 "session disk whole-disk install completed")
        vm.check(rb"SESSION_RC=0", "session install exit 0")
    if ok:
        ok &= vm.poweroff("secure")
    else:
        vm.kill()

# --- Phase B: fixtures + refusals + shrink install ---------------------------
if ok and "B" in PHASES:
    (WORK / "shrink-vars.fd").unlink(missing_ok=True)
    vm = VM("B-session", [(DISKS["session"], "SESSION"),
                          (DISKS["shrink"], "SHRINK")],
            uefi=True, vars_name="shrink-vars.fd")
    good, prompt = vm.login(SRC_USER, SRC_PASS, SRC_HOST)
    ok &= check(good, "installer session boots via UEFI, login")
    if ok:
        ok &= setup_guest(vm, prompt, SRC_PASS)
    if ok:
        vm.mark()
        vm.send(f"echo MARK_FIXTURES; echo {SRC_PASS} | sudo -S sh -c '"
                "apt-get update -qq && apt-get install -y -qq "
                "--no-install-recommends gdisk ntfs-3g os-prober "
                ">/tmp/apt-fixture-tools.log 2>&1; echo APT_TOOLS_RC=$?'; "
                "SHRINK_DISK=" + disk_var("SHRINK")
                + "; echo DISKMAP shrink=$SHRINK_DISK; "
                f"echo {SRC_PASS} | sudo -S /tmp/dualboot-fixture.sh make "
                "$SHRINK_DISK shrink 20 plain; echo FIXTURES_DONE\n")
        ok &= vm.drain("fixtures", prompt, timeout=1800)
        vm.check(rb"FIXTURE_MADE shrink", "shrink fixture created")
        m = re.search(rb"DISKMAP shrink=(/dev/\S+)", vm.segment())
        check(bool(m), "dual-boot disk serial mapping discovered")
        SHRINK_DISK = m.group(1).decode() if m else "/dev/sdb"
        note(f"disk shrink={SHRINK_DISK}")
    if ok:
        # Remove dual-boot tools so the installer must apt-install them.
        vm.mark()
        vm.send(f"echo MARK_REMOVE_TOOLS; echo {SRC_PASS} | sudo -S "
                "apt-get remove -y -qq gdisk ntfs-3g os-prober "
                ">/tmp/apt-remove.log 2>&1; "
                "command -v ntfsresize sgdisk os-prober "
                "|| echo DUAL_TOOLS_REMOVED\n")
        ok &= vm.drain("remove-tools", prompt, timeout=900)
        vm.check(rb"DUAL_TOOLS_REMOVED",
                 "dual-boot tools removed (installer must apt-install)")
        shrink_hash_before = host_hash(vm, prompt, SRC_PASS,
                                       DISKS["shrink"], "shrink-before")
    BASE = (f"--user dualuser --hostname aegis-dual "
            "--timezone Asia/Kolkata --no-encrypt")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_TOOSMALL; echo {SRC_PASS} | sudo -S env "
                f"AEGIS_INSTALL_PASSWORD={DUAL_PASS} aegis-install "
                f"--disk $SHRINK_DISK --alongside --aegis-size-gb 2 "
                f"{BASE} --yes; echo TOOSMALL_RC=$?\n")
        ok &= vm.drain("toosmall", prompt, timeout=900)
        vm.check(rb"installer tools missing",
                 "alongside tools detected missing pre-modification")
        vm.check(rb"too small", "too-small AegisOS size refused")
        vm.check(rb"TOOSMALL_RC=2", "too-small exit 2")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_TOOLARGE; echo {SRC_PASS} | sudo -S env "
                f"AEGIS_INSTALL_PASSWORD={DUAL_PASS} aegis-install "
                f"--disk $SHRINK_DISK --alongside --aegis-size-gb 18 "
                f"{BASE} --yes; echo TOOLARGE_RC=$?\n")
        ok &= vm.drain("toolarge", prompt, timeout=600)
        vm.check(rb"too full for that shrink",
                 "too-large shrink refused (ntfs minimum + margin)")
        vm.check(rb"TOOLARGE_RC=2", "too-large exit 2")
    if ok:
        vm.mark()
        ok &= start_interactive(vm, SRC_PASS, "MARK_WRONGCONF",
                                "WRONGCONF_RC")
        vm.send(SHRINK_DISK + "\n")
        ok &= vm.wait_for(rb"Windows detected", 120, "windows detected")
        ok &= vm.wait_for(rb"Choice", 60, "mode choice")
        vm.send("1\n")
        ok &= vm.wait_for(rb"Space for AegisOS", 60, "size prompt")
        vm.send("8\n")
        ok &= vm.wait_for(rb"Username", 60, "prompt user")
        vm.send("dualuser\n")
        ok &= vm.wait_for(rb"Password for dualuser:", 60, "prompt pass")
        vm.send(DUAL_PASS + "\n")
        ok &= vm.wait_for(rb"Password for dualuser \(again\):", 60,
                          "prompt pass again")
        vm.send(DUAL_PASS + "\n")
        ok &= vm.wait_for(rb"Hostname", 60, "prompt hostname")
        vm.send("aegis-dual\n")
        ok &= vm.wait_for(rb"Timezone", 60, "prompt timezone")
        vm.send("Asia/Kolkata\n")
        ok &= vm.wait_for(rb"Encrypt the root", 60, "prompt encrypt")
        vm.send("n\n")
        ok &= vm.wait_for(re.escape(f"Type SHRINK {SHRINK_DISK}".encode()),
                          300, "prompt shrink confirm")
        vm.send("SHRINK /dev/wrong\n")
        ok &= vm.drain("wrongconf", prompt, 180)
        vm.check(rb"confirmation did not match",
                 "wrong SHRINK confirmation refused")
        vm.check(rb"WRONGCONF_RC=2", "wrong confirmation exit 2")
    if ok:
        shrink_hash_after = host_hash(vm, prompt, SRC_PASS,
                                      DISKS["shrink"], "shrink-after")
        check(shrink_hash_after == shrink_hash_before,
              "shrink disk byte-identical after all refusals")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_INSTALL_SHRINK; echo {SRC_PASS} | sudo -S env "
                f"AEGIS_INSTALL_PASSWORD={DUAL_PASS} aegis-install "
                f"--disk $SHRINK_DISK --alongside --aegis-size-gb 8 "
                f"{BASE} --yes; echo INSTALL_SHRINK_RC=$?\n")
        ok &= vm.drain("install-shrink", prompt, timeout=1800)
        vm.check(rb"shrinking Windows partition",
                 "shrink: ntfsresize shrink ran")
        vm.check(rb"existing ESP reused",
                 "shrink: existing ESP reused")
        vm.check(rb"installed alongside Windows",
                 "shrink: alongside install completed")
        vm.check(rb"GRUB menu has AegisOS \+ Windows Boot Manager",
                 "shrink: dual-boot menu reported")
        vm.check(rb"INSTALL_SHRINK_RC=0", "shrink: installer exit 0")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_INSPECT_SHRINK; echo {SRC_PASS} | sudo -S "
                "/tmp/dualboot-fixture.sh inspect $SHRINK_DISK shrink\n")
        ok &= vm.drain("inspect-shrink", prompt, timeout=900)
        vm.check(rb"ESP_MICROSOFT_OK",
                 "shrink: ESP Microsoft files byte-identical")
        vm.check(rb"ESP_AEGIS_DIR_OK", "shrink: EFI/AegisOS installed")
        vm.check(rb"WINDOWS_FILES_OK",
                 "shrink: Windows files intact after shrink")
        vm.check(rb"RECOVERY_OK", "shrink: recovery partition untouched")
        vm.check(rb"GRUB_WINDOWS_OK", "shrink: GRUB has Windows entry")
        vm.check(rb"GRUB_AEGIS_OK", "shrink: GRUB has AegisOS entry")
        vm.check(rb"dualuser:x:\d+:\d+:", "shrink: user created")
        vm.check_absent(rb"analyst:x:", "shrink: analyst removed")
        seg = vm.segment()
        m = re.search(rb"WIN_PART_BYTES=(\d+)", seg)
        check(bool(m) and 11 * 1024**3 < int(m.group(1)) < 13 * 1024**3,
              "shrink: Windows partition now about 12 GiB")
        m = re.search(rb"AEGIS_PART_BYTES=(\d+)", seg)
        check(bool(m) and 7 * 1024**3 < int(m.group(1)) < 9 * 1024**3,
              "shrink: AegisOS root about 8 GiB")
    if ok:
        ok &= vm.poweroff(SRC_PASS)
    else:
        vm.kill()

# --- Phase C: shrunk disk alone under UEFI ------------------------------------
if ok and "C" in PHASES and have_ovmf:
    vm = VM("C-shrink-uefi", [(DISKS["shrink"], "SHRINK")],
            uefi=True, vars_name="shrink-vars.fd")
    good, prompt = vm.login("dualuser", DUAL_PASS, "aegis-dual")
    ok &= check(good, "shrink UEFI: boots alone, created user logs in")
    if ok:
        vm.mark()
        vm.send("echo MARK_C; hostname; cat /etc/aegis-lab/state; "
                "ss -ltn | grep -E ':(8080|2222) ' || echo LAB_PORTS_CLOSED; "
                f"echo {DUAL_PASS} | sudo -S efibootmgr 2>/dev/null; "
                f"echo {DUAL_PASS} | sudo -S grep -i menuentry /boot/grub/grub.cfg | head -30; "
                "findmnt -no SOURCE /; findmnt -no SOURCE /boot/efi; "
                "saral version\n")
        ok &= vm.drain("c", prompt, 300)
        vm.check(rb"aegis-dual", "shrink UEFI: hostname correct")
        vm.check(rb"disabled", "shrink UEFI: lab off by default")
        vm.check(rb"LAB_PORTS_CLOSED", "shrink UEFI: lab ports closed")
        vm.check(rb"AegisOS", "shrink UEFI: AegisOS boot entry/menu")
        vm.check(rb"Windows Boot Manager",
                 "shrink UEFI: Windows in GRUB menu")
        vm.check(rb"Saral 0\.3\.0", "shrink UEFI: Saral present")
    if ok:
        vm.mark()
        pos = len(vm.buf)
        vm.send("exit\n")
        ok &= vm.wait_for(rb"login:", 120, "relogin prompt", start=pos)
        pos = len(vm.buf)
        vm.send("analyst\n")
        ok &= vm.wait_for(rb"Password:", 60, "analyst pass prompt",
                          start=pos)
        pos = len(vm.buf)
        vm.send("secure\n")
        rejected = vm.wait_for(rb"Login incorrect", 120,
                               "analyst rejected", start=pos)
        ok &= check(rejected, "shrink UEFI: analyst/secure rejected")
        good, prompt = vm.login("dualuser", DUAL_PASS, "aegis-dual")
        ok &= check(good, "shrink UEFI: dualuser logs back in")
    if ok:
        ok &= vm.poweroff(DUAL_PASS)
    else:
        vm.kill()

# --- Phase D: free-space install + hibernated/BitLocker refusals --------------
if ok and "D" in PHASES:
    (WORK / "free-vars.fd").unlink(missing_ok=True)
    vm = VM("D-session", [(DISKS["session"], "SESSION"),
                          (DISKS["free"], "FREE"),
                          (DISKS["hiber"], "HIBER"),
                          (DISKS["bitlocker"], "BITLOCKER")],
            uefi=True, vars_name="free-vars.fd")
    good, prompt = vm.login(SRC_USER, SRC_PASS, SRC_HOST)
    ok &= check(good, "free session boots via UEFI, login")
    if ok:
        ok &= setup_guest(vm, prompt, SRC_PASS)
    if ok:
        vm.mark()
        vm.send("echo MARK_REFUSAL_FIXTURES; FREE_DISK="
                + disk_var("FREE") + "; HIBER_DISK=" + disk_var("HIBER")
                + "; BITLOCKER_DISK=" + disk_var("BITLOCKER")
                + "; echo DISKMAP free=$FREE_DISK hiber=$HIBER_DISK "
                "bitlocker=$BITLOCKER_DISK; "
                f"echo {SRC_PASS} | sudo -S /tmp/dualboot-fixture.sh make "
                "$FREE_DISK free 12 plain; "
                f"echo {SRC_PASS} | sudo -S /tmp/dualboot-fixture.sh make "
                "$HIBER_DISK hiber 6 hibernated; "
                f"echo {SRC_PASS} | sudo -S /tmp/dualboot-fixture.sh make "
                "$BITLOCKER_DISK bitlocker 6 bitlocker; "
                "echo REFUSAL_FIXTURES_DONE\n")
        ok &= vm.drain("refusal-fixtures", prompt, timeout=900)
        vm.check(rb"FIXTURE_MADE free", "free fixture created")
        vm.check(rb"FIXTURE_MADE hiber", "hibernated fixture created")
        vm.check(rb"FIXTURE_MADE bitlocker", "BitLocker fixture created")
        m = re.search(rb"DISKMAP free=(/dev/\S+) hiber=(/dev/\S+) "
                      rb"bitlocker=(/dev/\S+)", vm.segment())
        if m:
            FREE_DISK, HIBER_DISK, BITLOCKER_DISK = (
                x.decode() for x in m.groups())
        hiber_hash_before = host_hash(vm, prompt, SRC_PASS,
                                      DISKS["hiber"], "hiber-before")
        bitlocker_hash_before = host_hash(vm, prompt, SRC_PASS,
                                          DISKS["bitlocker"],
                                          "bitlocker-before")
        # Free disk NTFS partition: starts after 1 MiB + 512 MiB ESP
        # + 16 MiB MSR, 12 GiB long (fixture layout).
        free_ntfs_before = host_hash(
            vm, prompt, SRC_PASS, DISKS["free"], "free-ntfs-before",
            offset=529 * 1024 * 1024, length=12 * 1024 ** 3)
    if ok:
        vm.mark()
        vm.send(f"echo MARK_HIBER_REFUSAL; echo {SRC_PASS} | sudo -S env "
                f"AEGIS_INSTALL_PASSWORD={FREE_PASS} aegis-install "
                "--disk $HIBER_DISK --alongside --aegis-size-gb 8 "
                "--user freeuser --hostname aegis-free "
                "--timezone Asia/Kolkata --no-encrypt --yes; "
                "echo HIBER_RC=$?\n")
        ok &= vm.drain("hiber-refusal", prompt, timeout=600)
        vm.check(rb"hibernated \(Fast Startup\)",
                 "hibernated Windows refused with Fast Startup fix")
        vm.check(rb"HIBER_RC=2", "hibernated exit 2")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_BITLOCKER_REFUSAL; echo {SRC_PASS} | sudo -S env "
                f"AEGIS_INSTALL_PASSWORD={FREE_PASS} aegis-install "
                "--disk $BITLOCKER_DISK --alongside --aegis-size-gb 8 "
                "--user freeuser --hostname aegis-free "
                "--timezone Asia/Kolkata --no-encrypt --yes; "
                "echo BITLOCKER_RC=$?\n")
        ok &= vm.drain("bitlocker-refusal", prompt, timeout=600)
        vm.check(rb"BitLocker-encrypted",
                 "BitLocker Windows refused")
        vm.check(rb"BITLOCKER_RC=2", "BitLocker exit 2")
    if ok:
        check(host_hash(vm, prompt, SRC_PASS, DISKS["hiber"],
                        "hiber-after") == hiber_hash_before,
              "hibernated disk byte-identical after refusal")
        check(host_hash(vm, prompt, SRC_PASS, DISKS["bitlocker"],
                        "bitlocker-after") == bitlocker_hash_before,
              "BitLocker disk byte-identical after refusal")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_INSTALL_FREE; echo {SRC_PASS} | sudo -S env "
                f"AEGIS_INSTALL_PASSWORD={FREE_PASS} aegis-install "
                "--disk $FREE_DISK --alongside --aegis-size-gb 8 "
                "--user freeuser --hostname aegis-free "
                "--timezone Asia/Kolkata --no-encrypt --yes; "
                "echo INSTALL_FREE_RC=$?\n")
        ok &= vm.drain("install-free", prompt, timeout=1800)
        vm.check(rb"using existing unallocated space",
                 "free: no-shrink path taken")
        vm.check(rb"installed alongside Windows",
                 "free: alongside install completed")
        vm.check(rb"INSTALL_FREE_RC=0", "free: installer exit 0")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_INSPECT_FREE; echo {SRC_PASS} | sudo -S "
                "/tmp/dualboot-fixture.sh inspect $FREE_DISK free\n")
        ok &= vm.drain("inspect-free", prompt, timeout=900)
        vm.check(rb"ESP_MICROSOFT_OK",
                 "free: ESP Microsoft files byte-identical")
        vm.check(rb"WINDOWS_FILES_OK", "free: Windows files intact")
        vm.check(rb"RECOVERY_OK", "free: recovery untouched")
        vm.check(rb"GRUB_WINDOWS_OK", "free: GRUB has Windows entry")
        check(host_hash(vm, prompt, SRC_PASS, DISKS["free"],
                        "free-ntfs-after",
                        offset=529 * 1024 * 1024,
                        length=12 * 1024 ** 3) == free_ntfs_before,
              "free: NTFS partition byte-identical (no shrink)")
    if ok:
        ok &= vm.poweroff(SRC_PASS)
    else:
        vm.kill()

# --- Phase E: free-space disk alone under UEFI ---------------------------------
if ok and "E" in PHASES and have_ovmf:
    vm = VM("E-free-uefi", [(DISKS["free"], "FREE")],
            uefi=True, vars_name="free-vars.fd")
    good, prompt = vm.login("freeuser", FREE_PASS, "aegis-free")
    ok &= check(good, "free UEFI: boots alone, created user logs in")
    if ok:
        vm.mark()
        vm.send("echo MARK_E; hostname; cat /etc/aegis-lab/state; "
                f"echo {FREE_PASS} | sudo -S grep -i menuentry /boot/grub/grub.cfg | head -30\n")
        ok &= vm.drain("e", prompt, 300)
        vm.check(rb"aegis-free", "free UEFI: hostname correct")
        vm.check(rb"disabled", "free UEFI: lab off by default")
        vm.check(rb"Windows Boot Manager",
                 "free UEFI: Windows in GRUB menu")
    if ok:
        ok &= vm.poweroff(FREE_PASS)
    else:
        vm.kill()

# --- Phase F: LUKS alongside install -------------------------------------------
if ok and "F" in PHASES:
    (WORK / "luks-vars.fd").unlink(missing_ok=True)
    vm = VM("F-session", [(DISKS["session"], "SESSION"),
                          (DISKS["luks"], "LUKSDB")],
            uefi=True, vars_name="luks-vars.fd")
    good, prompt = vm.login(SRC_USER, SRC_PASS, SRC_HOST)
    ok &= check(good, "luks session boots via UEFI, login")
    if ok:
        ok &= setup_guest(vm, prompt, SRC_PASS)
    if ok:
        vm.mark()
        vm.send("echo MARK_INSTALL_LUKS; LUKS_DISK="
                + disk_var("LUKSDB")
                + "; echo LUKS_DISK=$LUKS_DISK; "
                f"echo {SRC_PASS} | sudo -S /tmp/dualboot-fixture.sh make "
                "$LUKS_DISK luks 20 plain; "
                f"echo {SRC_PASS} | sudo -S env "
                f"AEGIS_INSTALL_PASSWORD={LUKS_USER_PASS} "
                f"AEGIS_INSTALL_LUKS_PASSPHRASE={LUKS_PASS} aegis-install "
                "--disk $LUKS_DISK --alongside --aegis-size-gb 10 "
                "--user luksdual --hostname aegis-luksdual "
                "--timezone Asia/Kolkata --encrypt --yes; "
                "echo INSTALL_LUKS_RC=$?\n")
        ok &= vm.drain("install-luks", prompt, timeout=1800)
        vm.check(rb"FIXTURE_MADE luks", "luks fixture created")
        vm.check(rb"shrinking Windows partition",
                 "luks: ntfsresize shrink ran")
        vm.check(rb"formatting LUKS2 root", "luks: LUKS2 format ran")
        vm.check(rb"installed alongside Windows",
                 "luks: alongside install completed")
        vm.check(rb"INSTALL_LUKS_RC=0", "luks: installer exit 0")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_INSPECT_LUKS; echo {SRC_PASS} | sudo -S "
                "/tmp/dualboot-fixture.sh inspect $LUKS_DISK luks; "
                "lsblk -f $LUKS_DISK\n")
        ok &= vm.drain("inspect-luks", prompt, timeout=900)
        vm.check(rb"ESP_MICROSOFT_OK",
                 "luks: ESP Microsoft files byte-identical")
        vm.check(rb"WINDOWS_FILES_OK",
                 "luks: Windows files intact after shrink")
        vm.check(rb"GRUB_WINDOWS_OK", "luks: GRUB has Windows entry")
        vm.check(rb"crypto\s+2", "luks: root partition is crypto_LUKS")
    if ok:
        ok &= vm.poweroff(SRC_PASS)
    else:
        vm.kill()

UNLOCK_PAT = rb"(Please unlock disk|Enter passphrase|passphrase for|Unlocking|aegis-root)"


def try_unlock(vm, passphrase, label, timeout=420):
    end = time.time() + timeout
    sent_vga = False
    while time.time() < end:
        r, _, _ = select.select([vm.master], [], [], 5)
        if r:
            try:
                data = os.read(vm.master, 65536)
            except OSError:
                break
            if not data:
                break
            emit(data)
            vm.buf += data
            if re.search(UNLOCK_PAT, vm.buf):
                note(f"{label}: unlock prompt on serial")
                vm.send(passphrase + "\n", pause=2)
                return True
            if re.search(rb"login:", vm.buf):
                return False
        if vm.q.poll() is not None:
            return False
        if not sent_vga and time.time() > end - timeout + 120:
            sent_vga = True
            note(f"{label}: typing passphrase on VGA console")
            vm.monitor(f"screendump {WORK}/dualboot-luks-{label}.ppm")
            vm.sendkey_text(passphrase)
            return True
    return False


# --- Phase G: LUKS disk alone under UEFI ----------------------------------------
if ok and "G" in PHASES and have_ovmf:
    vm = VM("G-luks-uefi", [(DISKS["luks"], "LUKSDB")],
            uefi=True, vars_name="luks-vars.fd")
    handled = try_unlock(vm, LUKS_PASS, "correct")
    check(handled, "luks UEFI: unlock prompt reached")
    good, prompt = vm.login("luksdual", LUKS_USER_PASS, "aegis-luksdual")
    ok &= check(good, "luks UEFI: unlocks, created user logs in")
    if ok:
        vm.mark()
        vm.send("echo MARK_G; hostname; findmnt -no SOURCE /; "
                "cat /etc/aegis-lab/state; getent passwd analyst; "
                f"echo ANALYST_RC=$?; echo {LUKS_USER_PASS} | sudo -S grep -i menuentry "
                "/boot/grub/grub.cfg | head -30; saral version\n")
        ok &= vm.drain("g", prompt, 300)
        vm.check(rb"aegis-luksdual", "luks UEFI: hostname correct")
        vm.check(rb"/dev/mapper/aegis-root",
                 "luks UEFI: root on LUKS mapper")
        vm.check(rb"disabled", "luks UEFI: lab off by default")
        vm.check(rb"ANALYST_RC=2", "luks UEFI: analyst account gone")
        vm.check(rb"Windows Boot Manager",
                 "luks UEFI: Windows in GRUB menu")
        vm.check(rb"Saral 0\.3\.0", "luks UEFI: Saral present")
    if ok:
        ok &= vm.poweroff(LUKS_USER_PASS)
    else:
        vm.kill()

httpd.shutdown()
note(f"finished ok={ok} checks {checks[0]}/{checks[1]} passed")
logf.close()
sys.exit(0 if ok and checks[0] == checks[1] else 1)
