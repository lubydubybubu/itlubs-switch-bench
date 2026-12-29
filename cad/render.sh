#!/bin/sh
# Rebuild CAD outputs and render the three views into renders/.
# needs: python3 with cadquery + pillow, blender (4.x, Cycles CPU)
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
rm -rf out/parts out/section out/stl out/step
$PY rig.py
mkdir -p renders
for v in assembly exploded closeup; do
  blender -b -P render.py -- "$v" "$PWD/renders/$v.png" "$PWD/out/labels_$v.json" > "out/blender_$v.log" 2>&1
done
$PY label.py renders/assembly.png out/labels_assembly.json "Switch bench phase 2 - assembly (home pose, wobble spring at 0 deg; orange = FDM printed)"
$PY label.py renders/exploded.png out/labels_exploded.json "Switch bench - exploded pusher / socket stack"
$PY label.py renders/closeup.png out/labels_closeup.json "Section x-z: KS-20 socket (card from below), U1 / U2 Hall sensors, magnet (rest), stub, pusher" "Z: plate top 0 | card top -5.0 | U1 die -4.45 | U2 die -6.75 | magnet bottom +1.79 rest, -1.71 bottom-out (2.74 to U1) | stub top 14.8 | ball 16.2"
