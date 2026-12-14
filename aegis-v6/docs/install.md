# Installing AegisOS

AegisOS is a real bootable Debian 13 system with a Hyprland desktop
and a Red vs Blue security lab (off by default). There are two ways
to run it:

1. **Boot the released image** in a VM (VirtualBox/QEMU) or write it
   to a disk/USB. Good for trying it out.
2. **Install it** onto a disk with `aegis-install` — whole-disk, or
   alongside Windows (see [dual-boot.md](dual-boot.md)). This is the
   proper installation: your own account, optional disk encryption,
   in-place updates.

## Requirements

- x86-64 machine or VM, 2 GiB RAM minimum (4 GiB recommended),
  a target disk of at least 16 GiB for installation.
- UEFI or BIOS firmware. Secure Boot: the **installed** system gets
  Debian's signed shim chain on its ESP (Phase 0A), so Secure Boot
  may stay on there — unproven on real hardware/VirtualBox, turn it
  off if firmware blocks the boot. The **live image** itself boots
  via BIOS GRUB, so Secure Boot does not apply to it (see
  [phase0a.md](phase0a.md)).
- Internet during installation is recommended: the shipped v6.0.0
  image predates the installer, and the installer downloads its
  tools (rsync, GRUB, cryptsetup, …) before touching anything. If
  it cannot, it aborts cleanly with nothing modified.

Honest status: AegisOS is proven in QEMU and VirtualBox. Real
hardware (Wi-Fi, GPU, suspend, battery) is not yet proven — treat a
real-hardware install as experimental and keep backups.

## Step 1: Get a running AegisOS session

Download the release image parts, verify them against
`SHA256SUMS.txt`, join and decompress them in a clean folder (a
leftover part file from an older release will corrupt the join):

```bash
sha256sum -c SHA256SUMS.txt
cat aegis-v6.img.xz.part-* > aegis-v6.img.xz
xz -d aegis-v6.img.xz
```

Boot `aegis-v6.img` in VirtualBox (EFI on, Secure Boot off) or QEMU
(`-vga virtio` for the GUI). The live image logs in as
`analyst` / `secure` — that is a published default for the live
image only; **change it if the image leaves your machine**, and
note the installed system does not have this account at all.

## Step 2: Update the live session (gets the installer)

The v6.0.0 image predates `aegis-install`. The bootstrap installs
the current scripts — installer and in-place updater included —
hash-verified from GitHub main:

```bash
curl -fsSL https://raw.githubusercontent.com/Die-Another-Day/AegisOS/main/aegis-v6/bootstrap-update.sh -o /tmp/bootstrap-update.sh
sudo bash /tmp/bootstrap-update.sh
```

## Step 3: Install

Attach the target disk (a new virtual disk in your VM, or a real
disk you are willing to erase), then:

```bash
sudo aegis-install
```

The guided installer asks for:

- target disk (the disk you booted from, mounted disks, and
  too-small disks are refused),
- username and password for your account (sudo enabled),
- hostname and timezone,
- whether to LUKS2-encrypt the root filesystem (passphrase asked
  at every boot; there is no recovery if you forget it),
- a final summary, then you must type `ERASE /dev/<disk>` exactly
  before anything is wiped.

If the target disk contains Windows, you are offered
[dual-boot alongside Windows](dual-boot.md) instead.

Layout created: GPT, 1 MiB BIOS boot partition, 512 MiB EFI System
Partition, 1 GiB unencrypted `/boot` when encryption is on, ext4
root (inside LUKS2 when encrypted). GRUB is installed for both
UEFI (removable fallback + NVRAM entry when firmware allows) and
BIOS.

## Step 4: First boot

Shut down, make the installed disk the boot disk, and boot it. Log
in with the account you created. The default `analyst` account is
removed during install, root is locked (use sudo), machine-id and
SSH host keys are freshly generated, and the Red vs Blue lab is
still **off** — enable it deliberately with `aegis-lab --enable`
only on a network you control.

Then update in place:

```bash
aegis-update check
sudo aegis-update apply
```

See [updating.md](updating.md). Problems? See
[troubleshooting.md](troubleshooting.md) and [faq.md](faq.md).
