#!/usr/bin/env python3
"""Boot AegisOS ISO in QEMU (BIOS or UEFI), serial login, GUI unlock, screenshots.
Usage: iso-test.py <iso> <bios|uefi> <logfile> [gui]
"""
import os, pty, re, select, socket, subprocess, sys, time, json, atexit
from pathlib import Path

ISO, MODE, LOG = sys.argv[1], sys.argv[2], sys.argv[3]
GUI = len(sys.argv) > 4 and sys.argv[4] == "gui"
SHOTS = Path.home() / "workspace/goals/secureos-real-bootable-cybersecurity-os/files"
SHOTS.mkdir(parents=True, exist_ok=True)
MON = f"/tmp/aegis-iso-{MODE}-mon.sock"; QMP = f"/tmp/aegis-iso-{MODE}-qmp.sock"
for p in (MON, QMP):
    try: os.unlink(p)
    except OSError: pass
logf = open(LOG, "wb", buffering=0)
def emit(b):
    logf.write(b); sys.stdout.buffer.write(b); sys.stdout.buffer.flush()

cmd = ["qemu-system-x86_64", "-m", "2048", "-machine", "pc", "-cpu", "qemu64", "-smp", "4",
       "-cdrom", ISO, "-boot", "d",
       "-netdev", "user,id=net0", "-device", "e1000,netdev=net0",
       "-device", "virtio-vga", "-device", "qemu-xhci", "-device", "usb-tablet", "-device", "usb-kbd",
       "-display", "vnc=:2", "-serial", "stdio",
       "-monitor", f"unix:{MON},server,nowait", "-qmp", f"unix:{QMP},server,nowait"]
if MODE == "uefi":
    vars_copy = f"/tmp/aegis-ovmf-vars-{os.getpid()}.fd"
    subprocess.run(["cp", "/usr/share/OVMF/OVMF_VARS_4M.fd", vars_copy], check=True)
    cmd += ["-drive", "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd",
            "-drive", f"if=pflash,format=raw,file={vars_copy}"]
master, slave = pty.openpty()
q = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, close_fds=True)
os.close(slave)
def _kill():
    try: q.terminate(); q.wait(timeout=10)
    except Exception:
        try: q.kill()
        except Exception: pass
atexit.register(_kill)
buf = b""
def wait_for(pat, timeout, label):
    global buf
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([master], [], [], 5)
        if r:
            try: data = os.read(master, 65536)
            except OSError: break
            if not data: break
            emit(data); buf += data
            if re.search(pat, buf):
                print(f"\n[iso-test] MATCH {label}\n", flush=True); return True
        if q.poll() is not None:
            print(f"\n[iso-test] QEMU EXITED rc={q.returncode}\n", flush=True); return False
    print(f"\n[iso-test] TIMEOUT {label}: {pat}\n", flush=True); return False
def send(s):
    os.write(master, s.encode()); time.sleep(1.0)
def screendump(name):
    ppm = f"/tmp/aegis-iso-{name}.ppm"; png = str(SHOTS / f"aegis-iso-{name}.png")
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(20); s.connect(MON)
        time.sleep(0.5)
        try: s.recv(65536)
        except socket.timeout: pass
        s.sendall(f"screendump {ppm}\n".encode()); time.sleep(2); s.close()
    except Exception as e:
        print(f"[iso-test] screendump {name} FAILED {e}", flush=True); return None
    time.sleep(1)
    try:
        from PIL import Image
        im = Image.open(ppm); im.save(png)
        print(f"[iso-test] screenshot {png} {im.size}", flush=True); return png
    except Exception as e:
        print(f"[iso-test] convert {name} FAILED {e}", flush=True); return None
def qmp(events):
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(20); s.connect(QMP)
        f = s.makefile("rw", buffering=1, encoding="utf-8"); f.readline()
        f.write(json.dumps({"execute": "qmp_capabilities"}) + "\n"); f.flush(); f.readline()
        f.write(json.dumps({"execute": "input-send-event", "arguments": {"events": events}}) + "\n"); f.flush()
        r = f.readline(); s.close(); return r.strip()
    except Exception as e:
        print(f"[iso-test] qmp FAILED {e}", flush=True); return None
def type_text(text):
    for ch in text:
        code = "ret" if ch == "\n" else ch
        qmp([{"type": "key", "data": {"down": True, "key": {"type": "qcode", "data": code}}}])
        time.sleep(0.08)
        qmp([{"type": "key", "data": {"down": False, "key": {"type": "qcode", "data": code}}}])
        time.sleep(0.08)

time.sleep(20); screendump(f"{MODE}-boot")
ok = wait_for(rb"aegis login:|login:", 900, "login prompt")
if ok:
    send("analyst\n"); ok = wait_for(rb"Password:", 60, "password prompt")
if ok:
    buf = b""; send("secure\n"); ok = wait_for(rb"analyst@aegis", 120, "shell prompt")
if ok:
    buf = b""
    send("echo MARK_ISO; findmnt -no SOURCE,FSTYPE,OPTIONS /; findmnt /run/live/medium 2>/dev/null; ls /run/live/medium/live/ 2>/dev/null; cat /proc/cmdline; ls /usr/share/aegis/logo.png; command -v aegis-install aegis-gui; echo MARK_ISO_DONE\n")
    ok = wait_for(rb"MARK_ISO_DONE", 120, "live checks")
    screendump(f"{MODE}-console")
if ok and GUI:
    send("cat > /tmp/inject.py <<'PYEOF'\nimport fcntl, os, termios, time\ndef typ(s, d=0.08):\n    fd = os.open('/dev/tty1', os.O_RDWR)\n    for ch in s:\n        fcntl.ioctl(fd, termios.TIOCSTI, ch.encode()); time.sleep(d)\n    os.close(fd)\ntyp('analyst\\n'); time.sleep(2); typ('secure\\n'); time.sleep(3)\ntyp('aegis-gui > /tmp/gui.log 2>&1\\n'); print('INJECTED')\nPYEOF\n")
    time.sleep(2)
    buf = b""; send("echo secure | sudo -S python3 /tmp/inject.py\n")
    ok = wait_for(rb"INJECTED", 120, "injector")
    if ok:
        time.sleep(150); screendump(f"{MODE}-lock")
        buf = b""; send("pgrep -af 'Hyprland|qs -c aegis'; echo GUI_CHECK_DONE\n")
        wait_for(rb"GUI_CHECK_DONE", 120, "gui processes")
        type_text("secure\n"); time.sleep(25); screendump(f"{MODE}-desktop")
print(f"[iso-test] RESULT mode={MODE} gui={GUI} ok={ok}", flush=True)
sys.exit(0 if ok else 1)
