# AegisOS v6.0.1

First signed patch release. AegisOS 6.0.1 is delivered **in place**
to installed 6.0.0 systems — no reinstall, no reflashing. It
carries everything that landed on main since the 6.0.0 image:

- **Guided installer (`aegis-install`)** — whole-disk install with
  your own account, optional LUKS2 encryption, UEFI + BIOS boot.
  The default `analyst` account does not exist on installed
  systems.
- **Dual-boot alongside Windows** — Ubuntu-style: choose the
  AegisOS size, the Windows NTFS partition is shrunk, AegisOS
  installs beside it, GRUB offers both. Hard refusals for
  BitLocker and hibernated/Fast-Startup Windows volumes; back up
  first. Proven against a fake-Windows fixture in QEMU — try it
  in a Windows VM before a real disk.
- **In-place updater** — `sudo aegis-update apply` installs Debian
  security updates and signed AegisOS patch bundles (this one
  included), with backup and `aegis-update rollback`. Tampered
  bundles are rejected whole.
- **Console version fix** — `/api/health` now reports the real
  installed version instead of a hardcoded `6.0`.

## How to upgrade from 6.0.0

The shipped 6.0.0 image predates the patch-capable updater, so
run the bootstrap once (hash-verified), then apply:

```bash
curl -fsSL https://raw.githubusercontent.com/Die-Another-Day/AegisOS/main/aegis-v6/bootstrap-update.sh -o /tmp/bootstrap-update.sh
sudo bash /tmp/bootstrap-update.sh
sudo aegis-update apply
```

`apply` runs the Debian package updates and then applies this
signed patch (42,935 bytes). Verify afterwards:
`cat /etc/aegis-version` → `6.0.1`. Rollback if needed:
`sudo aegis-update rollback` (Debian package updates are not
rolled back).

Patch bundle: `v6.0.1-patch.tar.gz`
SHA256: `0c07195bdd4fc49a4bd6adefb27fa8c835ec8b19c90bc0c66c73b4244c2b97aa`

The bundle's manifest is Ed25519-signed; your updater verifies
the signature and every file hash before applying anything.

## Known limits

- Secure Boot is not supported yet — keep it off in firmware.
- Real hardware (Wi-Fi/GPU/suspend/battery) is unproven; QEMU and
  VirtualBox are the proven paths.
- Dual-boot shrink is proven on a fake-Windows fixture, not a
  real Windows installation. Back up, disable Fast Startup,
  decrypt BitLocker, and test in a VM first.
- Docs: `aegis-v6/docs/` in the repo (install, dual-boot,
  updating, FAQ, troubleshooting).
