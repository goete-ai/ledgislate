#!/usr/bin/env python3
"""Compile the supplied iconsets with macOS iconutil into a new directory.

Usage: python3 /path/to/assets/macos/rebuild.py /path/to/new/output

Requires macOS and Python 3.11+. This builds four ICNS files only. The checked-in
manifest records validation of the checked-in outputs; this command does not
generate or claim new pixel-validation results.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory with an existing parent")
    args = parser.parse_args()

    if sys.platform != "darwin":
        parser.error("native compilation requires macOS and /usr/bin/iconutil")

    bundle = Path(__file__).resolve().parent.parent / "icons"
    output = args.output.expanduser().absolute()
    if output.exists() or output.is_symlink():
        parser.error(f"output already exists: {output}")
    output = output.resolve()
    if output.is_relative_to(bundle.resolve()):
        parser.error("output must be outside the preserved assets/icons bundle")
    if not output.parent.is_dir():
        parser.error(f"output parent does not exist: {output.parent}")

    sources = [
        bundle / "variants" / variant / "macOS" / f"ledgislate-{variant}.iconset"
        for variant in ("dark-color", "dark-grayscale", "light-color", "light-grayscale")
    ]
    for source in sources:
        if not source.is_dir():
            parser.error(f"missing source iconset: {source}")

    output.mkdir()
    for source in sources:
        destination = output / f"{source.stem}.icns"
        subprocess.run(
            ["/usr/bin/iconutil", "-c", "icns", "-o", str(destination), str(source)],
            check=True,
        )
        print(destination)


if __name__ == "__main__":
    main()
