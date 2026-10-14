# Ledgislate — Light mode — grayscale

This folder is a complete, standalone icon asset set for the approved **light mode — grayscale**
gavel-and-slate artwork. All exported icons retain a transparent background.

## macOS

Use `macOS/ledgislate-light-grayscale.icns`, or import
`macOS/Assets.xcassets/AppIcon.appiconset` into Xcode. The matching
`macOS/ledgislate-light-grayscale.iconset` contains all ten standard representations:
16, 32, 128, 256 and 512 points, each at 1× and 2× (up to 1024px).

On a Mac, you can recompile the iconset:

```sh
cd macOS
iconutil -c icns -o ledgislate-rebuilt.icns ledgislate-light-grayscale.iconset
```

## Windows

`Windows/ledgislate-light-grayscale.ico` contains seventeen 32-bit alpha representations:
16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 160, 192 and 256px.
Matching PNGs, plus 512px and 1024px files, are in `Windows/png/`.
`Windows/ledgislate-icon.rc` is an optional executable-resource example.

## Linux

The icons are under `Linux/share/icons/hicolor/`, with thirteen logical sizes
(16, 22, 24, 32, 36, 48, 64, 72, 96, 128, 192, 256 and 512px), each at 1× and 2×.
The largest actual raster is 1024px. A 256px pixmaps fallback is also included.
The icon name is **`ledgislate-light-grayscale`**, allowing the variants to coexist.

To install manually for the current user, from this variant folder:

```sh
data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
mkdir -p "$data_home/icons" "$data_home/pixmaps"
cp -R Linux/share/icons/hicolor "$data_home/icons/"
cp Linux/share/pixmaps/ledgislate-light-grayscale.png "$data_home/pixmaps/"
touch "$data_home/icons/hicolor"
```

Those commands replace existing icons with the same variant-specific name; they
do not replace `hicolor/index.theme`. The all-variants bundle also includes an
installer with overwrite checks and a dry-run option.

`Linux/ledgislate.desktop.in` is a launcher template, not an installed launcher.
Replace the explicit command-path placeholder before using it. The icon assets
do not provide a GUI or an executable.

## Source and export notes

`source/original.png` is the unchanged 1254px input. The 1254px and 1024px masters
are ready-to-use exports with consistent transparent margins. Every size is
resampled directly from the original with premultiplied-alpha Lanczos, with no
upscaling and no redrawing. A 4% clear margin (minimum one pixel) protects the
silhouette. Original soft alpha is retained; fully transparent exported pixels
have zero RGB. Exported PNGs are labeled sRGB.

Grayscale exports, where applicable, are strictly neutral R=G=B; their original
input is preserved even where it contained residual color. Tiny sizes are raster
reductions of the same approved artwork, not separately simplified symbols.

This is one static appearance; these files alone do not implement automatic
light/dark switching. No vector, symbolic-icon, MSIX package or layered Apple
Icon Composer source is claimed. No new artwork or license was added.

`manifest.json` lists the representations, source digest and processing choices.
`SHA256SUMS.txt` covers every other file in this variant folder. All PNG exports
and every ICNS/ICO frame passed structural, transparency and pixel-round-trip
checks. Native desktop rendering and Xcode compilation were not tested here.

```sh
# Linux
sha256sum -c SHA256SUMS.txt
# macOS
shasum -a 256 -c SHA256SUMS.txt
```
