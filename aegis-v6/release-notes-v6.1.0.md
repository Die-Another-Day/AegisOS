# AegisOS v6.1.0 — Phase 0A: real-hardware readiness, new logo, customise

AegisOS is a real bootable Debian 13 cybersecurity OS: Hyprland + Quickshell
desktop, Red vs Blue lab (off by default), Saral scripting, signed in-place
updates with rollback. v6.1.0 is the Phase 0A upgrade — the daily-driver
basics that were missing, a proper identity, and downloads in every format.

## What's new

- **Secure Boot (signed shim):** installed systems now boot through the
  Microsoft-signed shim + Debian-signed GRUB, with `aegis-mok-enroll` for
  MOK enrollment. (Real-hardware enrollment still to be proven — see caveats.)
- **Daily-driver basics:** PipeWire + WirePlumber audio, BlueZ Bluetooth
  (Blueman GUI), power-profiles-daemon + lid/suspend config, extra
  Wi-Fi/GPU firmware (Realtek, Intel, AMD), Flatpak, AppArmor, network
  applet, package manifest in every build.
- **Login:** greetd + tuigreet installed and configured, opt-in via
  `aegis-greeter enable` (off by default; tty1 flow unchanged).
- **New logo everywhere:** gold shield + nebula star + orbit ring — boot
  splash, lock screen, top bar, app launcher, Customise panel, and a new
  Nebula logo wallpaper.
- **Boot animation:** Plymouth splash with logo fade-in, twinkling stars
  and a real progress bar.
- **Essential apps:** text editor, image viewer, mpv media player, archive
  manager, calculator, network/bluetooth tools, zip/7zip, git — all in the
  launcher with real icons (the old magenta missing-icon bug is fixed).
- **Cursor:** breeze cursor theme, customisable size; hardware cursors on
  real GPUs, software cursor only in VMs (auto-detected).
- **Customise panel:** wallpaper picker, accent colour, animations on/off
  + speed (0.5–2x), cursor theme/size, bar style/position — applied live,
  saved to `~/.config/aegis/customise.conf`.
- **Animations:** faster, smoother Hyprland window/workspace motion,
  launcher/menu fade+scale, lock-screen entrance and wrong-password shake,
  bar hover/press micro-interactions.

## Downloads — pick your format

Every asset is one single file (no split parts):

| File | For |
|---|---|
| `aegis-v6-phase0a.iso` | **Live ISO (1.4 GB)** — CD/DVD, VM CD drive, or hybrid USB; try without installing, no persistence |
| `aegis-v6-phase0a.img.zip` | General download → unzip → write `.img` to USB |
| `aegis-v6-phase0a.img.xz` | Smaller download → decompress → write `.img` to USB |
| `aegis-v6-phase0a.qcow2` | QEMU / KVM |
| `aegis-v6-phase0a.vdi.zip` | VirtualBox (unzip first) |
| `aegis-v6-phase0a.vmdk` | VMware |
| `SHA256SUMS.txt` | Verify your download: `sha256sum -c SHA256SUMS.txt` |

The `.img` inside zip/xz is the real bootable raw disk image
(dd / Rufus / balenaEtcher to USB, changes persist).

Live login: `analyst` / `secure` (change it). Updates: one command,
`sudo aegis-update apply` — no reinstall for new versions.

## Honest caveats

- **Real-hardware boot is not yet proven** (Wi-Fi/GPU/suspend/audio) —
  verified in QEMU so far. Your first boot on metal is the real test;
  please report what breaks.
- **Secure Boot MOK enrollment** on real hardware is unproven. The live
  ISO boots BIOS + UEFI (QEMU-proven) but its shim Secure Boot path is
  unproven, and the live USB image boots via BIOS GRUB — keep Secure
  Boot off for live boot until tested on real hardware.
- **VirtualBox** boot is unproven; the `.vdi` is provided for testing.
- Animation smoothness on real hardware is TBD — QEMU software rendering
  cannot judge it.
