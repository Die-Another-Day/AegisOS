# Troubleshooting

## Lock screen says "Wrong password"

- On the **live image** the password is `secure` (user `analyst`).
  On an **installed** system it is the password you set during
  install — `analyst`/`secure` no longer exists there.
- Check Caps Lock and keyboard layout; the lock screen verifies
  through PAM, same as the console login.
- Still stuck? Switch to a text console (Ctrl+Alt+F2 in the VM),
  log in there, and test with `echo <password> | sudo -S true;
  echo exit:$?` — `exit:0` means the password is right and the
  problem is the graphical session; anything else means the
  password itself is wrong.

## No mouse cursor in VirtualBox / QEMU

In VMs AegisOS uses software cursors deliberately (the DRM hardware
cursor plane failed on QEMU virtio-vga and VirtualBox VMSVGA);
bare metal uses hardware cursors. Detection is automatic
(`aegis-customise-apply --show` shows the effective setting; force
with `hardware_cursors=off` in `~/.config/aegis/customise.conf`).
If the cursor is missing: use the VM's own display (not serial),
QEMU with `-vga virtio`, and make sure you are on the current
scripts (`sudo bash /tmp/bootstrap-update.sh` after downloading
it — see [updating.md](updating.md)). Click inside the VM window
to capture the pointer.

## GUI will not start

Hyprland needs the machine's own display. From a serial console,
SSH, or a WSL terminal it can **never** start — there is no
display, VT, or seat there, and no code fix changes that.
`aegis-gui` detects this and fails fast with the working paths:
run it on tty1 of the VM's own display, or use QEMU
`-vga virtio -vnc :1` and connect a VNC viewer to localhost:5901.

## "Structure needs cleaning" / filesystem errors

The disk was hard-powered-off. Always shut down with
`sudo poweroff`. Do not run the bootstrap or updater on a
corrupted disk — replace it with a fresh image and reinstall;
your installed system is a separate disk and is not affected by a
corrupted live image.

## Updates: "cannot reach the GitHub API"

You are offline or GitHub is unreachable from the VM (check NAT
networking). Nothing was changed; retry when connected. `check`
and `apply` fail gracefully offline — no partial state.

## Updates: apt step warns and continues

That is by design: if the Debian mirror is unreachable, `apply`
warns loudly and still applies the signed AegisOS patch, so a
dead mirror cannot block a security patch. Fix networking and
re-run `sudo aegis-update apply` to get the Debian updates.

## Updates: bundle rejected (signature/hash)

Nothing was applied — that is the verification doing its job.
Re-download by re-running `apply`; if it keeps failing, the
release asset or your connection is being tampered with, or the
signing key has rotated (a new updater arrives via bootstrap
first in that case). Do not try to bypass the check.

## Installer refusals and what they mean

- **"refusing the disk the running system booted from"** — attach
  a separate target disk; the installer never wipes its own disk.
- **Mounted partitions / active swap** — unmount them, or pick
  another disk. In a VM, make sure the target is a new virtual
  disk, not the AegisOS disk.
- **Disk too small** — installation needs the rootfs plus margin;
  use at least a 16 GiB target.
- **BitLocker detected** — decrypt the Windows partition in
  Windows first (manage-bde / Settings), then retry.
- **Hibernated/dirty NTFS (Fast Startup)** — in Windows, disable
  Fast Startup and shut down fully (not restart, not sleep), then
  retry. See [dual-boot.md](dual-boot.md).
- **Shrink below minimum / size too large** — Windows must keep
  its minimum size plus 2 GiB margin; free up space in Windows or
  request a smaller AegisOS size.
- **Missing tools / apt failed before wiping** — the installer
  downloads its tools first and aborts with nothing modified if
  it cannot. Connect the VM to the internet and retry.
- **Wrong confirmation typed** — type the exact phrase shown
  (`ERASE /dev/<disk>` or `SHRINK /dev/<disk>`). This is
  deliberate friction before destructive operations.

## Dual-boot: Windows entry missing / boots straight to Windows

See "If the GRUB menu or Windows entry is missing" in
[dual-boot.md](dual-boot.md) — firmware boot order first, then
`sudo update-grub`.

## Console API version looks wrong

`/api/health` reports the installed version from
`/etc/aegis-version`. Older builds hardcoded `6.0`; current builds
report the real version (6.0.1 after the patch). `cat
/etc/aegis-version` is always the ground truth.
