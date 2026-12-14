# AegisOS v6

Real bootable Debian 13 "trixie" OS — Nebula-style Hyprland desktop,
Red vs Blue lab (off by default), Saral 0.3.0 built in.

**Docs:** [install](docs/install.md) · [dual-boot](docs/dual-boot.md)
· [updating](docs/updating.md) · [FAQ](docs/faq.md) ·
[troubleshooting](docs/troubleshooting.md) · [Phase 0A](docs/phase0a.md)

## What's new in v6 (vs v5.0.3)

- **Debian 13 trixie** (kernel 6.12 LTS) instead of Debian 12 bookworm.
- **Real Hyprland 0.55.2 + Quickshell 0.3.0** (trixie-backports) replace
  sway + the GTK layer-shell shell. Animations, rounded corners, blur,
  a Quickshell top bar, app launcher, right-click desktop menu, and a
  Nebula-style Quickshell lock screen (PAM unlock).
- **Plymouth boot splash** — text-only "AegisOS" fade-in theme.
- **Google Chrome** is the default browser (Firefox-ESR stays as fallback).
- **Animated wallpaper** via swww (built from source) with the new
  `aegis-v6` wallpaper; hyprpaper is the static fallback.
- **`aegis-tools`** — install security tools by command: Debian-packaged
  tools (nmap, sqlmap, nikto, hydra, john, aircrack-ng, tshark) are
  pre-installed; Burp Suite Community and OWASP ZAP install on demand
  from the vendors' official installers.
- **Logo slot** — the user designs the logo himself later (see below).
  No logo image is baked into v6.0.0.
- **Phase 0A (2026-12-13, see [docs/phase0a.md](docs/phase0a.md))** —
  signed shim/Secure Boot chain in the installer, PipeWire audio,
  BlueZ + blueman, power-profiles-daemon + lid/suspend config, extra
  Wi-Fi/GPU firmware, Flatpak, AppArmor, greetd+tuigreet installed
  but **disabled by default** (`sudo aegis-greeter enable` to opt in;
  tty1/serial flow unchanged), breeze cursor theme with
  VM-vs-bare-metal cursor detection, essential apps (mousepad,
  ristretto, mpv, xarchiver, qalculate-gtk, nm-applet, git, nano,
  vim-tiny, zip/unzip/7zip), and a build-time package manifest.
  Real-hardware / Secure Boot / VirtualBox behaviour of these is
  unproven until tested there.

## What carries over unchanged from v5

- Red vs Blue lab: labapp, SSH lab, IR (`aegis-ir`), FIM, flags,
  nftables containment. Lab is **OFF by default**; enable with
  `aegis-lab --enable`. Never binds 0.0.0.0; refuses public IPs.
- Console server on http://127.0.0.1:8000 (`/api/health` reports the
  installed version from /etc/aegis-version).
- Saral 0.3.0 (`saral version`).
- `aegis-update` + `bootstrap-update.sh` (in-place updates: apt + signed patches, full image as fallback).
- BIOS GRUB, hostname `aegis`, login `analyst` / `secure` (change it),
  lab user `labuser` / `lab123` (lab only).
- The v5.0.3 cursor lesson, now VM-scoped (Phase 0A): software
  cursors in VMs (the DRM hardware-cursor plane failed on QEMU
  virtio-vga and VirtualBox VMSVGA), hardware cursors on bare metal,
  via `aegis-customise-apply` + `~/.config/aegis/customise.conf`.

## Logo slot (logo skipped in v6.0.0 — supplied later by the user)

Place the finished logo file at:

  /usr/share/aegis/logo.png   (512x512 PNG, transparent background preferred)

It is then picked up automatically by:
  * Boot splash — the Plymouth theme reads /usr/share/aegis/logo.png if present.
  * Lock screen — Quickshell shows it above the clock disc if present.
  * Desktop bar — the launcher button shows it (text "AegisOS" until then).
  * App launcher — the launcher header shows it if present.
Until the file exists, the OS uses the text "AegisOS" everywhere.
See also /usr/share/aegis/LOGO-SLOT-README.md inside the image.

## Updating (in-place since 2026-12-12)

One command updates everything, in place, like Windows Update:

  sudo aegis-update apply

- `aegis-update check` — Debian updates available (security counted
  separately) plus installed version (from /etc/aegis-version) vs the
  latest GitHub release. Works as any user (as root it refreshes apt
  lists first); fails gracefully offline.
- `aegis-update apply` (root) does two steps:
  1. **Debian packages** — `apt-get update`, then a non-interactive
     `apt-get upgrade` (existing conffiles kept; reboot-needed is
     reported). If apt fails (mirror unreachable), apply warns loudly
     and continues with the AegisOS step rather than blocking it.
  2. **AegisOS patch bundle** — when the release carries
     `<tag>-patch.tar.gz` for the installed version, it is applied in
     place: the Ed25519 signature over the manifest is verified
     against the public key baked into `aegis-update`, every file
     hash is verified, only allowlisted paths may be touched,
     replaced/deleted files are backed up to
     `/var/lib/aegis/backup/<old-version>/`, allowlisted services are
     restarted, and the version file is written last. Any failure
     rolls back automatically. A bad signature/hash rejects the
     bundle whole — nothing is applied.
- `aegis-update rollback` (root) — restore the most recent patch
  backup (files + version). Debian apt updates are not rolled back.
- **Full-image fallback** — major jumps (or a bundle that does not
  apply to the installed version) still use the streamed full image:
  parts are downloaded, verified, appended and deleted one at a
  time, staged under `/var/lib/aegis/update/<tag>/`, and STOP is
  printed with flashing instructions. It never touches the booted
  disk; an already-staged verified image is resumed, not
  re-downloaded.
- `bootstrap-update.sh` — escape hatch for script-only fixes on main
  between releases: fetches changed files from GitHub main with
  SHA256 verification (installs are verified afterwards too). This
  is also how the in-place updater itself reaches a v6.0.0 system,
  whose shipped updater predates patch bundles.

Patch releases are cut with `tools/make-patch.py` (diffs two
`aegis-v6/src` trees, signs the manifest, emits
`<tag>-patch.tar.gz`); attach the bundle to the GitHub release and
users' `apply` picks it up. The signing private key lives outside
the repo with the maintainer and is never committed — losing it
means no signed patches until the key is rotated (new public key
baked into `aegis-update`, delivered via bootstrap/full image), and
leaking it would let anyone sign malicious patches, so it is backed
up offline.

## Installing AegisOS (`aegis-install`)

AegisOS no longer has to be dd'ed by hand. From a booted AegisOS
session, attach a separate target disk (a new virtual disk in
VirtualBox/QEMU, or a real disk you are willing to erase) and run:

  sudo aegis-install

The guided terminal installer asks for the target disk, username,
password, hostname, timezone, and whether to LUKS2-encrypt the root
filesystem, then requires typing `ERASE /dev/<disk>` before anything
is wiped. It refuses the disk the running system booted from, any
disk with mounted partitions or active swap, and disks too small
for the rootfs.

### Dual-boot: install alongside Windows

If the chosen target disk already contains Windows (UEFI/GPT disk
with Microsoft boot files on the EFI System Partition), the
installer offers **Install alongside Windows**, Ubuntu-style: you
choose how much space to give AegisOS, the Windows NTFS partition
is shrunk with `ntfsresize` (test run first), AegisOS installs
into the freed space, the existing ESP is reused — never formatted,
Microsoft files untouched — and the GRUB menu gets both AegisOS
and Windows Boot Manager entries. If enough unallocated space
already exists, it installs there without shrinking. Recovery,
MSR, and other Windows partitions are not touched. Confirmation
requires typing `SHRINK /dev/<disk>` (or
`INSTALL ALONGSIDE /dev/<disk>` when no shrink is needed).

Before you start — all of these are hard requirements, checked
before anything is modified:

- **Back up your Windows files first.** Shrinking a partition is
  normally safe, but a power cut mid-shrink can destroy data. The
  installer shows this warning in its summary too.
- **Disable Fast Startup in Windows** (Control Panel > Power
  Options > Choose what the power buttons do > uncheck "Turn on
  fast startup"), then shut down fully. A hibernated or dirty NTFS
  volume is refused, with these instructions, and nothing is
  modified.
- **BitLocker must be off** (decrypted). A BitLocker-encrypted
  Windows partition is refused; decrypt it in Windows first.
- **Secure Boot may stay on** (Phase 0A: the installer lays
  Debian's signed shim chain on the ESP), but that chain is unproven
  on real hardware/VirtualBox — if it blocks the boot, turn Secure
  Boot off in firmware and report it. See docs/phase0a.md.
- Boot the AegisOS installer session itself via **UEFI** so the
  AegisOS NVRAM boot entry can be created. MBR/BIOS-only Windows
  disks are not supported for alongside mode (whole-disk install
  still works there).
- On first Windows boot after a shrink, Windows may run a disk
  check (chkdsk) and reboot once — that is expected; let it
  finish.

Non-interactive alongside form: `aegis-install --disk /dev/sdb
--alongside --aegis-size-gb 30 --user <name> --hostname <host>
--timezone Asia/Kolkata --no-encrypt --yes` with
`AEGIS_INSTALL_PASSWORD` set. The requested size must cover the
rootfs (plus 1 GiB `/boot` when `--encrypt` is used), and the
Windows partition must keep at least its `ntfsresize` minimum
plus a 2 GiB safety margin; requests outside that are refused
before modification.

Layout: GPT with a 1 MiB BIOS boot partition, a 512 MiB EFI System
Partition, a 1 GiB unencrypted `/boot` when encryption is on, and
the rest as ext4 root (inside LUKS2 when encrypted; the passphrase
is asked at every boot). GRUB is installed for both UEFI (removable
fallback `EFI/BOOT/BOOTX64.EFI`, plus an NVRAM entry when the
firmware allows) and BIOS. The installed system has your own sudo
account, fresh machine-id and SSH host keys, the lab still OFF by
default, root locked, and the default `analyst` account removed —
`analyst`/`secure` does not work after install. Secure Boot: shim +
MokManager + signed GRUB are installed on the ESP (Phase 0A;
unproven on real hardware — see docs/phase0a.md).

Non-interactive form (passwords via environment or file, never
argv): `aegis-install --disk /dev/sdb --user <name> --hostname
<host> --timezone Asia/Kolkata --no-encrypt --yes` with
`AEGIS_INSTALL_PASSWORD` set (plus `AEGIS_INSTALL_LUKS_PASSPHRASE`
and `--encrypt` for an encrypted install).

Note: the shipped v6.0.0 image predates `aegis-install`, but running
the bootstrap (see "Updating" above) installs it — hash-verified,
alongside the updater — onto an existing v6.0.0 system. The shipped
image also lacks the installer's tools (rsync, GRUB, cryptsetup,
...). The installer apt-installs missing tools before wiping
anything and aborts cleanly if it cannot (e.g. no network); future
image builds bake both the installer and the tools in.

## GUI — where it can and cannot start (v6)

Hyprland needs the VM's own display (a real VT/seat). It can NEVER
start from a serial console, SSH session, or a WSL terminal window —
`aegis-gui` fails fast there with a clear message naming the working
paths (QEMU `-vnc :1` + VNC viewer, or VirtualBox's own display).
Run `aegis-gui` on tty1. QEMU needs a DRM-capable virtual GPU:
`qemu-system-x86_64 -m 2048 -hda aegis-v6.img -vga virtio -vnc :1`,
VNC to localhost:5901. Always shut down cleanly (`sudo poweroff`) —
a hard power-off can corrupt the ext4 filesystem ("Structure needs
cleaning"), which no updater can fix.

## Tools

- `aegis-tools list` — installed + on-demand tools.
- `aegis-tools install burpsuite` / `aegis-tools install zaproxy` —
  official vendor installers, checksum-verified where published.
- Plain `sudo apt install <anything>` works for everything in Debian's
  repos (the VM needs internet — VirtualBox NAT or QEMU user networking).

## Rename map (SecureOS → AegisOS)

Old name `secureos` must not appear anywhere in shipped files, except
the two environment variables kept deliberately unchanged (4 places must
agree): `SECUREOS_BIND_IP` and `SECUREOS_ALLOW_PUBLIC`. The build fails
(``rename gate``) on any other occurrence. Historical docs
(`audit-v4.md`, `research-hyprland.md`) are exempt.

## Building (from source)

  bash build-image.sh [output-dir]     # needs passwordless sudo (root debootstrap)
  # Produces aegis-v6.img (raw, MBR + GRUB BIOS) + aegis-v6.img.sha256

## Honest caveats

- Console API reports the installed version from /etc/aegis-version
  (6.0.1+; the shipped 6.0.0 image hardcoded 6.0).
- Chrome launch is tested in QEMU; a live page load needs real internet
  (proven on the user's machine, not in the build sandbox).
- Burp Suite / ZAP installers are third-party downloads; the install
  itself is tested where the sandbox allows it, and labelled otherwise.
- Plymouth splash rendering in a VM is attempted in QEMU and labelled
  if the VM path cannot show it.
- VirtualBox cursor + lock-screen unlock are re-verified on the user's
  machine; QEMU is the proof available from the build machine.
- Dual-boot alongside mode is proven in QEMU against a fake-Windows
  fixture disk (NTFS shrink, files intact, both GRUB entries, UEFI
  boot). That is not proof against a real Windows installation:
  real Windows boot after shrink, real BitLocker/Fast Startup
  states, real hardware, and Secure Boot remain unproven. Back up
  before shrinking a real Windows partition.
- Phase 0A additions (shim/Secure Boot, greetd login, PipeWire,
  Bluetooth, suspend, Flatpak, hardware cursors on bare metal) are
  build-verified only; real-hardware and VirtualBox behaviour is
  unproven. See docs/phase0a.md for the per-item caveats.
