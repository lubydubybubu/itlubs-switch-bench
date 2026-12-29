#!/bin/sh
# Rebuild CAD outputs and render the three views into renders/.
# needs: python3 with cadquery + pillow, blender (4.x, Cycles CPU)
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
rm -rf out/parts out/section; rm -f out/stl/*.stl out/step/*.step
$PY rig.py
mkdir -p renders
for v in assembly exploded closeup; do
  blender -b -P render.py -- "$v" "$PWD/renders/$v.png" "$PWD/out/labels_$v.json" > "out/blender_$v.log" 2>&1
done
$PY label.py renders/assembly.png out/labels_assembly.json "Switch bench - assembly (home pose, wobble spring engaged at 0 deg)"
$PY label.py renders/exploded.png out/labels_exploded.json "Switch bench - exploded pusher / socket stack"
$PY label.py renders/closeup.png out/labels_closeup.json "Section x-z: socket (card from below), Hall sensor, magnet (rest), stub, pusher" "Z: plate top 0 | PCB top -5.0 | die -4.45 | magnet bottom +1.55 rest, -2.45 bottom-out (2.0 to die) | stub top 14.8 | ball 16.2"
