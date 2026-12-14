# AegisOS v6.0.0

A full rebase: **Debian 13 trixie + real Hyprland + Quickshell**, replacing the Debian 12 / Sway desktop of v5. The Nebula-style lock screen, Red vs Blue lab, Saral 0.3.0 and `aegis-update` all carry over.

## What's new in v6.0.0

- **Debian 13 trixie** — kernel 6.12 LTS, Qt 6.8.2
- **Real Hyprland 0.55.2 + Quickshell 0.3.0** (from trixie-backports) — a real Wayland desktop shell, not a GTK layer on Sway
- **Animated wallpaper** — swww (built from source) drives a moving nebula wallpaper; static wallpaper fallback included
- **Real taskbar / status bar** — workspaces, clock, network, CPU/memory, battery, system tray
- **Right-click desktop menu** and **app launcher** (Super key)
- **Google Chrome** as the default browser (Wayland)
- **`aegis-tools install <name>`** — install security tools by command: nmap, sqlmap, nikto, hydra and other Debian-packaged tools pre-installed; Burp Suite and OWASP ZAP on demand via their official installers
- **Plymouth boot splash** — AegisOS text fading over twinkling stars
- **Logo placeholder slot** — `/usr/share/aegis/logo.png`; the real logo lands here later (boot splash, lock screen, bar, launcher all read it)
- **Bar fix (v6.0.0 final)** — the desktop shell now renders from startup; the lock screen unlocks to a live bar immediately

## Download

Download **all** the files below (the `.xz` parts + `SHA256SUMS.txt`), then:

```bash
sha256sum -c SHA256SUMS.txt
cat aegis-v6.img.xz.part-* > aegis-v6.img.xz
xz -d aegis-v6.img.xz
```

## Checksums

- Raw image `aegis-v6.img` (7,516,192,768 bytes / 7168 MiB):
  `3bd99819187d6a3693a2cda7c7cd8de902cd845504e8b7c4d4a386e254f0c4d0`
- Compressed `aegis-v6.img.xz` (39 parts):
  `06158d28606e670591ace1c6dfe3c11e588eada8b14dfbbfb857fcec9042c045`

Verify the joined `.xz` hash matches before decompressing.

## Boot

- **BIOS only** (no UEFI) — use Legacy/CSM on real hardware, or `qemu-system-x86_64 -m 2048 -hda aegis-v6.img` (add `-vga virtio` for the GUI).
- Write with `dd`, Rufus, or balenaEtcher to USB. The image is a whole disk (MBR + GRUB + ext4), **not** an `.iso`.
- Login: `analyst` / `secure` (change `secure` on first login if the image leaves your machine; `sudo` password is also `secure`).
- GUI: run `aegis-gui` **from the VM's own display** (tty1). It cannot start from a serial console / SSH / WSL terminal — `aegis-gui` fails fast with instructions there.
- The Red vs Blue lab is **OFF by default**. Enable it only on a private LAN with `aegis-lab --enable`.
- Updating: `aegis-update check` / `aegis-update apply` (patch-based when a patch bundle exists, otherwise full-image fallback).

## Honest caveats

- On **1-vCPU software rendering** (QEMU without GPU): the bar clock/values lag a few minutes behind real time and the unlock-to-desktop transition is slow (10–30 s). With 4 CPUs everything is current; on real hardware this is sub-second.
- **Chrome's first window takes ~150 s** under llvmpipe software rendering; it does render.
- **Launcher tiles show magenta/black checkerboard placeholder icons** (missing icon glyphs) — cosmetic; labels and search work.
- **VirtualBox run unproven** from the build machine; the Hyprland-native `cursor:no_hardware_cursors = true` fallback is in the config.
- **Plymouth splash unproven on real hardware** (verified only inside initramfs by the build gate).
- **Logo slot is a placeholder** — no logo image is baked in; the user designs the logo later.
- **Burp Suite / OWASP ZAP download through `aegis-tools` is unverified end-to-end** (Burp publishes no checksum; ZAP's release carries no `.sha256` asset).
- The console API still reports `"version": "5.0"`; the version file (`/etc/aegis-version`) correctly reads `6.0.0`.
