# Updating AegisOS

One command updates everything, in place — no reinstall, no
reflashing for normal updates:

```bash
aegis-update check        # what is available (any user)
sudo aegis-update apply   # install it (root)
sudo aegis-update rollback  # undo the last AegisOS patch (root)
```

## What `apply` does

1. **Debian packages** — `apt-get update`, then a non-interactive
   `apt-get upgrade` (your existing config files are kept;
   reboot-needed is reported). If the Debian mirror is unreachable,
   apply warns loudly and continues with the AegisOS step instead
   of blocking a security patch. The warning is repeated in the
   final summary.
2. **AegisOS patch bundle** — when the latest release carries a
   signed patch for your installed version, it is applied in
   place:
   - the bundle's Ed25519 signature is verified against the public
     key built into `aegis-update` (see "How verification works"),
   - every file's SHA256 is verified, and only allowlisted paths
     may be touched,
   - files being replaced or deleted are backed up to
     `/var/lib/aegis/backup/<old-version>/`,
   - services are restarted, and the version file
     (`/etc/aegis-version`) is written last.
   Any failure rolls back automatically. A bad signature or hash
   rejects the whole bundle — nothing is applied.

`check` shows both kinds separately: Debian updates available
(security updates counted on their own) and the AegisOS release
(signed patch bundle, or full image for major jumps). Offline,
both commands fail gracefully with a clear message.

## Patch vs full image

- **Patch bundle** (e.g. 6.0.0 → 6.0.1): small, signed, in place,
  rollback available. This is the normal path.
- **Full image**: major version jumps, or a release with no patch
  for your version. Parts are streamed one at a time (download →
  verify → append → delete, so peak disk use stays low), staged
  under `/var/lib/aegis/update/<tag>/`, and the updater prints
  STOP with flashing instructions. It never touches the disk you
  booted from; an already-staged verified image is resumed, not
  re-downloaded. Installing the staged image is your deliberate
  step (see [install.md](install.md)).

## Rollback

```bash
sudo aegis-update rollback
```

Restores the most recent patch backup — files and version — and
restarts services. Debian apt updates are **not** rolled back
(apt has no safe general undo); only the AegisOS patch is.

## The bootstrap (getting the current updater)

The shipped v6.0.0 image predates in-place patch updates. The
bootstrap installs the current scripts from GitHub main —
hash-verified, installs verified afterwards — including the
patch-capable updater and the installer:

```bash
curl -fsSL https://raw.githubusercontent.com/Die-Another-Day/AegisOS/main/aegis-v6/bootstrap-update.sh -o /tmp/bootstrap-update.sh
sudo bash /tmp/bootstrap-update.sh
sudo aegis-update apply
```

Re-running the bootstrap later is safe: it never downgrades your
version file. Do not run it on a corrupted disk (filesystem
errors like "Structure needs cleaning") — replace the disk first.

## How verification works (for users)

Every patch bundle contains a manifest listing each file and its
SHA256, plus a detached Ed25519 signature over that manifest made
with the maintainer's private key. Your `aegis-update` contains
the matching public key and refuses any bundle whose signature or
file hashes do not verify — a tampered download or a compromised
release asset cannot install. The private key is never in the
repo; if it were ever lost, a new public key would be delivered
via the bootstrap/full image before further patches are signed.
