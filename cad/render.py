"""Blender render of the switch bench (run by render.sh; needs out/ from rig.py).

blender -b -P render.py -- <view> <out.png> <labels.json>
views: assembly, exploded, closeup
"""
import json
import math
import os
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
view, png, labels_path = sys.argv[sys.argv.index("--") + 1:][:3]

LABELS = {
    "assembly": {
        "buy_motor_nema17": "Z motor NEMA17 (~245 mm away)", "made_z_top": "Z top bridge (printed PETG)",
        "buy_z_rods_d8": "2x 8 mm rods + 3x LM8UU", "buy_t8_lead_screw": "T8x2 lead screw",
        "made_z_carriage": "Z carriage (printed PA-CF)", "buy_loadcell_500g": "load cell 500 g",
        "buy_as5311_strip": "AS5311 strip on printed post", "buy_as5311_head": "AS5311 head (>=40 mm)",
        "made_index_plate": "manual angle index (30 deg, printed)", "made_z_foot": "Z foot + 608ZZ (printed PETG)",
        "made_socket_block": "socket block + 1.5 mm plate (printed)", "made_xy_slide": "XY slide, push screws (printed)",
        "made_base": "waffle base (printed PLA)",
        "made_main_board": "main board (STM32G474, >=100 mm)", "made_spring_clamp": "PhBr spring clamp",
    },
    "exploded": {
        "made_plate_1p5": "plate 1.5 mm, 14.00 cutout", "made_sensor_card": "sensor card 1.2 mm (MT9102ET top, TMAG5273 bottom)",
        "made_socket_block": "socket block", "made_card_carrier": "card carrier (from below)",
        "buy_switch_housing": "switch housing",
        "buy_magnet_d4x2": "stem magnet (fit: D4x2)", "made_stub": "stub (FDM)",
        "buy_ball_d2": "ceramic ball d2 on brass tube", "made_tip_arm": "tip arm (printed, carries AS5311 head)",
        "buy_loadcell_500g": "load cell", "made_z_carriage": "Z carriage + 3x LM8UU + T8 nut",
        "made_xy_slide": "XY slide (printed)", "made_base": "base + pedestal (printed)",
    },
    "closeup": {
        "buy_magnet_d4x2": "magnet (rest)", "buy_u1_mt9102et": "U1 MT9102ET, card top -5.0 mm",
        "buy_u2_tmag5273": "U2 TMAG5273, card bottom",
        "made_plate_1p5": "plate top = Z0", "made_stub": "stub", "buy_ball_d2": "ceramic ball d2",
        "made_sensor_card": "sensor card", "made_socket_block": "socket block",
        "made_tip_arm": "tip arm", "buy_switch_stem": "stem",
        "made_card_carrier": "card carrier (from below)", "made_index_plate": "index plate",
        "made_xy_slide": "XY slide",
    },
}

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
meta = json.load(open(os.path.join(OUT, "parts", "render.json")))


def import_stl(path):
    if hasattr(bpy.ops.wm, "stl_import"):
        try:
            bpy.ops.wm.stl_import(filepath=path)
            return bpy.context.selected_objects[0]
        except Exception:
            pass
    bpy.ops.import_mesh.stl(filepath=path)
    return bpy.context.selected_objects[0]


def material(name, rgb, rough=0.45, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m


objs = {}
src = os.path.join(OUT, "section" if view == "closeup" else "parts")
for fn in sorted(os.listdir(src)):
    if not fn.endswith(".stl"):
        continue
    n = fn[:-4]
    info = meta[n]
    if view == "exploded" and info["explode_dz"] == 0 and n not in ("made_plate_1p5", "buy_as5311_strip"):
        continue
    if view == "exploded" and n in ("buy_as5311_strip", "made_strip_post"):
        continue
    o = import_stl(os.path.join(src, fn))
    o.name = n
    metal = 0.6 if info["color"] in ([0.72, 0.74, 0.78], [0.45, 0.47, 0.52]) else 0.0
    o.data.materials.append(material(n, info["color"], 0.35 if metal else 0.5, metal))
    if view == "exploded":
        o.location.z += info["explode_dz"] * 1.1
        o.location.x += info.get("explode_dx", 0)
    objs[n] = o
    for p in o.data.polygons:
        p.use_smooth = False

# camera
cam_data = bpy.data.cameras.new("cam")
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
if view == "assembly":
    target, dist, el, az, lens = Vector((0, 50, 95)), 760, 24, -50, 50
elif view == "exploded":
    target, dist, el, az, lens = Vector((10, 20, 45)), 820, 14, -40, 50
else:
    target, dist, el, az, lens = Vector((0, 0, 5)), 150, 10, -90, 60
cam_data.lens = lens
cam_data.clip_start = 1
cam_data.clip_end = 5000
e, a = math.radians(el), math.radians(az)
cam.location = target + Vector((dist * math.cos(e) * math.cos(a), dist * math.cos(e) * math.sin(a), dist * math.sin(e)))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()

# light
world = bpy.data.worlds.new("w")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.92, 0.93, 0.95, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.55
for loc, energy in (((400, -500, 700), 2.6), ((-500, -200, 300), 0.9)):
    ld = bpy.data.lights.new("sun", "SUN")
    ld.energy = energy
    lo = bpy.data.objects.new("sun", ld)
    lo.location = loc
    lo.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(lo)

scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 96
scene.cycles.use_denoising = False   # distro Blender builds may lack OpenImageDenoise
scene.cycles.max_bounces = 4
scene.render.resolution_x = 1600
scene.render.resolution_y = 1100 if view != "closeup" else 1000
scene.render.film_transparent = False
scene.view_settings.view_transform = "Standard"
scene.render.filepath = png
bpy.ops.render.render(write_still=True)

LABEL_AT = {"closeup": {"made_plate_1p5": (18, 0, -0.75), "made_socket_block": (19, 0, -9),
                        "made_sensor_card": (9, 0, -5.6), "buy_u1_mt9102et": (0, 0, -4.45), "buy_u2_tmag5273": (0, 0, -6.75),
                        "buy_switch_housing": (-6.5, 0, 3), "made_card_carrier": (12, 0, -11),
                        "made_xy_slide": (30, 0, -15)}}
LABELS["closeup"]["buy_switch_housing"] = "switch housing"

# label anchors (pixel coords of each labelled part's bounding-box centre)
anchors = {}
W, H = scene.render.resolution_x, scene.render.resolution_y
for n, text in LABELS[view].items():
    o = objs.get(n)
    if not o:
        continue
    bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
    c = sum(bb, Vector()) / 8
    if n in LABEL_AT.get(view, {}):
        c = Vector(LABEL_AT[view][n])
    p = world_to_camera_view(scene, cam, c)
    anchors[n] = {"text": text, "x": p.x * W, "y": (1 - p.y) * H}
json.dump(anchors, open(labels_path, "w"), indent=1)
