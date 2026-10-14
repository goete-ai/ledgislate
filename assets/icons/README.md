# Ledgislate — complete cross-platform icon bundle

Four approved gavel-and-slate variants, each packaged independently for macOS,
Windows and Linux desktops:

| Variant | Folder |
| --- | --- |
| Dark mode, color | `variants/dark-color/` |
| Light mode, color | `variants/light-color/` |
| Dark mode, grayscale | `variants/dark-grayscale/` |
| Light mode, grayscale | `variants/light-grayscale/` |

## What each variant contains

| Platform | Assets |
| --- | --- |
| macOS | Compiled `.icns`; complete ten-file `.iconset`; Xcode `Assets.xcassets/AppIcon.appiconset` with `Contents.json` |
| Windows | Seventeen-resolution, 32-bit `.ico`; individual PNGs at every ICO size plus 512 and 1024 pixels; `.rc` resource example |
| Linux | Twenty-six PNGs in `share/icons/hicolor/`, covering thirteen sizes at 1× and 2×; 256px `share/pixmaps/` fallback; `.desktop.in` launcher template |
| Source | Untouched original PNG, 1254px export master and 1024px export master |

### macOS sizes

The logical sizes are **16, 32, 128, 256 and 512 points**, each at 1× and 2×.
The largest representation is **1024 × 1024 pixels**. The `.icns` includes all ten
representations, including separate 16px and 32px 1× entries.

For a traditional app bundle use the `.icns` as its icon resource. For an Xcode
project, import the selected `AppIcon.appiconset` into your asset catalog and
select that set as the app icon. Import one variant at a time, or rename the
sets if you keep several in the same catalog.

To recompile the iconset with Apple's native tool on a Mac:

```sh
cd variants/dark-color/macOS
iconutil -c icns -o ledgislate-rebuilt.icns ledgislate-dark-color.iconset
```

### Windows sizes

The `.ico` contains **16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128,
160, 192 and 256px** entries. All use 32-bit color with alpha. Entries below
256px use BGRA bitmap data with an additional legacy AND mask; the 256px entry
uses PNG compression. Matching standalone PNGs are supplied, with additional
512px and 1024px PNGs for applications that load those directly.

Use the `.ico` for a shortcut, executable resource or your framework's icon
setting. `Windows/ledgislate-icon.rc` is a small resource example; adjust resource
ID 101 to your project and compile it with that folder as the working directory,
or adjust the icon path. This is not an MSIX package or a complete Store
submission asset set.

### Linux sizes and installation

The hicolor logical sizes are **16, 22, 24, 32, 36, 48, 64, 72, 96, 128, 192,
256 and 512px**, each at 1× and 2×. A directory such as `48x48@2/apps/` contains
96px images. The largest file is `512x512@2/apps/`, at 1024px. These are PNGs for
freedesktop-compatible environments, rather than distribution-specific formats.

Each variant has its own icon name, such as `ledgislate-dark-color`, so all four
can coexist. The optional Python installer copies icons only, preserves the
system's `hicolor/index.theme`, and never installs a launcher or changes your
application. It requires only Python's standard library:

```sh
# Inspect the destinations first; no files are written.
python3 tools/install_linux_icons.py --variant dark-color --dry-run

# Install for the current user under XDG_DATA_HOME (normally ~/.local/share).
python3 tools/install_linux_icons.py --variant dark-color

# Alternatively publish a chosen appearance under the common name ledgislate.
python3 tools/install_linux_icons.py --variant dark-color --name ledgislate
```

Existing, different destination files require `--force`. To stage package files
use `--data-home /path/to/staging/usr/share`. A `.desktop.in` file is provided as
a template only: replace its explicit launcher path placeholder with the command
you intend to run before installing a launcher. No GUI or executable is included.

## Artwork and transparency

The approved artwork was not regenerated or redrawn. Each output size was
resampled directly from its own original image using Lanczos in premultiplied-
alpha space. There is no upscaling. A consistent 4% transparent margin, rounded
to pixels and at least one pixel, keeps the gavel and debris away from the canvas
edge. The original alpha values, including soft edge/glow transparency, are
preserved through resampling; no opaque backplate was added.

The two grayscale **export sets** are strictly neutral: R=G=B in every pixel.
Small residual colors in the generated grayscale sources were removed during
export. `source/original.png` always remains the exact, unmodified input, including
its original channel values. The source images were unprofiled; exported PNGs
label their existing color values as sRGB. RGB under fully transparent exported
pixels is zeroed to avoid hidden-color contamination.

`previews/overview.png` shows every variant against white and dark surfaces.
`previews/small-sizes.png` shows the smaller raster exports at actual pixel sizes;
view it at 100% for an accurate comparison. Those preview surfaces are not part
of the icon assets. Very small exports preserve the composition rather than
substituting a separately simplified glyph.

These are **four separate static appearance choices**. This pack does not wire
up automatic light/dark switching, create an Apple layered `.icon`/Icon Composer
project, or convert the artwork into a genuine vector/SVG or symbolic icon.
Mode names follow the approved variants.

## Verification and rebuilding

`validation.json` records successful checks of exported PNG sizes, alpha/padding,
strict grayscale, original-source hashes, all ten ICNS representations and all
seventeen ICO frames per variant. Every embedded frame was decoded and compared
pixel-for-pixel with its matching PNG. ICO AND masks were checked as well.
`validation-external.txt` includes independent file identification and
ImageMagick enumeration of all four Windows ICO files.

Native rendering in Finder, Explorer, GNOME/KDE, and Xcode asset compilation were
not run in this Linux build environment. The included iconsets and source PNGs
remain available for native compilation and integration testing.

`SHA256SUMS.txt` covers every other file in this archive. Each variant also has a
local checksum list. To verify, from the bundle root:

```sh
# Linux
sha256sum -c SHA256SUMS.txt

# macOS
shasum -a 256 -c SHA256SUMS.txt

# Structural/pixel checks; requires Pillow and NumPy.
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/requirements.txt
.venv/bin/python tools/verify_icons.py .
```

The builder reproduces the platform icon assets and per-variant manifests from
the originals in this bundle; it does not regenerate the handoff documentation,
previews, archive files or checksum reports. It writes to a new directory only:

```sh
.venv/bin/python tools/build_icons.py --sources . --output ../ledgislate-rebuilt
```

Platform documentation is listed in `REFERENCES.md`.
