# Dual-boot: AegisOS alongside Windows

`aegis-install` can install AegisOS alongside an existing Windows
installation, Ubuntu-style: you choose how much space to give
AegisOS, the Windows NTFS partition is shrunk, AegisOS installs
into the freed space, and the GRUB boot menu offers both systems.
The existing EFI System Partition is reused — never formatted,
Microsoft's boot files untouched — and Windows recovery/MSR
partitions are not touched. If enough unallocated space already
exists, it installs there without shrinking anything.

> **Honest status:** this is proven in QEMU against a fake-Windows
> fixture disk (NTFS shrink, files hash-intact, both GRUB entries,
> UEFI boot). That is not proof against a real Windows
> installation. Try it in a VirtualBox Windows VM first, and back
> up before shrinking a real Windows partition.

## Before you start — hard requirements

All of these are checked before anything is modified; the
installer refuses with instructions if one is not met:

1. **Back up your Windows files.** Shrinking is normally safe, but
   a power cut mid-shrink can destroy data.
2. **Disable Fast Startup in Windows** (Control Panel → Power
   Options → Choose what the power buttons do → uncheck "Turn on
   fast startup"), then shut down fully. A hibernated or dirty
   NTFS volume is refused.
3. **BitLocker must be off** (fully decrypted). A BitLocker
   partition is refused; decrypt it in Windows first.
4. **Secure Boot may stay on** — the installer puts Debian's signed
   shim chain on the ESP (Phase 0A). Unproven on real hardware and
   VirtualBox: if firmware blocks the AegisOS boot, turn Secure Boot
   off and report it (see [phase0a.md](phase0a.md)).
5. **UEFI/GPT Windows only.** MBR/BIOS-only Windows disks are not
   supported for alongside mode (whole-disk install still works).
   Boot the AegisOS installer session via UEFI so the boot entry
   can be created.

## Steps

1. Boot AegisOS (live image) with the Windows disk attached. In
   VirtualBox: Windows VM with EFI enabled + Secure Boot off,
   AegisOS disk attached as a second disk, boot AegisOS via UEFI.
2. Run the bootstrap to get the current installer (see
   [install.md](install.md) step 2).
3. Run the installer and choose the Windows disk:

   ```bash
   sudo aegis-install
   ```

4. Choose **Install alongside Windows**, pick the AegisOS size,
   username/password/hostname/timezone, encryption on or off.
   The size must cover the AegisOS rootfs (plus 1 GiB `/boot` if
   encrypted), and Windows must keep at least its minimum size
   plus a 2 GiB safety margin — requests outside that are refused
   before anything changes.
5. Read the summary (it repeats the backup warning) and type the
   exact confirmation: `SHRINK /dev/<disk>`, or
   `INSTALL ALONGSIDE /dev/<disk>` when no shrink is needed.
6. Reboot. GRUB should offer **AegisOS** and **Windows Boot
   Manager**.

Non-interactive form:

```bash
AEGIS_INSTALL_PASSWORD='…' sudo -E aegis-install --disk /dev/sdb \
  --alongside --aegis-size-gb 30 --user <name> --hostname <host> \
  --timezone Asia/Kolkata --no-encrypt --yes
```

(Passwords via environment or file, never on the command line.)

## First Windows boot after a shrink

Windows may run a disk check (chkdsk) and reboot once. That is
expected after a partition resize — let it finish. If Windows
complains about the disk size, open Disk Management and let it
rescan; the filesystem was already resized by `ntfsresize` and the
partition table updated to match.

## If the GRUB menu or Windows entry is missing

- **Machine boots straight into Windows:** the firmware is using
  the Windows NVRAM entry first. Open the firmware boot menu
  (usually F12/Esc/F8 at power-on) and pick the AegisOS/GRUB
  entry, or set it first in firmware setup. The installer also
  installs the removable fallback (`EFI/BOOT/BOOTX64.EFI`) without
  overwriting Microsoft's files.
- **GRUB shows only AegisOS:** boot AegisOS and run
  `sudo update-grub` (os-prober is enabled). The installer adds an
  explicit Windows Boot Manager chainload entry if os-prober finds
  none, so this should be rare.
- **Secure Boot violation message:** the shim chain did not verify
  on this firmware (unproven path — see [phase0a.md](phase0a.md)).
  Turn Secure Boot off in firmware to boot, and report the machine/
  firmware so the chain can be fixed.
- **Installer refuses the disk:** read the refusal — it names the
  exact cause (BitLocker, hibernated/dirty NTFS, size limits) and
  the fix. Nothing was modified. See
  [troubleshooting.md](troubleshooting.md).
