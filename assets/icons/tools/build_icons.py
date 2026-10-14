#!/usr/bin/env python3
"""Build Ledgislate's four raster icon packs without regenerating the artwork.

Requires Python 3.11+, Pillow and NumPy. Every raster size is resampled directly
from its original image using premultiplied-alpha Lanczos interpolation.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, PngImagePlugin

VARIANTS = {
    "dark-color": "Dark mode — color",
    "light-color": "Light mode — color",
    "dark-grayscale": "Dark mode — grayscale",
    "light-grayscale": "Light mode — grayscale",
}
WINDOWS_SIZES = [16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 160, 192, 256]
LINUX_SIZES = [16, 22, 24, 32, 36, 48, 64, 72, 96, 128, 192, 256, 512]
MAC_REPS = [
    (16, 1, "icp4"), (16, 2, "ic11"),
    (32, 1, "icp5"), (32, 2, "ic12"),
    (128, 1, "ic07"), (128, 2, "ic13"),
    (256, 1, "ic08"), (256, 2, "ic14"),
    (512, 1, "ic09"), (512, 2, "ic10"),
]


def save_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def png_bytes(image: Image.Image) -> bytes:
    stream = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    # These generated source images have no embedded profile; explicitly label
    # their existing RGB values as sRGB, without doing a color-space conversion.
    info.add(b"sRGB", b"\x00")
    image.save(stream, "PNG", compress_level=9, pnginfo=info)
    return stream.getvalue()


def prepare_source(source: Image.Image, grayscale: bool) -> Image.Image:
    image = source.convert("RGBA")
    if grayscale:
        alpha = image.getchannel("A")
        image = ImageOps.grayscale(image.convert("RGB")).convert("RGBA")
        image.putalpha(alpha)
    rgba = np.array(image)
    rgba[rgba[:, :, 3] == 0, :3] = 0
    return Image.fromarray(rgba)


class Renderer:
    """Render all sizes directly from the approved source, never upsampling."""

    def __init__(self, source: Image.Image):
        self.source = source
        self.images: dict[int, Image.Image] = {}
        self.pngs: dict[int, bytes] = {}

    def image(self, size: int) -> Image.Image:
        if size not in self.images:
            # A consistent 4% clear margin keeps the original gavel/debris away
            # from the canvas edge. At very small sizes this is at least 1 px.
            margin = max(1, round(size * 0.04))
            inside = size - 2 * margin
            if inside > min(self.source.size):
                raise ValueError(f"{size}px export would upscale the source")
            # Pillow's RGBa mode stores premultiplied RGB, so hidden transparent
            # pixel colors do not bleed into the visible downsampled outline.
            scaled = self.source.convert("RGBa").resize(
                (inside, inside), Image.Resampling.LANCZOS
            ).convert("RGBA")
            pixels = np.array(scaled)
            pixels[pixels[:, :, 3] == 0, :3] = 0
            scaled = Image.fromarray(pixels)
            canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            canvas.paste(scaled, (margin, margin))
            self.images[size] = canvas
        return self.images[size]

    def png(self, size: int) -> bytes:
        if size not in self.pngs:
            self.pngs[size] = png_bytes(self.image(size))
        return self.pngs[size]


def make_icns(renderer: Renderer) -> bytes:
    chunks = []
    for points, scale, tag in MAC_REPS:
        payload = renderer.png(points * scale)
        chunks.append(tag.encode("ascii") + struct.pack(">I", 8 + len(payload)) + payload)
    toc_payload = b"".join(chunk[:8] for chunk in chunks)
    toc = b"TOC " + struct.pack(">I", len(toc_payload) + 8) + toc_payload
    content = toc + b"".join(chunks)
    return b"icns" + struct.pack(">I", 8 + len(content)) + content


def ico_dib(image: Image.Image) -> bytes:
    pixels = np.array(image.convert("RGBA"))
    height, width, _ = pixels.shape
    xor = pixels[::-1, :, [2, 1, 0, 3]].tobytes()
    # A 1-bit, DWORD-aligned AND mask is present for legacy consumers, in
    # addition to the actual 8-bit alpha channel in the 32-bit BGRA bitmap.
    stride = ((width + 31) // 32) * 4
    mask = bytearray(height * stride)
    for y, row in enumerate(pixels[::-1, :, 3]):
        for x in np.flatnonzero(row == 0):
            mask[y * stride + int(x) // 8] |= 0x80 >> (int(x) % 8)
    header = struct.pack("<IiiHHIIiiII", 40, width, height * 2, 1, 32, 0,
                         len(xor) + len(mask), 0, 0, 0, 0)
    return header + xor + bytes(mask)


def make_ico(renderer: Renderer) -> bytes:
    payloads = [renderer.png(n) if n == 256 else ico_dib(renderer.image(n))
                for n in WINDOWS_SIZES]
    offset = 6 + 16 * len(WINDOWS_SIZES)
    directory = []
    for size, payload in zip(WINDOWS_SIZES, payloads):
        directory.append(struct.pack("<BBBBHHII", size % 256, size % 256,
                                     0, 0, 1, 32, len(payload), offset))
        offset += len(payload)
    return struct.pack("<HHH", 0, 1, len(payloads)) + b"".join(directory) + b"".join(payloads)


def build_variant(slug: str, source_path: Path, root: Path) -> None:
    target = root / "variants" / slug
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite existing variant: {target}")
    target.mkdir(parents=True)
    (target / "source").mkdir()
    original = target / "source" / "original.png"
    shutil.copyfile(source_path, original)
    with Image.open(original) as image:
        image.load()
        if image.size[0] != image.size[1] or image.size[0] < 1024:
            raise ValueError(f"Source must be square and at least 1024px: {original}")
        original_size = image.size
        prepared = prepare_source(image, "grayscale" in slug)
    renderer = Renderer(prepared)
    write(target / "source" / "master-1254.png", renderer.png(1254))
    write(target / "source" / "master-1024.png", renderer.png(1024))

    base = f"ledgislate-{slug}"
    mac = target / "macOS"
    iconset = mac / f"{base}.iconset"
    xcassets = mac / "Assets.xcassets"
    appicon = xcassets / "AppIcon.appiconset"
    entries = []
    for size, scale, _tag in MAC_REPS:
        name = f"icon_{size}x{size}" + ("@2x" if scale == 2 else "") + ".png"
        data = renderer.png(size * scale)
        write(iconset / name, data)
        write(appicon / name, data)
        entries.append({"idiom": "mac", "size": f"{size}x{size}",
                        "scale": f"{scale}x", "filename": name})
    save_json(xcassets / "Contents.json", {"info": {"author": "xcode", "version": 1}})
    save_json(appicon / "Contents.json", {"images": entries,
                                         "info": {"author": "xcode", "version": 1}})
    write(mac / f"{base}.icns", make_icns(renderer))

    windows = target / "Windows"
    write(windows / f"{base}.ico", make_ico(renderer))
    for size in WINDOWS_SIZES + [512, 1024]:
        write(windows / "png" / f"{base}-{size}.png", renderer.png(size))
    (windows / "ledgislate-icon.rc").write_text(
        '// Example Windows resource entry; adjust resource ID 101 to your project.\n'
        f'101 ICON "{base}.ico"\n', encoding="utf-8")

    linux = target / "Linux"
    for size in LINUX_SIZES:
        for scale in (1, 2):
            dirname = f"{size}x{size}" + ("@2" if scale == 2 else "")
            write(linux / "share" / "icons" / "hicolor" / dirname / "apps" /
                  f"{base}.png", renderer.png(size * scale))
    write(linux / "share" / "pixmaps" / f"{base}.png", renderer.png(256))
    # This intentionally remains a template; the artwork does not define what
    # command a desktop launcher should run, nor does it create a GUI application.
    (linux / "ledgislate.desktop.in").write_text(
        "[Desktop Entry]\nType=Application\nName=Ledgislate\n"
        "Comment=Qualification ledger for code changes\n"
        "Exec=/ABSOLUTE/PATH/TO/YOUR/LEDGISLATE-LAUNCHER\n"
        f"Icon={base}\nTerminal=true\nCategories=Development;\n",
        encoding="utf-8")
    metadata = {
        "name": "Ledgislate", "variant": slug, "label": VARIANTS[slug],
        "source": {"file": "source/original.png", "size": list(original_size),
                   "sha256": hashlib.sha256(original.read_bytes()).hexdigest(),
                   "original_preserved_byte_for_byte": True},
        "processing": {
            "generation_or_redrawing": False, "source_alpha_preserved": True,
            "resampling": "Lanczos in premultiplied-alpha RGBa; each size from the original",
            "padding_each_edge": "4% of output canvas, rounded; minimum 1 pixel",
            "color_space": "original unprofiled RGB interpreted as sRGB",
            "strict_grayscale": "grayscale" in slug,
            "transparent_pixel_rgb_zeroed": True,
            "upscaling": False,
        },
        "macOS": {"logical_sizes": [16, 32, 128, 256, 512],
                  "scales": [1, 2], "icns_representations": len(MAC_REPS),
                  "maximum_pixel_size": 1024},
        "Windows": {"ico_sizes": WINDOWS_SIZES,
                    "ico_bit_depth": 32,
                    "ico_encoding": "32-bit BGRA DIB + 1-bit AND mask below 256px; RGBA PNG at 256px",
                    "additional_png_sizes": [512, 1024]},
        "Linux": {"hicolor_logical_sizes": LINUX_SIZES, "scales": [1, 2],
                  "maximum_pixel_size": 1024, "icon_name": base,
                  "pixmaps_fallback_size": 256},
    }
    save_json(target / "manifest.json", metadata)
    print(f"Built {slug}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, required=True,
                        help="A prior bundle root, with variants/<name>/source/original.png")
    parser.add_argument("--output", type=Path, required=True,
                        help="New output directory; must not exist")
    parser.add_argument("--variant", choices=list(VARIANTS), action="append",
                        help="Build selected variants; default is all four")
    args = parser.parse_args()
    slugs = args.variant or list(VARIANTS)
    if args.output.exists():
        parser.error("Output already exists; choose a new output directory")
    for slug in slugs:
        src = args.sources / "variants" / slug / "source" / "original.png"
        if not src.is_file():
            parser.error(f"Missing source: {src}")
    args.output.mkdir(parents=True)
    for slug in slugs:
        build_variant(slug, args.sources / "variants" / slug / "source" / "original.png", args.output)


if __name__ == "__main__":
    main()
