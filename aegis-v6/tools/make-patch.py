#!/usr/bin/env python3
"""make-patch.py — build a signed AegisOS patch bundle (aegis-patch/1).

Diffs two aegis-v6/src trees (old vs new) and emits
`<tag>-patch.tar.gz` containing:

  manifest.json       format aegis-patch/1: from_version, to_version,
                      files[{installed_path, sha256, mode, size}],
                      deleted[installed_path], post_apply[]
  manifest.json.sig   detached Ed25519 signature over the exact
                      manifest.json bytes (openssl pkeyutl -rawin)
  files/<installed_path without leading />
                      the changed/new file contents

`aegis-update apply` downloads the bundle from the GitHub release,
verifies the signature against the public key baked into aegis-update,
verifies every file hash, backs up replaced/deleted files to
/var/lib/aegis/backup/<old-version>/, applies, runs post_apply
(systemctl restart/reload of aegis*.service only), and writes the new
/etc/aegis-version. Any failure rolls back automatically;
`aegis-update rollback` restores the most recent backup manually.

Installed-path mapping mirrors build-image.sh / setup-v6.sh exactly:

  src/bin/<name>              -> /usr/local/bin/<name>            0755
  src/server.py               -> /opt/aegis/server.py             0644
                                 + /usr/local/lib/aegis-server.py 0755
  src/labapp.py               -> /srv/labapp/labapp.py            0644
  src/v5-console.js           -> /opt/aegis/v5-console.js         0644
  src/frontend/**             -> /opt/aegis/**                    0644
  src/aegis*.service          -> /etc/systemd/system/<name>       0644
  src/saral/saral.py          -> /usr/local/bin/saral             0755
  src/saral/libs/**           -> /usr/local/lib/saral/libs/**     0644
  src/wayland/aegis-colours.py-> /usr/local/lib/aegis-colours.py  0755
  src/wayland/wallpapers/*.png-> /usr/share/aegis/wallpapers/     0644

Anything else that changed is REFUSED (the builder exits listing the
unmapped paths) — patching home-directory config, the kernel, or
arbitrary system paths is deliberately out of scope; those need a
full image. src/VERSION is not a file entry: to_version is written to
/etc/aegis-version by the updater (the builder checks the new tree's
VERSION matches --to when present). Known non-installed docs
(audit-v4.md, research-hyprland.md, saral/SARAL-README.md) are ignored.

Usage (cutting a real 6.0.1 patch release):
  git worktree add /tmp/aegis-old v6.0.0   # or any checkout of the old tree
  python3 aegis-v6/tools/make-patch.py \
      --old /tmp/aegis-old/aegis-v6/src --new aegis-v6/src \
      --from 6.0.0 --to 6.0.1 \
      --key ~/workspace/secureos-build/aegis-signing-private.pem \
      --out v6.0.1-patch.tar.gz \
      --post-apply "systemctl restart aegis.service"
  # then attach v6.0.1-patch.tar.gz as an asset of the v6.0.1
  # GitHub release; users' `sudo aegis-update apply` picks it up.

The private key must NEVER be committed or uploaded. Losing it means
no future signed patches until the key is rotated (new public key
baked into aegis-update, delivered via bootstrap/full image).
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

POST_APPLY_RE = re.compile(
    r"^systemctl (restart|reload) aegis[A-Za-z0-9_.-]*\.service$")

# Source files that exist in src/ but are not installed into the image.
IGNORED = {"audit-v4.md", "research-hyprland.md", "saral/SARAL-README.md",
           "VERSION"}


def map_installed(rel):
    """src-relative path -> list of (installed_path, mode), or None."""
    parts = rel.split("/")
    if len(parts) == 2 and parts[0] == "bin":
        return [(f"/usr/local/bin/{parts[1]}", "0755")]
    if rel == "server.py":
        return [("/opt/aegis/server.py", "0644"),
                ("/usr/local/lib/aegis-server.py", "0755")]
    if rel == "labapp.py":
        return [("/srv/labapp/labapp.py", "0644")]
    if rel == "v5-console.js":
        return [("/opt/aegis/v5-console.js", "0644")]
    if parts[0] == "frontend" and len(parts) >= 2:
        return [("/opt/aegis/" + "/".join(parts[1:]), "0644")]
    if len(parts) == 1 and re.fullmatch(r"aegis[A-Za-z0-9_.-]*\.service", rel):
        return [(f"/etc/systemd/system/{rel}", "0644")]
    if rel == "saral/saral.py":
        return [("/usr/local/bin/saral", "0755")]
    if parts[:2] == ["saral", "libs"] and len(parts) >= 3:
        return [("/usr/local/lib/saral/libs/" + "/".join(parts[2:]), "0644")]
    if rel == "wayland/aegis-colours.py":
        return [("/usr/local/lib/aegis-colours.py", "0755")]
    if parts[:2] == ["wayland", "wallpapers"] and len(parts) == 3 \
            and parts[2].endswith(".png"):
        return [(f"/usr/share/aegis/wallpapers/{parts[2]}", "0644")]
    return None


def tree_files(root):
    """{src-relative posix path: Path} for regular files under root."""
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_symlink():
            raise SystemExit(f"make-patch: refusing symlink in tree: {p}")
        if p.is_file():
            out[p.relative_to(root).as_posix()] = p
    return out


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--old", required=True, help="old aegis-v6/src tree")
    ap.add_argument("--new", required=True, help="new aegis-v6/src tree")
    ap.add_argument("--from", dest="from_version", required=True)
    ap.add_argument("--to", dest="to_version", required=True)
    ap.add_argument("--key", required=True,
                    help="Ed25519 private key PEM (never commit this)")
    ap.add_argument("--out", required=True, help="output <tag>-patch.tar.gz")
    ap.add_argument("--post-apply", action="append", default=[],
                    help="e.g. 'systemctl restart aegis.service' (repeatable)")
    args = ap.parse_args()

    for cmd in args.post_apply:
        if not POST_APPLY_RE.match(cmd):
            raise SystemExit(
                f"make-patch: post_apply not allowlisted: {cmd!r} "
                f"(only 'systemctl restart|reload aegis*.service')")
    if not os.path.isfile(args.key):
        raise SystemExit(f"make-patch: signing key not found: {args.key}")

    new_version_file = Path(args.new) / "VERSION"
    if new_version_file.is_file():
        v = new_version_file.read_text().strip()
        if v != args.to_version:
            raise SystemExit(
                f"make-patch: new tree VERSION is {v!r}, --to is "
                f"{args.to_version!r} — bump src/VERSION first")

    old_files = tree_files(args.old)
    new_files = tree_files(args.new)

    files = []          # manifest entries
    payload = {}        # tar member name -> bytes
    deleted = []
    unmapped = []

    for rel in sorted(set(old_files) | set(new_files)):
        if rel in IGNORED:
            continue
        mapped = map_installed(rel)
        in_old, in_new = rel in old_files, rel in new_files
        old_bytes = old_files[rel].read_bytes() if in_old else None
        new_bytes = new_files[rel].read_bytes() if in_new else None
        if in_old and in_new and old_bytes == new_bytes:
            continue
        if mapped is None:
            unmapped.append(rel)
            continue
        if in_new:
            for installed_path, mode in mapped:
                files.append({
                    "installed_path": installed_path,
                    "sha256": sha256_bytes(new_bytes),
                    "mode": mode,
                    "size": len(new_bytes),
                })
                payload["files" + installed_path] = new_bytes
        else:
            for installed_path, _mode in mapped:
                deleted.append(installed_path)

    if unmapped:
        raise SystemExit(
            "make-patch: changed files with no installed-path mapping "
            "(patch bundles cannot ship these; use a full image or "
            "extend the mapping deliberately):\n  " + "\n  ".join(unmapped))
    if not files and not deleted:
        raise SystemExit("make-patch: no changes between the two trees — "
                         "nothing to patch")

    files.sort(key=lambda e: e["installed_path"])
    deleted.sort()
    manifest = {
        "format": "aegis-patch/1",
        "from_version": args.from_version,
        "to_version": args.to_version,
        "files": files,
        "deleted": deleted,
        "post_apply": args.post_apply,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True)
                      + "\n").encode()

    with tempfile.TemporaryDirectory() as td:
        mpath = os.path.join(td, "manifest.json")
        spath = os.path.join(td, "manifest.json.sig")
        with open(mpath, "wb") as f:
            f.write(manifest_bytes)
        r = subprocess.run(
            ["openssl", "pkeyutl", "-sign", "-inkey", args.key,
             "-rawin", "-in", mpath, "-out", spath],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if r.returncode != 0:
            raise SystemExit(f"make-patch: openssl signing failed: "
                             f"{r.stderr.strip()}")
        sig_bytes = Path(spath).read_bytes()

    # Deterministic tar: sorted members, zeroed mtime/owner.
    with tarfile.open(args.out, "w:gz") as tar:
        members = {"manifest.json": manifest_bytes,
                   "manifest.json.sig": sig_bytes}
        members.update(payload)
        for name in sorted(members):
            data = members[name]
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))

    print(f"make-patch: {args.out} "
          f"({args.from_version} -> {args.to_version}, "
          f"{len(files)} file(s), {len(deleted)} deletion(s), "
          f"{os.path.getsize(args.out)} bytes)")
    for e in files:
        print(f"  {e['installed_path']}  {e['mode']}  {e['size']} bytes")
    for d in deleted:
        print(f"  DELETE {d}")
    for cmd in args.post_apply:
        print(f"  post_apply: {cmd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
