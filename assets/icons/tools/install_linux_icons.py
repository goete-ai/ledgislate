#!/usr/bin/env python3
"""Install only Ledgislate PNG icons; never create a launcher or edit index.theme.

Defaults to the per-user XDG data directory. Existing different files require
--force. --dry-run lists the planned destinations without writing anything.
"""
from __future__ import annotations
import argparse
import os
import re
import shutil
import tempfile
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    choices = sorted(p.name for p in (root / "variants").iterdir() if p.is_dir())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=choices, required=True)
    parser.add_argument("--name", help="Installed icon name; default is ledgislate-<variant>")
    parser.add_argument("--data-home", type=Path,
                        help="Destination data directory; default $XDG_DATA_HOME or ~/.local/share")
    parser.add_argument("--force", action="store_true", help="Replace existing different icon files")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    name = args.name or f"ledgislate-{args.variant}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        parser.error("--name must be a simple icon basename, without slashes or spaces")
    env = os.environ.get("XDG_DATA_HOME", "")
    default = Path(env) if env and Path(env).is_absolute() else Path.home() / ".local" / "share"
    data_home = (args.data_home or default).expanduser().resolve()
    source = root / "variants" / args.variant / "Linux" / "share"
    items = []
    for src in sorted(source.rglob("*.png")):
        rel = src.relative_to(source)
        dst = data_home / rel.parent / (name + ".png")
        if dst.is_symlink():
            parser.error(f"Refusing to replace a symlink: {dst}")
        if dst.exists():
            if not dst.is_file():
                parser.error(f"Destination is not a file: {dst}")
            if src.read_bytes() == dst.read_bytes():
                continue
            if not args.force:
                parser.error(f"Existing different file (use --force to replace): {dst}")
        items.append((src, dst))
    if args.dry_run:
        for src, dst in items:
            print(f"{src.relative_to(root)} -> {dst}")
        print(f"Dry run: {len(items)} files; icon name: {name}")
        return
    for src, dst in items:
        dst.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".ledgislate-icon-", dir=dst.parent)
        temp = Path(temp_name)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(src.read_bytes())
            temp.chmod(0o644)
            os.replace(temp, dst)
        finally:
            temp.unlink(missing_ok=True)
    hicolor = data_home / "icons" / "hicolor"
    if items and hicolor.exists():
        # Invalidate theme lookup caches by changing the theme directory mtime.
        os.utime(hicolor, None)
    print(f"Installed {len(items)} files. Icon name: {name}")
    print("No launcher was installed; no index.theme was changed.")


if __name__ == "__main__":
    main()
