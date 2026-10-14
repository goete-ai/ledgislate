#!/usr/bin/env python3
"""Validate the raster files, ICNS/ICO representations, and bundle checksums.

Requires Python 3.11+, Pillow, and NumPy. This validates file content and pixel
round-trips; it is not a substitute for testing the icons in each native shell.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import struct
from pathlib import Path
import numpy as np
from PIL import Image


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def rgba(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.array(image.convert("RGBA"))


def check_image(image: Image.Image, width: int, height: int, gray: bool, label: str) -> None:
    require(image.size == (width, height), f"Wrong dimensions: {label}: {image.size}")
    require(image.mode == "RGBA", f"Not RGBA: {label}: {image.mode}")
    pixels = np.array(image)
    a = pixels[:, :, 3]
    require(int(a.min()) == 0 and int(a.max()) > 240, f"Invalid alpha range: {label}")
    require(not a[0].any() and not a[-1].any() and not a[:, 0].any() and not a[:, -1].any(),
            f"Nontransparent canvas border: {label}")
    require(not pixels[a == 0, :3].any(), f"RGB data beneath fully clear pixels: {label}")
    if gray:
        require(np.array_equal(pixels[:, :, 0], pixels[:, :, 1]) and
                np.array_equal(pixels[:, :, 1], pixels[:, :, 2]), f"Not strict grayscale: {label}")


def verify_variant(target: Path) -> dict:
    metadata = json.loads((target / "manifest.json").read_text())
    slug = metadata["variant"]
    gray = metadata["processing"]["strict_grayscale"]
    base = f"ledgislate-{slug}"
    orig = target / "source" / "original.png"
    require(hashlib.sha256(orig.read_bytes()).hexdigest() == metadata["source"]["sha256"],
            f"Original source digest differs: {slug}")
    require(list(Image.open(orig).size) == metadata["source"]["size"], "Source size mismatch")

    png_specs: dict[Path, int] = {
        target / "source" / "master-1254.png": 1254,
        target / "source" / "master-1024.png": 1024,
    }
    appicon = target / "macOS" / "Assets.xcassets" / "AppIcon.appiconset"
    contents = json.loads((appicon / "Contents.json").read_text())
    expected_slots = {(n, s) for n in (16, 32, 128, 256, 512) for s in (1, 2)}
    actual_slots = set()
    for entry in contents["images"]:
        n = int(entry["size"].split("x")[0]); s = int(entry["scale"][0])
        require(entry["idiom"] == "mac", "Non-mac slot in macOS appiconset")
        actual_slots.add((n, s))
        p1 = appicon / entry["filename"]
        p2 = target / "macOS" / f"{base}.iconset" / entry["filename"]
        png_specs[p1] = png_specs[p2] = n * s
        require(p1.read_bytes() == p2.read_bytes(), f"Iconset/catalog disagree: {slug}")
    require(actual_slots == expected_slots and len(contents["images"]) == 10,
            f"Incomplete Xcode/iconset slots: {slug}")
    for n in metadata["Windows"]["ico_sizes"] + metadata["Windows"]["additional_png_sizes"]:
        png_specs[target / "Windows" / "png" / f"{base}-{n}.png"] = n
    for n in metadata["Linux"]["hicolor_logical_sizes"]:
        for s in (1, 2):
            folder = f"{n}x{n}" + ("@2" if s == 2 else "")
            png_specs[target / "Linux" / "share" / "icons" / "hicolor" / folder / "apps" /
                      f"{base}.png"] = n * s
    png_specs[target / "Linux" / "share" / "pixmaps" / f"{base}.png"] = 256
    require(set(target.rglob("*.png")) == set(png_specs) | {orig}, f"Unexpected/missing PNG: {slug}")
    for path, n in png_specs.items():
        with Image.open(path) as image:
            image.load()
            require(image.info.get("srgb") == 0, f"Missing sRGB tag: {path}")
            check_image(image, n, n, gray, str(path))

    # Parse ICNS independently of the writer, verify TOC, and compare every
    # decoded representation to its corresponding .iconset source PNG.
    expected_tags = {
        b"icp4": (16, 1), b"ic11": (16, 2), b"icp5": (32, 1), b"ic12": (32, 2),
        b"ic07": (128, 1), b"ic13": (128, 2), b"ic08": (256, 1), b"ic14": (256, 2),
        b"ic09": (512, 1), b"ic10": (512, 2),
    }
    path = target / "macOS" / f"{base}.icns"
    data = path.read_bytes()
    require(data[:4] == b"icns" and struct.unpack_from(">I", data, 4)[0] == len(data),
            f"Invalid ICNS header: {slug}")
    chunks = {}; lengths = {}; toc = None; pos = 8
    while pos < len(data):
        tag, length = struct.unpack_from(">4sI", data, pos)
        require(length >= 8 and pos + length <= len(data), f"Invalid ICNS chunk length: {slug}")
        payload = data[pos + 8:pos + length]
        if tag == b"TOC ":
            require(toc is None, "Duplicate ICNS TOC")
            toc = payload
        else:
            require(tag not in chunks, "Duplicate ICNS representation")
            chunks[tag] = payload; lengths[tag] = length
        pos += length
    require(set(chunks) == set(expected_tags), f"Incorrect ICNS representation set: {slug}")
    require(toc is not None and len(toc) == len(chunks) * 8, "Invalid ICNS TOC size")
    require(dict(struct.iter_unpack(">4sI", toc)) == lengths, "ICNS TOC mismatch")
    with Image.open(path) as icns:
        require(set(icns.info["sizes"]) == {(n, n, s) for n, s in expected_tags.values()},
                "Pillow ICNS advertised-size mismatch")
        for tag, (n, s) in expected_tags.items():
            name = f"icon_{n}x{n}" + ("@2x" if s == 2 else "") + ".png"
            expected = rgba(target / "macOS" / f"{base}.iconset" / name)
            with Image.open(io.BytesIO(chunks[tag])) as payload:
                check_image(payload, n * s, n * s, gray, tag.decode())
                require(np.array_equal(np.array(payload), expected), "ICNS payload changed pixels")
            decoded = icns.icns.getimage((n, n, s)).convert("RGBA")
            require(np.array_equal(np.array(decoded), expected), "ICNS decoder round-trip mismatch")

    # Parse ICO directory and DIB/PNG payloads; Pillow supplies the independent
    # multi-resolution ICO decoder for round-trip comparisons at every size.
    path = target / "Windows" / f"{base}.ico"
    data = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    sizes = metadata["Windows"]["ico_sizes"]
    require((reserved, kind, count) == (0, 1, len(sizes)), "Invalid ICO header")
    expected_offset = 6 + 16 * count
    with Image.open(path) as ico:
        require(ico.ico.sizes() == {(n, n) for n in sizes}, "ICO missing declared size")
        for i, n in enumerate(sizes):
            w, h, colors, reserved, planes, bits, length, offset = struct.unpack_from(
                "<BBBBHHII", data, 6 + i * 16)
            require((w or 256, h or 256, colors, reserved, planes, bits) == (n, n, 0, 0, 1, 32),
                    "Invalid ICO directory entry")
            require(offset == expected_offset and offset + length <= len(data), "ICO offset/length mismatch")
            payload = data[offset:offset + length]
            expected_offset += length
            expected = rgba(target / "Windows" / "png" / f"{base}-{n}.png")
            if n == 256:
                require(payload[:8] == b"\x89PNG\r\n\x1a\n", "256px ICO is not PNG")
            else:
                hdr = struct.unpack_from("<IiiHHIIiiII", payload)
                require(hdr[:6] == (40, n, n * 2, 1, 32, 0), "Invalid ICO DIB header")
                stride = ((n + 31) // 32) * 4
                require(length == 40 + n * n * 4 + n * stride, "Invalid ICO DIB payload size")
                # Validate each legacy mask bit, not just the alpha-aware result.
                mask = np.frombuffer(payload[40 + n * n * 4:], dtype=np.uint8).reshape(n, stride)
                mask_bits = np.unpackbits(mask, axis=1)[:, :n]
                require(np.array_equal(mask_bits, expected[::-1, :, 3] == 0), "Incorrect ICO AND mask")
            decoded = ico.ico.getimage((n, n)).convert("RGBA")
            check_image(decoded, n, n, gray, f"ICO {n}")
            require(np.array_equal(np.array(decoded), expected), f"ICO {n}px pixel round-trip mismatch")
    require(expected_offset == len(data), "ICO trailing bytes")
    return {"variant": slug, "status": "pass", "original_source_digest": "pass",
            "exported_pngs_checked": len(png_specs), "macOS_representations_checked": len(expected_tags),
            "Windows_frames_checked": len(sizes), "Linux_hicolor_files_checked": 26,
            "strict_grayscale_checked": gray, "alpha_and_padding": "pass",
            "native_OS_shell_test": "not_run"}


def verify_checksums(root: Path) -> int:
    path = root / "SHA256SUMS.txt"
    if not path.exists():
        return 0
    count = 0
    for line in path.read_text().splitlines():
        digest, name = line.split("  ", 1)
        rel = Path(name)
        require(not rel.is_absolute() and ".." not in rel.parts, "Unsafe checksum path")
        asset = root / rel
        require(asset.is_file(), f"Missing checksum file: {name}")
        require(hashlib.sha256(asset.read_bytes()).hexdigest() == digest, f"Checksum failed: {name}")
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).resolve().parents[1])
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    targets = sorted(p for p in (args.root / "variants").iterdir() if (p / "manifest.json").exists())
    require(bool(targets), "No variant manifests found")
    results = [verify_variant(target) for target in targets]
    checksums = verify_checksums(args.root)
    report = {"status": "pass", "checksummed_files_verified": checksums, "variants": results,
              "scope": "File structures, exact sizes, alpha, grayscale, source digests, and PNG/ICNS/ICO pixel round-trips",
              "not_tested": ["macOS Finder/Dock", "Windows Explorer/taskbar", "GUI desktop rendering on Linux", "Xcode actool compilation"]}
    text = json.dumps(report, indent=2) + "\n"
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
