#!/usr/bin/env bash
# Renders both boards with kicad-cli 9 (3D raytracer) into pcb/renders/:
#   <board>-top.png, <board>-bottom.png, <board>-iso.png   (1600x1200, quality high, opaque)
# and writes renders/SOURCES.txt with the sha256 of each .kicad_pcb, in `sha256sum -c` format
# (paths relative to pcb/). CI checks SOURCES.txt against the committed boards instead of
# pixel-diffing the images: a board change without a fresh render fails the pcb job.
# PNGs are shrunk with pngquant/optipng when installed, else with Pillow (256-colour palette).
#
#   cd pcb && ./render.sh     # always all boards, so SOURCES.txt never vouches for a stale render
set -euo pipefail
cd "$(dirname "$0")"

BOARDS=(sensor-card main-board)
W=1600 H=1200
OUT=renders
mkdir -p "$OUT"

shrink() {
  local f=$1
  if command -v pngquant >/dev/null; then
    pngquant --force --skip-if-larger --quality 70-95 --output "$f" -- "$f" || true
  elif python3 -c 'import PIL' 2>/dev/null; then
    python3 - "$f" <<'PY'
import sys
from PIL import Image
p = sys.argv[1]
Image.open(p).convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT,
    dither=Image.Dither.FLOYDSTEINBERG).save(p, optimize=True)
PY
  fi
  if command -v optipng >/dev/null; then optipng -quiet -o2 "$f"; fi
}

render() { # board view args...
  local b=$1 v=$2; shift 2
  local f="$OUT/$b-$v.png"
  kicad-cli pcb render -o "$f" -w $W -h $H --background opaque --quality high "$@" "$b/$b.kicad_pcb" >/dev/null
  shrink "$f"
  echo "$f $(du -h "$f" | cut -f1)"
}

for b in "${BOARDS[@]}"; do
  [ -f "$b/$b.kicad_pcb" ] || { echo "no board $b/$b.kicad_pcb" >&2; exit 1; }
  render "$b" top    --side top
  render "$b" bottom --side bottom
  render "$b" iso    --side top --rotate "-45,0,45" --perspective
done

for b in "${BOARDS[@]}"; do sha256sum "$b/$b.kicad_pcb"; done > "$OUT/SOURCES.txt"
