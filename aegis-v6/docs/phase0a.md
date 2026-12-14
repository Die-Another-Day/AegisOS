# Phase 0A — build, Secure Boot shim, login, audio/Bluetooth/power

Phase 0A (2026-12-13) closes the "missing basics" gaps from the
unbiased audit. Everything below is in the build; items marked
**unproven** have not yet run on real hardware, in VirtualBox, or
under Secure Boot firmware — QEMU is the only proof available from
the build machine, and even that proof comes from the coordinator's
boot test, not from this change alone.

## What was added (all names verified in Debian trixie)

Verified 2026-12-13 against the trixie `Packages` indices
(main/contrib/non-free/non-free-firmware). Installed sizes are from
those indices; dependencies add more.

| Area | Packages | Notes |
|---|---|---|
| Secure Boot | `shim-signed` 1.0 MB, `grub-efi-amd64-signed` 9.5 MB, `mokutil` 0.1 MB | Microsoft-signed shim + Debian-signed GRUB |
| Audio | `pipewire`, `wireplumber`, `pipewire-pulse`, `libspa-0.2-bluetooth` (~2.5 MB), `pavucontrol` 1.2 MB, `alsa-utils` 2.7 MB | PipeWire user services enabled globally (socket-activated) |
| Bluetooth | `bluez` 4.8 MB, `blueman` 4.2 MB | `bluetuith` does **not** exist in trixie — dropped |
| Power | `power-profiles-daemon` 0.2 MB | + logind lid/suspend config (below) |
| Firmware | `firmware-realtek` 19 MB, `firmware-iwlwifi` 114 MB, `firmware-amd-graphics` 92 MB | amd-graphics already shipped via `firmware-linux`; iwlwifi is large but most Intel laptops have no Wi-Fi without it. `firmware-nvidia-gsp` (61 MB) deliberately not added |
| Apps platform | `flatpak` 8.4 MB, `xdg-desktop-portal-gtk` 0.7 MB | Flathub remote file baked in if fetchable at build time; no apps pre-installed |
| MAC | `apparmor` 3.1 MB, `apparmor-profiles` 0.4 MB | service enabled; `apparmor=1 security=apparmor` on the kernel line |
| Login | `greetd` 1.3 MB, `tuigreet` 4.2 MB | installed + configured, **disabled by default** (below) |
| Cursor | `breeze-cursor-theme` 30 MB | `bibata-cursor-theme` is 178 MB installed — rejected as too heavy |
| Essential apps | `mousepad` 1.9 MB, `ristretto` 1.2 MB, `mpv`, `xarchiver` 1.7 MB, `qalculate-gtk` 7.5 MB, `network-manager-gnome`, `zip`, `unzip`, `7zip`, `git` 49 MB, `nano`, `vim-tiny` | lightest verified pick in each slot (geany/eog/file-roller/gnome-calculator/vim are heavier; `p7zip-full` is a transitional shell over `7zip`) |

`network-manager` and `firmware-linux` were already in the build and
were not duplicated. A full package manifest is generated at build
time: `package-manifest.txt` next to the image and
`/usr/share/aegis/package-manifest.txt` inside it.

## Secure Boot (signed shim) — state and caveats

`aegis-install` now lays the Debian chain on the ESP after
`grub-install`:

- `EFI/AegisOS/shimx64.efi` (Microsoft-signed shim) →
  `EFI/AegisOS/grubx64.efi` (Debian-signed GRUB) → Debian-signed
  kernel. `mmx64.efi` (MokManager) sits beside them.
- Whole-disk installs also get the removable fallback
  `EFI/BOOT/BOOTX64.EFI` = shim (+ `grubx64.efi`/`mmx64.efi` beside
  it). Alongside-Windows installs never touch `EFI/BOOT`.
- When the installer session booted via UEFI, an NVRAM entry
  "AegisOS (Secure Boot)" pointing at the shim is created.
- If the shim files are missing (old image, no network for the
  tool-install step), the installer warns and continues unsigned —
  Secure Boot must then stay off, exactly as before.

**Unproven:** Secure Boot boot on real hardware, in VirtualBox, and
with Windows dual-boot. QEMU/OVMF with enrolled Microsoft keys is a
useful smoke test but is not the same as a vendor firmware: real
machines vary in db/dbx contents, shim policy, and MokManager
behaviour. If Secure Boot blocks the boot, turn it off in firmware —
nothing else about the install changes.

MOK: the stock system needs no MOK. `sudo aegis-mok-enroll status`
shows Secure Boot state; `sudo aegis-mok-enroll import cert.der`
queues enrollment of **your** public certificate (generate the key
pair offline, keep the private key offline — the helper refuses
private-key-looking files and never generates keys on the device;
the AegisOS update-signing key likewise lives offline with the
maintainer). Enrollment completes only at the blue MokManager screen
on the next reboot (Enroll MOK → Continue → Yes → one-time password).
That screen is firmware UI and cannot be automated.

## Login: greetd + tuigreet (opt-in, gated)

greetd/tuigreet are configured (`/etc/greetd/config.toml`: VT1,
tuigreet → `aegis-gui`) but the service is **disabled** and the
default target stays `multi-user.target`. Default boot is unchanged:
getty login on tty1, serial console on ttyS0, GUI only via
`aegis-gui` — so the QEMU serial test flow and `analyst`/`secure`
console login cannot be broken by the greeter.

- `sudo aegis-greeter enable` — graphical login on VT1 next boot
  (enables greetd, sets `graphical.target`).
- `sudo aegis-greeter disable` — back to tty1 getty + multi-user.
- `aegis-greeter status`.
- Fallback if the greeter misbehaves: Ctrl+Alt+F2 text login (tty2+
  getty untouched), serial console untouched, then disable.

**Unproven:** greetd/tuigreet boot on real hardware and in
VirtualBox; the double-auth feel (tuigreet login, then the shell's
lock screen) is a known wart to revisit.

## Audio, Bluetooth, power, AppArmor

- PipeWire/WirePlumber/Pulse-compat enabled as **user** services
  globally (`systemctl --global enable pipewire.socket
  pipewire-pulse.socket wireplumber.service`); `pavucontrol` is the
  GUI mixer, `wpctl`/`pactl` the CLI. Bluetooth audio via
  `libspa-0.2-bluetooth`. **Unproven** on real hardware/VirtualBox
  audio devices.
- `bluetooth.service` enabled; `blueman` GUI + `bluetoothctl` CLI.
  Pairing on real hardware is **unproven**.
- `power-profiles-daemon` enabled (`powerprofilesctl` CLI). logind
  drop-in `/etc/systemd/logind.conf.d/10-aegis.conf`: lid close
  suspends (docked = ignore), power key = poweroff, idle action left
  to hypridle's lock. Suspend/resume on real laptops is **unproven**
  (firmware/driver dependent; VMs don't prove it).
- AppArmor service enabled with stock + extra profiles. No custom
  AegisOS profiles yet; check with `sudo aa-status`.

## Cursor: VM-vs-real detection + customise.conf

Software cursors are no longer forced. `aegis-customise-apply` reads
`~/.config/aegis/customise.conf`, detects virtualisation with
`systemd-detect-virt`, and generates `~/.config/hypr/cursor.conf`
(sourced by `hyprland.conf`); `aegis-gui` re-runs it before every
Hyprland start and evals its `--print-env` output
(`WLR_NO_HARDWARE_CURSORS` only in VMs / when forced off).

`~/.config/aegis/customise.conf` format — `key=value`, one per line,
`#` comments, unknown keys ignored (the desktop UI may add its own
keys to the same file):

```
cursor_theme=breeze_cursors
cursor_size=24
hardware_cursors=auto
```

- `cursor_theme`: Xcursor theme name (directory in `/usr/share/icons`;
  falls back to `Adwaita` if missing).
- `cursor_size`: integer 16–64.
- `hardware_cursors`: `auto` (software in VMs — the QEMU
  virtio-vga / VirtualBox VMSVGA hardware-cursor plane failed there —
  hardware on bare metal), `on`, or `off`.

`aegis-customise-apply --show` prints the effective settings. Inside
a running session it also applies live via `hyprctl setcursor`.
**Unproven:** hardware-cursor plane on real GPUs, and VirtualBox
cursor behaviour after this change (auto still picks software there,
as before).

## Flatpak

`flatpak` + GTK portal installed. The Flathub remote file is fetched
verbatim at build time into `/etc/flatpak/remotes.d/` when the build
machine is online (its embedded GPG key is never typed by hand); if
that fetch failed, add it once online:

```
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

No Flatpak apps are pre-installed. First `flatpak install` is
**unproven** until run on a live system with network.
