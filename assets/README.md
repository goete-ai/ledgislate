# Ledgislate artwork

The complete supplied icon bundle lives in [`icons/`](icons/README.md). It includes
all four appearances, original PNG artwork, export masters, previews, platform
assets, build tools and the bundle's original validation records. Files inside
`icons/` are preserved byte for byte so its checksum manifests remain usable.

| Appearance | macOS | Windows | Linux |
| --- | --- | --- | --- |
| Light color | [ICNS](macos/ledgislate-light-color.icns) | [ICO](icons/variants/light-color/Windows/ledgislate-light-color.ico) | [hicolor](icons/variants/light-color/Linux/share/icons/hicolor/) |
| Dark color | [ICNS](macos/ledgislate-dark-color.icns) | [ICO](icons/variants/dark-color/Windows/ledgislate-dark-color.ico) | [hicolor](icons/variants/dark-color/Linux/share/icons/hicolor/) |
| Light grayscale | [ICNS](macos/ledgislate-light-grayscale.icns) | [ICO](icons/variants/light-grayscale/Windows/ledgislate-light-grayscale.ico) | [hicolor](icons/variants/light-grayscale/Linux/share/icons/hicolor/) |
| Dark grayscale | [ICNS](macos/ledgislate-dark-grayscale.icns) | [ICO](icons/variants/dark-grayscale/Windows/ledgislate-dark-grayscale.ico) | [hicolor](icons/variants/dark-grayscale/Linux/share/icons/hicolor/) |

The [overview](icons/previews/overview.png) compares every appearance on light and
dark surfaces. Each variant also includes an Xcode asset catalog, a macOS iconset,
individual Windows PNGs, and a Linux launcher template. The
[bundle guide](icons/README.md) describes sizes, rebuilding and optional Linux
icon installation.

The macOS links above use native compilations in [`macos/`](macos/manifest.json).
During integration, Apple's `iconutil` decoded the supplied ICNS files' 16px and
32px 1× entries as garbled images, although the supplied Pillow verifier passed.
Compiling the original iconsets with `iconutil` corrected those representations.
The original compiled files remain under `icons/` for provenance; prefer the
native files above or the original Xcode asset catalogs for macOS packaging.

All ten representations of each native compilation were decoded. Eight match the
source pixels exactly; the small 1× slots retain exact alpha and opaque pixels,
with differences in semitransparent RGB after native conversion. The native
[manifest](macos/manifest.json) records source/output hashes and conversion limits.
Rebuild into a new directory on macOS, from the repository root, with:

```sh
python3 -B assets/macos/rebuild.py /tmp/ledgislate-native-icons
```

The project README uses the existing 256px light-color PNG, displayed at 128px,
with the dark-color PNG selected by `prefers-color-scheme` where the Markdown
renderer supports `<picture>`. These are static raster assets. The launcher and
resource examples are packaging inputs; importing this bundle does not install a
desktop application or enable runtime platform support.

`MANIFEST.in` includes this directory in source distributions so the README's
relative image paths remain available in extracted source. The Python wheel
contains the runtime package, without this artwork bundle or its optional image
tool dependencies. Pillow and NumPy are needed only to rebuild or perform pixel
verification; they are not Ledgislate runtime dependencies.

## Provenance and verification

Imported from `ledgislate-icons-all-platforms-all-variants.zip`: 324 files,
61,746,375 uncompressed bytes. The supplied archive's SHA-256 is:

```text
f1351b550be2bba6661d6e5613e5d6e562b66b956754c032c0ab1e60af1bb8dd
```

The root [checksum manifest](icons/SHA256SUMS.txt) covers the other 323 bundle
files, including the original per-variant manifests and verification tools.
From the repository root, verify the imported bytes on macOS with:

```sh
(cd assets/icons && shasum -a 256 -c SHA256SUMS.txt)
```

On Linux, substitute `sha256sum -c SHA256SUMS.txt`. For PNG, ICNS and ICO pixel
checks, provision the optional dependencies from
[`icons/tools/requirements.txt`](icons/tools/requirements.txt) in a separate
environment and run:

```sh
python3 -B assets/icons/tools/verify_icons.py assets/icons
```

The supplied `validation.json` and `validation-external.txt` describe the original
bundle build. They are preserved as provenance, not rewritten as repository test
results. Native desktop rendering and Xcode compilation are separate from byte
and pixel verification; the bundle guide records their original coverage limits.
