# AegisOS FAQ

**Is AegisOS a real OS or a web demo?**
A real bootable Debian 13 system: kernel 6.12, systemd, Hyprland
desktop, Chrome, security tools, and a Red vs Blue lab. It boots
in QEMU/VirtualBox and installs to disk (whole-disk or alongside
Windows). Real-hardware support is not yet proven.

**What is the login?**
The live image uses `analyst` / `secure` — a published default,
change it if the image leaves your machine. An *installed* system
has only the account you created during install; the default
account is removed and root is locked (use sudo). The lab user
`labuser` / `lab123` exists only inside the deliberately
vulnerable lab, when you enable it.

**Is the lab on by default?**
No. The Red vs Blue lab is off at every boot until you run
`aegis-lab --enable`. It binds only to a private LAN address you
choose, never 0.0.0.0, and refuses public IPs. Only enable it on
a network you control.

**Can I dual-boot with Windows?**
Yes — [dual-boot.md](dual-boot.md). Requirements: UEFI/GPT
Windows, Fast Startup off, BitLocker off, and a backup first.
Secure Boot may stay on (signed shim, Phase 0A) but is unproven on
real hardware. Proven against a fake-Windows fixture in QEMU; a
real Windows install is your test to run in a VM first.

**Does it work with Secure Boot?**
The signed shim chain ships since Phase 0A (installer puts shim +
MokManager + Debian-signed GRUB on the ESP), so Secure Boot may stay
on for the stock signed kernel. It is unproven on real hardware and
VirtualBox; if firmware blocks the boot, turn Secure Boot off and
report it. MOK enrollment for your own signed code:
`sudo aegis-mok-enroll` (see [phase0a.md](phase0a.md)).

**How do updates work?**
`sudo aegis-update apply` — Debian security updates plus signed
AegisOS patch bundles in place, with rollback. Major jumps use a
streamed full image that you flash deliberately. See
[updating.md](updating.md).

**How do I install security tools?**
Common ones are pre-installed (nmap, sqlmap, nikto, hydra, john,
aircrack-ng, tshark). `aegis-tools list` shows more;
`aegis-tools install burpsuite` / `zaproxy` fetch the vendors'
official installers. Anything in Debian's repos works with
`sudo apt install`.

**What is Saral?**
A small scripting language built into AegisOS (`saral version`),
designed for short automation scripts in plain words. It has no
login-automation or CAPTCHA-bypass features, by design.

**Where is the logo?**
The maintainer is designing it himself. Until then the OS shows
the text "AegisOS"; dropping a PNG at `/usr/share/aegis/logo.png`
lights it up on the boot splash, lock screen, bar, and launcher.

**Why does the GUI not start from SSH / serial console / WSL?**
Hyprland needs the machine's own display (a real VT/seat). It can
never start from a serial console or SSH session — `aegis-gui`
says so plainly and names the working paths (the VM's own
display, or QEMU `-vnc :1` + a VNC viewer). See
[troubleshooting.md](troubleshooting.md).

**Is my data safe during install/update?**
The installer refuses the boot disk, mounted disks, BitLocker and
hibernated Windows volumes, and requires a typed confirmation
before wiping or shrinking anything. Updates verify signatures
and hashes, back up before applying, and roll back on failure.
None of that replaces your own backups — especially before
shrinking a Windows partition.
