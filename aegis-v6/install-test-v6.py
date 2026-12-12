#!/usr/bin/env python3
"""Installer test for AegisOS v6 (aegis-install, 2026-12-12).

End-to-end QEMU proof on COPIES (shipped image untouched):

  A. Source boot (v6 copy + blank 16 GiB + 1 GiB + mounted disk):
     install aegis-install from the host server (the shipped v6.0.0
     image predates it), point apt at a local host-served Debian
     package repo (sandbox guests have no external egress; the real
     apt path is the same code), then safety refusals — non-root,
     boot disk, partition target, too-small disk, mounted disk,
     wrong ERASE confirmation, missing confirmation — each refused
     with the target untouched. Then a non-interactive plain install
     (installer apt-installs its missing tools first), and target
     inspection (fstab/hostname/user/lab-off/ESP/machine-id/SSH keys).
  B. Boot the plain target ALONE (BIOS): created user logs in, sudo
     works, hostname/timezone correct, analyst/secure rejected at
     the login prompt, lab off, Saral present, aegis-update graceful
     offline.
  C. Boot the plain target under UEFI (OVMF): login + EFI runtime.
  D. Source boot again: INTERACTIVE install onto a blank disk with
     LUKS2 encryption, driven through the real prompts.
  E. Boot LUKS target, WRONG passphrase: must not unlock, no login.
  F. Boot LUKS target, correct passphrase: unlocks, login, root on
     /dev/mapper/aegis-root, lab off, analyst gone.

Usage: install-test-v6.py <image> <logfile>
Work dir: logs/install-work/ (apt-repo/ and ovmf/ fixtures live there).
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
PORT = 18081
HOST_URL = f"http://10.0.2.2:{PORT}"

USER_PASS = "testerpass123"
LUKS_USER_PASS = "lukuserpass123"
LUKS_PASS = "lukspass123"
WRONG_PASS = "wrongpass123"

PHASES = os.environ.get("INSTALL_TEST_PHASES", "ABCDEF")
checks = [0, 0]  # passed, total
ok = True


def note(msg):
    print(f"[install-test] {msg}", flush=True)


def check(cond, label):
    global ok
    checks[1] += 1
    if cond:
        checks[0] += 1
    print(f"[install-test] {'PASS' if cond else 'FAIL'} {label}", flush=True)
    ok = ok and bool(cond)
    return bool(cond)


# --- fixtures ---------------------------------------------------------------
installer_src = SRC / "src/bin/aegis-install"
installer_hash = hashlib.sha256(installer_src.read_bytes()).hexdigest()
shutil.copyfile(installer_src, WORK / "aegis-install")
assert (WORK / "apt-repo" / "Packages").exists(), \
    "apt-repo fixture missing (run prep-fixtures first)"
ovmf_code = WORK / "ovmf/usr/share/OVMF/OVMF_CODE_4M.fd"
ovmf_vars_src = WORK / "ovmf/usr/share/OVMF/OVMF_VARS_4M.fd"
have_ovmf = ovmf_code.exists() and ovmf_vars_src.exists()
note(f"installer sha256 {installer_hash}; OVMF {'present' if have_ovmf else 'MISSING'}")

if "A" in PHASES:
    for name in ("source.img", "plain.img", "luks.img", "small.img",
                 "mounted.img", "ovmf-vars.fd"):
        p = WORK / name
        if p.exists():
            p.unlink()
    note("copying shipped image to source.img (sparse; shipped untouched)")
    subprocess.run(["cp", "--sparse=always", IMG, str(WORK / "source.img")],
                   check=True)
    # Shipped grub.cfg hardcodes root=/dev/sda1, but kernel sdX naming
    # does not follow QEMU drive order when extra disks are attached.
    # Point the COPY at root=UUID= so the source boots regardless.
    src = WORK / "source.img"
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
    tmp = WORK / "grub.cfg.fixed"
    tmp.write_text(cfg)
    subprocess.run(["debugfs", "-w", "-R", "rm /boot/grub/grub.cfg", dev],
                   capture_output=True)
    subprocess.run(["debugfs", "-w", "-R",
                    f"write {tmp} /boot/grub/grub.cfg", dev],
                   capture_output=True, check=True)
    note(f"source copy grub root=UUID={uuid}")
    for name, gib in (("plain.img", 16), ("luks.img", 16),
                      ("small.img", 1), ("mounted.img", 2)):
        with open(WORK / name, "wb") as f:
            f.truncate(gib * 1024 ** 3)
else:
    note(f"INSTALL_TEST_PHASES={PHASES}: reusing existing work disks")
    if "D" in PHASES:
        with open(WORK / "luks.img", "wb") as f:
            f.truncate(16 * 1024 ** 3)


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
    def __init__(self, label, drives, uefi=False):
        self.label = label
        self.buf = b""
        self.seg = 0
        self.drain_n = 0
        args = ["qemu-system-x86_64", "-m", "2048", "-smp", "2",
                "-machine", "pc", "-cpu", "qemu64"]
        if uefi:
            vars_copy = WORK / "ovmf-vars.fd"
            shutil.copyfile(ovmf_vars_src, vars_copy)
            args += ["-drive", f"if=pflash,format=raw,readonly=on,file={ovmf_code}",
                     "-drive", f"if=pflash,format=raw,file={vars_copy}"]
        for i, (d, serial) in enumerate(drives):
            # Explicit serials: kernel sdX naming order does NOT follow
            # QEMU drive index (primary-slave vs secondary-master probe
            # order), so tests identify disks by /dev/disk/by-id serial.
            args += ["-drive", f"file={d},format=raw,if=none,id=drive{i}",
                     "-device", f"ide-hd,drive=drive{i},bus=ide.{i // 2},"
                                f"unit={i % 2},serial={serial}"]
        self.monitor_path = str(WORK / f"monitor-{label}.sock")
        if os.path.exists(self.monitor_path):
            os.unlink(self.monitor_path)
        args += ["-netdev", "user,id=net0", "-device", "e1000,netdev=net0",
                 "-display", "vnc=127.0.0.1:5",
                 "-monitor", f"unix:{self.monitor_path},server,nowait",
                 "-serial", "stdio"]
        note(f"boot {label}: drives={[(Path(d).name, ser) for d, ser in drives]} uefi={uefi}")
        self.master, slave = pty.openpty()
        self.q = subprocess.Popen(args, stdin=slave, stdout=slave,
                                  stderr=slave, close_fds=True)
        os.close(slave)

    def wait_for(self, pat, timeout, label, start=0):
        end = time.time() + timeout
        while time.time() < end:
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
        m = f"INSTDR{self.drain_n}_{label}"
        self.send(f"echo {m}\n")
        pat = re.compile(m.encode() + rb"\r+\n.*?" + prompt, re.DOTALL)
        return self.wait_for(pat, timeout, f"drain {label}")

    def login(self, user, password, hostname):
        prompt = re.escape(f"{user}@{hostname}:~".encode())
        # recent window: on re-login the prompt may already be printed
        pos = max(0, len(self.buf) - 4096)
        good = self.wait_for(rb"login:", 900, "login prompt", start=pos)
        if good:
            time.sleep(2)  # getty terminal reset after prompt
            pos = len(self.buf)
            self.send(user + "\n")
            good = self.wait_for(rb"Password:", 60, "password prompt", start=pos)
        if good:
            pos = len(self.buf)
            self.send(password + "\n")
            good = self.wait_for(prompt, 120, "shell prompt", start=pos)
        return good, prompt

    def poweroff(self, password):
        self.send("\n", pause=2)
        # --force: TCG shutdown otherwise stalls for many minutes
        # stopping user sessions; disks are synced first.
        self.send(f"sync; echo {password} | sudo -S systemctl poweroff --force --force\n")
        try:
            self.q.wait(timeout=180)
            note(f"{self.label} powered off rc={self.q.returncode}")
            return True
        except subprocess.TimeoutExpired:
            note(f"{self.label} shell poweroff slow; ACPI powerdown via monitor")
            self.monitor("system_powerdown")
        try:
            self.q.wait(timeout=240)
            note(f"{self.label} powered off (ACPI) rc={self.q.returncode}")
            return True
        except subprocess.TimeoutExpired:
            note(f"{self.label} poweroff timeout; terminating")
            self.q.terminate()
            try:
                self.q.wait(timeout=25)
            except subprocess.TimeoutExpired:
                self.q.kill()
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



def start_interactive(vm, marker, rc_name):
    """Run sudo aegis-install on the real tty (piping the sudo password
    would make stdin a pipe and the installer rightly refuse prompts).
    Answer sudo's own password prompt if it appears."""
    vm.send(f"echo {marker}; sudo aegis-install; echo {rc_name}=$?\n")
    end = time.time() + 180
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
            if b"[sudo] password" in vm.buf[vm.seg:]:
                vm.send("secure\n")
                # clear so we don't answer twice
                vm.seg = len(vm.buf)
            if b"Target disk" in vm.buf:
                return True
        if vm.q.poll() is not None:
            return False
    return False

SUDO = "echo secure | sudo -S"
SRC_PROMPT = rb"analyst@aegis:~"

# --- Phase A: safety refusals + plain install --------------------------------
if "A" in PHASES:
    vm = VM("A-source", [(WORK / "source.img", "SOURCE"),
                         (WORK / "plain.img", "PLAIN"),
                         (WORK / "small.img", "SMALL"),
                         (WORK / "mounted.img", "MOUNTED")])
    good, _ = vm.login("analyst", "secure", "aegis")
    ok &= good
    if ok:
        vm.mark()
        vm.send(f"echo MARK_SETUP; curl -fsSL {HOST_URL}/aegis-install -o /tmp/aegis-install && {SUDO} install -m 755 /tmp/aegis-install /usr/local/bin/aegis-install && sha256sum /usr/local/bin/aegis-install; command -v rsync grub-install cryptsetup sfdisk || echo TOOLS_MISSING_AS_SHIPPED; {SUDO} sh -c 'printf \"deb [trusted=yes] {HOST_URL}/apt-repo/ ./\\n\" > /etc/apt/sources.list; rm -f /etc/apt/sources.list.d/*'; lsblk -dn -o NAME,SIZE,TYPE; PLAIN_DISK=$(readlink -f /dev/disk/by-id/ata-QEMU_HARDDISK_PLAIN); SMALL_DISK=$(readlink -f /dev/disk/by-id/ata-QEMU_HARDDISK_SMALL); MOUNTED_DISK=$(readlink -f /dev/disk/by-id/ata-QEMU_HARDDISK_MOUNTED); echo DISKMAP plain=$PLAIN_DISK small=$SMALL_DISK mounted=$MOUNTED_DISK\n")
        ok &= vm.drain("setup", SRC_PROMPT, 300)
        vm.check(re.escape(installer_hash).encode(), "aegis-install delivered to guest (hash match)")
        vm.check(rb"TOOLS_MISSING_AS_SHIPPED", "shipped image lacks installer tools (as documented)")
        m = re.search(rb"DISKMAP plain=(/dev/\S+) small=(/dev/\S+) mounted=(/dev/\S+)", vm.segment())
        check(bool(m), "disk serial mapping discovered")
        PLAIN_DISK, SMALL_DISK, MOUNTED_DISK = (x.decode() for x in m.groups()) if m else ("/dev/sdb", "/dev/sdc", "/dev/sdd")
        note(f"disk map plain={PLAIN_DISK} small={SMALL_DISK} mounted={MOUNTED_DISK}")

    BASE_ARGS = "--user tester --hostname aegis-test --timezone Asia/Kolkata --no-encrypt"
    if ok:
        vm.mark()
        vm.send(f"echo MARK_NOROOT; AEGIS_INSTALL_PASSWORD={USER_PASS} aegis-install --disk $PLAIN_DISK {BASE_ARGS} --yes; echo NOROOT_RC=$?\n")
        ok &= vm.drain("noroot", SRC_PROMPT)
        vm.check(rb"needs root", "non-root refused")
        vm.check(rb"NOROOT_RC=2", "non-root exit 2")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_BOOTDISK; {SUDO} env AEGIS_INSTALL_PASSWORD={USER_PASS} aegis-install --disk /dev/sda {BASE_ARGS} --yes; echo BOOTDISK_RC=$?\n")
        ok &= vm.drain("bootdisk", SRC_PROMPT)
        vm.check(rb"disk the running system booted from", "boot disk refused")
        vm.check(rb"BOOTDISK_RC=2", "boot disk exit 2")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_PART; {SUDO} env AEGIS_INSTALL_PASSWORD={USER_PASS} aegis-install --disk /dev/sda1 {BASE_ARGS} --yes; echo PART_RC=$?\n")
        ok &= vm.drain("part", SRC_PROMPT)
        vm.check(rb"not a whole disk", "partition target refused")
        vm.check(rb"PART_RC=2", "partition exit 2")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_SMALL; {SUDO} env AEGIS_INSTALL_PASSWORD={USER_PASS} aegis-install --disk $SMALL_DISK {BASE_ARGS} --yes; echo SMALL_RC=$?\n")
        ok &= vm.drain("small", SRC_PROMPT)
        vm.check(rb"too small", "too-small disk refused")
        vm.check(rb"SMALL_RC=2", "too-small exit 2")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_MOUNTED; {SUDO} mkfs.ext4 -q -F $MOUNTED_DISK && {SUDO} mkdir -p /mnt/mounted-test && {SUDO} mount $MOUNTED_DISK /mnt/mounted-test && {SUDO} env AEGIS_INSTALL_PASSWORD={USER_PASS} aegis-install --disk $MOUNTED_DISK {BASE_ARGS} --yes; echo MOUNTED_RC=$?; {SUDO} umount /mnt/mounted-test\n")
        ok &= vm.drain("mounted", SRC_PROMPT, 300)
        vm.check(rb"is mounted at", "mounted disk refused")
        vm.check(rb"MOUNTED_RC=2", "mounted exit 2")
    if ok:
        # Wrong typed confirmation, through the real prompts.
        vm.mark()
        ok &= start_interactive(vm, "MARK_WRONGCONF", "WRONGCONF_RC")
        vm.send(PLAIN_DISK + "\n")
        ok &= vm.wait_for(rb"Username", 60, "prompt user")
        vm.send("tester\n")
        ok &= vm.wait_for(rb"Password for tester:", 60, "prompt password")
        vm.send(USER_PASS + "\n")
        ok &= vm.wait_for(rb"Password for tester \(again\):", 60, "prompt password again")
        vm.send(USER_PASS + "\n")
        ok &= vm.wait_for(rb"Hostname", 60, "prompt hostname")
        vm.send("aegis-test\n")
        ok &= vm.wait_for(rb"Timezone", 60, "prompt timezone")
        vm.send("Asia/Kolkata\n")
        ok &= vm.wait_for(rb"Encrypt the root", 60, "prompt encrypt")
        vm.send("n\n")
        ok &= vm.wait_for(re.escape(f"Type ERASE {PLAIN_DISK}".encode()), 60, "prompt erase")
        vm.send("ERASE /dev/sda\n")
        ok &= vm.drain("wrongconf", SRC_PROMPT, 120)
        vm.check(rb"confirmation did not match", "wrong ERASE confirmation refused")
        vm.check(rb"WRONGCONF_RC=2", "wrong confirmation exit 2")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_NOCONF; {SUDO} env AEGIS_INSTALL_PASSWORD={USER_PASS} aegis-install --disk $PLAIN_DISK {BASE_ARGS} </dev/null; echo NOCONF_RC=$?; {SUDO} blkid $PLAIN_DISK; echo TARGET_BLKID_RC=$?\n")
        ok &= vm.drain("noconf", SRC_PROMPT)
        vm.check(rb"confirmation required", "missing confirmation refused (non-tty)")
        vm.check(rb"NOCONF_RC=2", "missing confirmation exit 2")
        vm.check(rb"TARGET_BLKID_RC=2", "target disk untouched after all refusals (no filesystem)")
    if ok:
        vm.mark()
        vm.send(f"echo MARK_INSTALL_PLAIN; {SUDO} env AEGIS_INSTALL_PASSWORD={USER_PASS} aegis-install --disk $PLAIN_DISK {BASE_ARGS} --yes; echo INSTALL_PLAIN_RC=$?\n")
        ok &= vm.drain("install-plain", SRC_PROMPT, timeout=1800)
        vm.check(rb"installer tools missing", "missing tools detected pre-wipe")
        vm.check(rb"installer tools: installed", "tools apt-installed before wipe")
        vm.check(rb"partitioning /dev/sd.", "plain: partitioning ran")
        vm.check(rb"copying rootfs", "plain: rootfs copy ran")
        vm.check(rb"installing GRUB \(UEFI \+ BIOS\)", "plain: GRUB install ran")
        vm.check(rb"AegisOS installed on /dev/sd.", "plain: install completed")
        vm.check(rb"INSTALL_PLAIN_RC=0", "plain: installer exit 0")
    if ok:
        vm.mark()
        vm.send("echo MARK_INSPECT; lsblk -f $PLAIN_DISK; "
                f"{SUDO} mkdir -p /mnt/check /mnt/check-esp && {SUDO} mount -o ro ${{PLAIN_DISK}}3 /mnt/check && {SUDO} mount -o ro ${{PLAIN_DISK}}2 /mnt/check-esp; "
                "cat /mnt/check/etc/fstab; cat /mnt/check/etc/hostname; cat /mnt/check/etc/timezone; "
                "grep -E '^(tester|analyst):' /mnt/check/etc/passwd; echo PASSWD_GREP_RC=$?; "
                "cat /mnt/check/etc/aegis-lab/state; cat /mnt/check/etc/aegis-version; "
                "ls /mnt/check-esp/EFI/BOOT/; grep -m1 'linux.*root=' /mnt/check/boot/grub/grub.cfg; "
                "echo SRC_MACHINE_ID=$(cat /etc/machine-id); echo TGT_MACHINE_ID=$(cat /mnt/check/etc/machine-id); "
                f"{SUDO} ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub; {SUDO} ssh-keygen -lf /mnt/check/etc/ssh/ssh_host_ed25519_key.pub; "
                f"{SUDO} umount /mnt/check-esp /mnt/check\n")
        ok &= vm.drain("inspect", SRC_PROMPT, 300)
        vm.check(rb"UUID=\S+ / ext4", "target fstab root by UUID")
        vm.check(rb"UUID=\S+ /boot/efi vfat", "target fstab ESP by UUID")
        vm.check(rb"aegis-test", "target hostname written")
        vm.check(rb"Asia/Kolkata", "target timezone written")
        vm.check(rb"tester:x:\d+:\d+:", "target user created")
        vm.check_absent(rb"analyst:x:", "target analyst account removed")
        vm.check(rb"disabled", "target lab state disabled")
        vm.check(rb"6\.0\.0", "target version file kept")
        vm.check(rb"BOOTX64\.EFI", "ESP has removable UEFI fallback")
        seg = vm.segment()
        m_src = re.search(rb"SRC_MACHINE_ID=([0-9a-f]+)", seg)
        m_tgt = re.search(rb"TGT_MACHINE_ID=([0-9a-f]+)", seg)
        check(bool(m_src and m_tgt and m_src.group(1) != m_tgt.group(1)),
              "target machine-id regenerated (differs from source)")
        fps = re.findall(rb"SHA256:([A-Za-z0-9+/=]+)", seg)
        check(len(fps) >= 2 and fps[0] != fps[1],
              "target SSH host keys regenerated (fingerprint differs)")
    if ok:
        ok &= vm.poweroff("secure")
    else:
        vm.kill()

# --- Phase B: plain target alone, BIOS ---------------------------------------
if ok and "B" in PHASES:
    vm = VM("B-plain-bios", [(WORK / "plain.img", "PLAIN")])
    good, prompt = vm.login("tester", USER_PASS, "aegis-test")
    ok &= check(good, "plain BIOS: created user logs in on target alone")
    if ok:
        vm.mark()
        vm.send("echo MARK_B; hostname; timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone; "
                "id; echo " + USER_PASS + " | sudo -S id -u; cat /etc/aegis-lab/state; "
                "systemctl is-active aegis-labapp.service || true; ss -ltn | grep -E ':(8080|2222) ' || echo LAB_PORTS_CLOSED; "
                "saral version; cat /etc/aegis-version; ls /usr/share/aegis/LOGO-SLOT-README.md; "
                "aegis-update check; echo UPDATE_CHECK_RC=$?; lsblk -dn -o NAME,SIZE,TYPE; findmnt -no SOURCE /; findmnt -no SOURCE /boot/efi\n")
        ok &= vm.drain("b", prompt, 300)
        vm.check(rb"aegis-test", "plain BIOS: hostname correct")
        vm.check(rb"Asia/Kolkata", "plain BIOS: timezone correct")
        vm.check(rb"groups=.*sudo", "plain BIOS: user in sudo group")
        vm.check(rb"(password for tester: 0|uid=0\(root\))", "plain BIOS: sudo works (uid 0)")
        vm.check(rb"disabled", "plain BIOS: lab off by default")
        vm.check(rb"LAB_PORTS_CLOSED", "plain BIOS: lab ports closed")
        vm.check(rb"Saral 0\.3\.0", "plain BIOS: Saral present")
        vm.check(rb"6\.0\.0", "plain BIOS: version 6.0.0")
        vm.check(rb"LOGO-SLOT-README", "plain BIOS: logo slot carried over")
        vm.check(rb"/dev/sda3", "plain BIOS: root mounted from installed partition")
        vm.check(rb"/dev/sda2", "plain BIOS: ESP mounted at /boot/efi")
        seg = vm.segment()
        check(bool(re.search(rb"cannot reach the GitHub API|You are up to date|Latest release", seg)),
              "plain BIOS: aegis-update runs (graceful offline in sandbox)")
    if ok:
        # analyst/secure must be rejected at the real login prompt.
        vm.mark()
        pos = len(vm.buf)
        vm.send("exit\n")
        ok &= vm.wait_for(rb"login:", 120, "relogin prompt", start=pos)
        pos = len(vm.buf)
        vm.send("analyst\n")
        ok &= vm.wait_for(rb"Password:", 60, "analyst password prompt", start=pos)
        pos = len(vm.buf)
        vm.send("secure\n")
        rejected = vm.wait_for(rb"Login incorrect", 120, "analyst rejected", start=pos)
        ok &= check(rejected, "plain BIOS: analyst/secure rejected at login")
        good, prompt = vm.login("tester", USER_PASS, "aegis-test")
        ok &= check(good, "plain BIOS: tester logs back in")
    if ok:
        ok &= vm.poweroff(USER_PASS)
    else:
        vm.kill()

# --- Phase C: plain target under UEFI -----------------------------------------
if ok and "C" in PHASES and have_ovmf:
    vm = VM("C-plain-uefi", [(WORK / "plain.img", "PLAIN")], uefi=True)
    good, prompt = vm.login("tester", USER_PASS, "aegis-test")
    ok &= check(good, "plain UEFI: boots and created user logs in")
    if ok:
        vm.mark()
        vm.send("echo MARK_C; ls /sys/firmware/efi >/dev/null && echo EFI_RUNTIME_PRESENT; "
                "echo " + USER_PASS + " | sudo -S efibootmgr 2>/dev/null | head -5; hostname\n")
        ok &= vm.drain("c", prompt, 300)
        vm.check(rb"EFI_RUNTIME_PRESENT", "plain UEFI: EFI runtime present")
        vm.check(rb"aegis-test", "plain UEFI: hostname correct")
    if ok:
        ok &= vm.poweroff(USER_PASS)
    else:
        vm.kill()
elif ok and "C" in PHASES:
    note("OVMF unavailable: UEFI boot UNPROVEN (ESP contents verified in phase A)")

# --- Phase D: interactive LUKS install -----------------------------------------
if ok and "D" in PHASES:
    vm = VM("D-source-luks", [(WORK / "source.img", "SOURCE"), (WORK / "luks.img", "LUKS")])
    good, _ = vm.login("analyst", "secure", "aegis")
    ok &= good
    LUKS_DISK = "/dev/sdb"
    if ok:
        vm.mark()
        vm.send(f"echo MARK_LUKSDISK; curl -fsSL {HOST_URL}/aegis-install -o /tmp/aegis-install && {SUDO} install -m 755 /tmp/aegis-install /usr/local/bin/aegis-install; LUKS_DISK=$(readlink -f /dev/disk/by-id/ata-QEMU_HARDDISK_LUKS); echo LUKSDISK=$LUKS_DISK; lsblk -dn -o NAME,SIZE,TYPE\n")
        ok &= vm.drain("luks-disk", SRC_PROMPT, 120)
        m = re.search(rb"LUKSDISK=(/dev/\S+)", vm.segment())
        if m:
            LUKS_DISK = m.group(1).decode()
        note(f"luks disk {LUKS_DISK}")
    if ok:
        vm.mark()
        ok &= start_interactive(vm, "MARK_INSTALL_LUKS", "INSTALL_LUKS_RC")
        vm.send(LUKS_DISK + "\n")
        ok &= vm.wait_for(rb"Username", 60, "luks prompt user")
        vm.send("tester2\n")
        ok &= vm.wait_for(rb"Password for tester2:", 60, "luks prompt password")
        vm.send(LUKS_USER_PASS + "\n")
        ok &= vm.wait_for(rb"Password for tester2 \(again\):", 60, "luks prompt password again")
        vm.send(LUKS_USER_PASS + "\n")
        ok &= vm.wait_for(rb"Hostname", 60, "luks prompt hostname")
        vm.send("aegis-luks\n")
        ok &= vm.wait_for(rb"Timezone", 60, "luks prompt timezone")
        vm.send("Asia/Kolkata\n")
        ok &= vm.wait_for(rb"Encrypt the root", 60, "luks prompt encrypt")
        vm.send("y\n")
        ok &= vm.wait_for(rb"LUKS passphrase", 60, "luks prompt passphrase")
        vm.send(LUKS_PASS + "\n")
        ok &= vm.wait_for(rb"LUKS passphrase.*\(again\):", 60, "luks prompt passphrase again")
        vm.send(LUKS_PASS + "\n")
        ok &= vm.wait_for(re.escape(f"Type ERASE {LUKS_DISK}".encode()), 120, "luks prompt erase")
        vm.send(f"ERASE {LUKS_DISK}\n")
        ok &= vm.drain("install-luks", SRC_PROMPT, timeout=1800)
        vm.check(rb"formatting LUKS2 root", "luks: LUKS2 format ran")
        vm.check(rb"AegisOS installed on /dev/sd.", "luks: interactive install completed")
        vm.check(rb"LUKS2-encrypted", "luks: summary reports encryption")
        vm.check(rb"INSTALL_LUKS_RC=0", "luks: installer exit 0")
    if ok:
        vm.mark()
        vm.send("echo MARK_LUKS_LSBLK; lsblk -f $LUKS_DISK\n")
        ok &= vm.drain("luks-lsblk", SRC_PROMPT, 120)
        vm.check(rb"crypto\s+2", "luks: root partition is crypto_LUKS")
    if ok:
        ok &= vm.poweroff("secure")
    else:
        vm.kill()

UNLOCK_PAT = rb"(Please unlock disk|Enter passphrase|passphrase for|Unlocking|aegis-root)"


def try_unlock(vm, passphrase, label, timeout=420):
    """Wait for the initramfs unlock prompt (serial or Plymouth/VGA).
    Returns True if a prompt was seen/handled."""
    end = time.time() + timeout
    sent_serial = False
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
                note(f"{label}: unlock prompt on serial; sending passphrase")
                vm.send(passphrase + "\n", pause=2)
                return True
            if re.search(rb"login:", vm.buf):
                return False
        if vm.q.poll() is not None:
            return False
        # Plymouth may ask on the VGA console instead of serial: after
        # 120 s with no serial prompt and no login, type it there.
        if not sent_serial and time.time() > end - timeout + 120:
            sent_serial = True
            note(f"{label}: no serial unlock prompt after 120 s; "
                 "typing passphrase on VGA console (Plymouth) via sendkey")
            vm.monitor(f"screendump {WORK}/luks-{label}.ppm")
            vm.sendkey_text(passphrase)
            return True
    return False


# --- Phase E: LUKS wrong passphrase ---------------------------------------------
if ok and "E" in PHASES:
    vm = VM("E-luks-wrong", [(WORK / "luks.img", "LUKS")])
    handled = try_unlock(vm, WRONG_PASS, "wrong")
    check(handled, "luks wrong: unlock prompt reached")
    # Give it time to reject and re-prompt / drop to initramfs shell.
    deadline = time.time() + 240
    unlocked = False
    while time.time() < deadline:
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
            if re.search(rb"login:", vm.buf):
                unlocked = True
                break
            if re.search(rb"(No key available|failed|initramfs\)|emergency)",
                         vm.buf):
                break
    check(not unlocked and not re.search(rb"login:", vm.buf),
          "luks wrong: wrong passphrase does NOT unlock (no login prompt)")
    vm.monitor(f"screendump {WORK}/luks-wrong-after.ppm")
    vm.kill()

# --- Phase F: LUKS correct passphrase ---------------------------------------------
if ok and "F" in PHASES:
    vm = VM("F-luks-correct", [(WORK / "luks.img", "LUKS")])
    handled = try_unlock(vm, LUKS_PASS, "correct")
    check(handled, "luks correct: unlock prompt reached")
    good, prompt = vm.login("tester2", LUKS_USER_PASS, "aegis-luks")
    ok &= check(good, "luks correct: unlocks and created user logs in")
    if ok:
        vm.mark()
        vm.send("echo MARK_F; hostname; findmnt -no SOURCE /; lsblk -f; "
                "cat /etc/aegis-lab/state; getent passwd analyst; echo ANALYST_RC=$?; "
                "echo " + LUKS_USER_PASS + " | sudo -S id -u; saral version\n")
        ok &= vm.drain("f", prompt, 300)
        vm.check(rb"aegis-luks", "luks correct: hostname correct")
        vm.check(rb"/dev/mapper/aegis-root", "luks correct: root on LUKS mapper")
        vm.check(rb"disabled", "luks correct: lab off by default")
        vm.check(rb"ANALYST_RC=2", "luks correct: analyst account gone")
        vm.check(rb"Saral 0\.3\.0", "luks correct: Saral present")
    if ok:
        ok &= vm.poweroff(LUKS_USER_PASS)
    else:
        vm.kill()

httpd.shutdown()
note(f"finished ok={ok} checks {checks[0]}/{checks[1]} passed")
logf.close()
sys.exit(0 if ok and checks[0] == checks[1] else 1)
