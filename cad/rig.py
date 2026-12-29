#!/usr/bin/env python3
"""Parametric model of the Hall switch bench (DESIGN.md 6), CadQuery.

Made parts (machined / printed / PCB outline) are real models; bought parts are
simplified dimensioned placeholders (names start with "buy_").

usage:
  python3 rig.py                 # out/: assembly STEP, printable STL, machined STEP, per-part STL for renders
  python3 rig.py --check         # geometry checks only (CI): clearances, alignment with params
"""
import argparse
import json
import math
import os
import sys

import cadquery as cq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from params import *  # noqa: E402,F403

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")

W = cq.Workplane


def box(x0, x1, y0, y1, z0, z1):
    return W("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def cyl_z(d, z0, z1, x=0.0, y=0.0):
    return W("XY").circle(d / 2).extrude(z1 - z0).translate((x, y, z0))


# ------------------------------------------------------------------ made parts
def plate():
    """1.5 mm MX plate, machined aluminium, 14.00 cutout, 4x M2.5 to the socket block."""
    s = PLATE_SIZE
    p = box(-s / 2, s / 2, -s / 2, s / 2, -PLATE_T, 0)
    p = p.cut(box(-PLATE_CUTOUT / 2, PLATE_CUTOUT / 2, -PLATE_CUTOUT / 2, PLATE_CUTOUT / 2, -PLATE_T - 1, 1))
    for sx in (-1, 1):
        for sy in (-1, 1):
            p = p.cut(cyl_z(2.7, -5, 5, sx * 18, sy * 18))
    return p


def socket_block():
    """Machined block under the plate (60 x 60 on the XY stage). The 16 mm switch opening ends
    in a 3 mm ring whose underside is the card datum (card top = PCB_TOP_Z). The 22.1 mm card
    pocket is open to the bottom: the card goes in from below, onto 2 dowels pressed into the
    ring, and is clamped against the ring by 2 M2 screws from below (card thickness drops out).
    The card carrier (pogo board) closes the pocket from below. M3 screws from the top hold the
    block on the stage, so the socket comes off as one piece for a card change."""
    s = SOCKET_SIZE
    z0 = BASE_TOP_Z + XY_MICRO[2]
    z1 = SOCKET_BLOCK_TOP_Z
    h = SWITCH_POCKET / 2
    b = box(-s / 2, s / 2, -s / 2, s / 2, z0, z1)
    b = b.cut(box(-h, h, -h, h, PCB_TOP_Z, z1 + 1))                       # switch opening
    c = CARD_SIZE / 2 + 0.05
    b = b.cut(box(-c, c, -c, c, z0 - 1, PCB_TOP_Z))                       # card pocket, open below
    f = CARRIER_FLANGE / 2 + 0.05
    b = b.cut(box(-f, f, -f, f, z0 - 1, z0 + CARRIER_FLANGE_T))           # carrier counterbore
    b = b.cut(box(-4, 4, -s / 2 - 1, -f + 0.5, z0 - 1, z0 + 1.5))         # FFC groove to -Y
    for x, y in CARD_DOWELS:
        b = b.cut(cyl_z(2.0, PCB_TOP_Z - 0.1, PCB_TOP_Z + 3, x, y))
    for x, y in CARD_SCREWS:
        b = b.cut(cyl_z(1.6, PCB_TOP_Z - 0.1, PCB_TOP_Z + 3, x, y))       # M2 tapped (drawn 1.6)
    for sx in (-1, 1):
        for sy in (-1, 1):
            b = b.cut(cyl_z(2.1, z1 - 8, z1 + 1, sx * 18, sy * 18))       # plate M2.5
            b = b.cut(cyl_z(2.1, z0 - 1, z0 + 6, sx * 13.5, sy * 13.5))   # carrier M2.5 from below
    for x, y in STAGE_SCREWS:
        b = b.cut(cyl_z(3.4, z0 - 1, z1 + 1, x, y)).cut(cyl_z(6.0, z1 - 3.2, z1 + 1, x, y))
    for x, y in INDEX_POSTS:
        b = b.cut(cyl_z(2.5, z1 - 6, z1 + 1, x, y))                       # M3 tapped for the index posts
    return b


def card_carrier():
    """Card carrier from below: flange in the counterbore (2x M2.5), boss stops 0.2 mm under the
    card, pocket for the pogo/connector board, clearance for the dowel ends and screw heads,
    FFC slot through the floor and a groove under the flange to the block groove."""
    z0 = BASE_TOP_Z + XY_MICRO[2]
    f = CARRIER_FLANGE / 2
    bz = PCB_TOP_Z - CARD_T - 0.2
    b = box(-f, f, -f, f, z0, z0 + CARRIER_FLANGE_T)
    c = CARD_SIZE / 2 - 0.1
    b = b.union(box(-c, c, -c, c, z0 + CARRIER_FLANGE_T, bz))
    b = b.cut(box(-8, 8, -8, 8, z0 + 1.5, bz + 1))                        # pogo board pocket
    for x, y in CARD_DOWELS + CARD_SCREWS:
        b = b.cut(cyl_z(4.2, z0 + 1.5, bz + 1, x, y))
    b = b.cut(box(-4, 4, -6, -2, z0 - 1, z0 + 2))                         # FFC through the floor
    b = b.cut(box(-4, 4, -f - 1, -2, z0 - 1, z0 + 1.0))                   # FFC groove under the flange
    for sx in (-1, 1):
        for sy in (-1, 1):
            b = b.cut(cyl_z(2.7, z0 - 1, z0 + CARRIER_FLANGE_T + 1, sx * 13.5, sy * 13.5))
    return b


def sensor_card():
    """Sensor card outline (2-layer PCB): TMAG5170 at the centre, 2 dowel holes, 2 M2 clamp holes."""
    c = CARD_SIZE / 2
    p = box(-c, c, -c, c, PCB_TOP_Z - CARD_T, PCB_TOP_Z)
    for x, y in CARD_DOWELS:
        p = p.cut(cyl_z(2.05, PCB_TOP_Z - 3, PCB_TOP_Z + 1, x, y))
    for x, y in CARD_SCREWS:
        p = p.cut(cyl_z(2.2, PCB_TOP_Z - 3, PCB_TOP_Z + 1, x, y))
    return p


def sensor_pkg():
    x, y, z = SENSOR_PKG
    return box(-x / 2, x / 2, -y / 2, y / 2, PCB_TOP_Z, PCB_TOP_Z + z)


def stub(fit=CROSS_FIT):
    """Printed (resin) keycap stub: MX cross slot from below, solid flat top (ball contact, no
    cone: no self-centring side force), straight d8 outer wall for the wobble spring, camera
    target = d0.3 dot at the centre + 1.5 mm twist line, engraved 0.15 mm (filled white)."""
    s = cyl_z(STUB_D, STUB_BOTTOM_Z, STUB_TOP_Z)
    a, w, _ = CROSS
    a += 2 * fit
    w += 2 * fit
    slot = box(-a / 2, a / 2, -w / 2, w / 2, STUB_BOTTOM_Z - 1, STEM_TOP_REST_Z).union(
        box(-w / 2, w / 2, -a / 2, a / 2, STUB_BOTTOM_Z - 1, STEM_TOP_REST_Z))
    s = s.cut(slot)
    s = s.cut(cyl_z(0.3, STUB_TOP_Z - 0.15, STUB_TOP_Z + 1))
    s = s.cut(box(0.6, 2.1, -0.075, 0.075, STUB_TOP_Z - 0.15, STUB_TOP_Z + 1))
    return s


def tip_holder():
    """Printed (or machined) holder under the load-cell free end: M2 stylus thread (drawn d1.6),
    2x M3 to the load cell, encoder arm socket on +X."""
    x, y, z = HOLDER
    z0 = BALL_BOTTOM_Z + BALL_D / 2 + STYLUS_L
    h = box(-x / 2, x / 2, -y / 2, y / 2, z0, z0 + z)
    h = h.cut(cyl_z(1.6, z0 - 1, z0 + 6))
    for yy in (-4.0, 4.0):
        h = h.cut(cyl_z(3.2, z0 + 4, z0 + z + 1, 0, yy))
    h = h.cut(box(x / 2 - 6, x / 2 + 1, -4.1, 4.1, z0 + 3, z0 + 9.2))   # arm socket 8.2 x 6.2
    h = h.cut(cyl_z(2.6, z0 + 1, z0 + 11, x / 2 - 3, 0))                   # M3 clamp screw through the arm
    return h, z0


def enc_arm(holder_z0):
    """Aluminium flat arm 8 x 6 from the tip holder to the AS5311 head (>= 40 mm from the switch)."""
    x0 = HOLDER[0] / 2 - 5.5
    a = box(x0, ENC_ARM_X, -4.0, 4.0, holder_z0 + 3.1, holder_z0 + 9.1)
    a = a.union(box(ENC_ARM_X - 6, ENC_ARM_X, -10, 10, holder_z0 - 4, holder_z0 + 9.1))  # head plate
    return a


def carriage_bracket():
    """Machined L bracket: stage carriage -> extension rod (clamp bore)."""
    zb = 150.0
    b = box(-17, 17, ROD_Y - 8, 34, zb, zb + 8)
    b = b.union(box(-17, 17, 28, 34, zb, zb + 30))     # bolted to the carriage front face (y = 34)
    b = b.cut(cyl_z(ROD_D, zb - 1, zb + 9, 0, ROD_Y))
    return b, zb


def strip_bracket(holder_z0):
    """Aluminium flat bars from the column to the AS5311 strip (vertical) at x = ENC_ARM_X + head + gap."""
    xs = ENC_ARM_X + 1.6 + 1.1 + ENC_GAP + 1.5         # strip face + strip thickness
    v = box(xs, xs + 4, -10, 10, holder_z0 - 25, 140)
    h = box(xs, xs + 4, -10, COLUMN_Y[0] + 5, 130, 140)
    h2 = box(20, xs + 4, COLUMN_Y[0], COLUMN_Y[0] + 10, 130, 140)
    return v.union(h).union(h2), xs


def camera_mount():
    """Printed: clamp ring for a d33 USB microscope."""
    return W("XY").circle(21).circle(16.6).extrude(14)


def index_plate():
    """Aluminium index plate on 4 posts: d32 opening, 12 index holes (30 deg) for the spring clamp
    pin, access holes over the stage screws, post screw holes."""
    s = SOCKET_SIZE
    p = box(-s / 2, s / 2, -s / 2, s / 2, INDEX_Z[0], INDEX_Z[1]).cut(cyl_z(INDEX_ID, INDEX_Z[0] - 1, INDEX_Z[1] + 1))
    for x, y in index_pin_xy():
        p = p.cut(cyl_z(2.05, INDEX_Z[0] - 1, INDEX_Z[1] + 1, x, y))
    for x, y in STAGE_SCREWS:
        p = p.cut(cyl_z(7.0, INDEX_Z[0] - 1, INDEX_Z[1] + 1, x, y))
    for x, y in INDEX_POSTS:
        p = p.cut(cyl_z(3.4, INDEX_Z[0] - 1, INDEX_Z[1] + 1, x, y))
    p = p.cut(cyl_z(2.5, INDEX_Z[1] - 5, INDEX_Z[1] + 1, *REF_POST_XY))
    return p


def index_posts():
    z1 = SOCKET_BLOCK_TOP_Z
    out = None
    for x, y in INDEX_POSTS:
        c = cyl_z(6.0, z1, INDEX_Z[0], x, y)
        out = c if out is None else out.union(c)
    return out


# spring clamp local frame: u = radial (push direction is -u), t = tangent; the wire runs along t
CLAMP_U = (-3.0, 8.0)
CLAMP_T = (SPRING_L, SPRING_L + 6.0)
PIN_UT = (5.0, SPRING_L + 3.0)


def index_pin_xy():
    r = math.hypot(*PIN_UT)
    a0 = math.atan2(PIN_UT[1], PIN_UT[0])
    n = int(round(360 / INDEX_STEP_DEG))
    return [(r * math.cos(a0 + math.radians(k * INDEX_STEP_DEG)), r * math.sin(a0 + math.radians(k * INDEX_STEP_DEG))) for k in range(n)]


def spring_set(angle_deg=0.0, offset=0.0):
    """Wobble spring at one index angle. offset = 0: clamp slid in to the pin stop, wire deflected
    by SPRING_PRELOAD minus the stub motion (drawn as the chord), tip ball tangent to the stub
    wall; offset > SPRING_PRELOAD: slid out, wire straight and free. Returns clamp, wire, ball."""
    rc = STUB_D / 2 + TIP_BALL_D / 2                      # ball centre radius in contact
    u_root = rc - SPRING_PRELOAD + offset
    u_tip = rc if offset < SPRING_PRELOAD else u_root
    clamp = box(CLAMP_U[0] + offset, CLAMP_U[1] + offset, CLAMP_T[0], CLAMP_T[1], INDEX_Z[1], CLAMP_TOP_Z)
    clamp = clamp.cut(box(-1.5 + offset, PIN_UT[0] + 1.0 + offset, PIN_UT[1] - 1.05, PIN_UT[1] + 1.05, INDEX_Z[1] - 1, CLAMP_TOP_Z + 1))
    p0 = cq.Vector(u_root, SPRING_L, SPRING_Z)
    p1 = cq.Vector(u_tip, 0.0, SPRING_Z)
    d = p1 - p0
    wire = W(cq.Plane(origin=p0, xDir=cq.Vector(0, 0, 1).cross(d.normalized()) if abs(d.normalized().z) < 0.99 else cq.Vector(1, 0, 0), normal=d.normalized())).circle(SPRING_D / 2).extrude(d.Length)
    ball = W("XY").sphere(TIP_BALL_D / 2).translate((u_tip, 0, SPRING_Z))
    pin = cyl_z(2.0, INDEX_Z[0], INDEX_Z[1] + 2.0, *PIN_UT)              # one loose index pin
    rot = lambda sh: sh.rotate((0, 0, 0), (0, 0, 1), angle_deg)
    return rot(clamp), rot(wire), rot(ball), rot(pin)


def ref_bridge():
    """Fixed reference: post on the index plate at REF_POST_XY + flat bar to REF_R at 45 deg, top
    face at stub-top height (same focus), engraved cross. Removes camera/mount drift and carries
    the scale check (DESIGN 5.2)."""
    x, y = REF_POST_XY
    post = cyl_z(4.0, INDEX_Z[1], STUB_TOP_Z, x, y)
    ang = math.degrees(math.atan2(y, x))
    L = math.hypot(x, y)
    bar = box(REF_R - 1.0, L, -1.25, 1.25, STUB_TOP_Z - 0.7, STUB_TOP_Z).rotate((0, 0, 0), (0, 0, 1), ang)
    return post.union(bar)


def base_plate():
    x0, x1, y0, y1, t = BASE
    b = box(x0, x1, y0, y1, BASE_TOP_Z - t, BASE_TOP_Z)
    for x, y in ((x0 + 10, y0 + 10), (x1 - 10, y0 + 10), (x0 + 10, y1 - 10), (x1 - 10, y1 - 10)):
        b = b.cut(cyl_z(5.5, BASE_TOP_Z - t - 1, BASE_TOP_Z + 1, x, y))
    return b


# ------------------------------------------------------------------ bought placeholders
def buy_switch():
    """MX-style Hall switch placeholder: housings, stem with cross, magnet (separate)."""
    top = box(-7.8, 7.8, -7.8, 7.8, 0, HOUSING_TOP_Z).cut(box(-3.5, 3.5, -3.5, 3.5, 1, HOUSING_TOP_Z + 1))
    bot = box(-6.95, 6.95, -6.95, 6.95, HOUSING_BOTTOM_Z, -PLATE_T).union(box(-6.95, 6.95, -6.95, 6.95, -PLATE_T, 0))
    # stem passage open through both housings (bottom floor 0.6 mm stays as the bottom-out stop)
    housing = top.union(bot).cut(box(-3.5, 3.5, -3.5, 3.5, HOUSING_BOTTOM_Z + 0.6, HOUSING_TOP_Z + 1))
    stem = box(-3.2, 3.2, -3.2, 3.2, MAGNET_BOTTOM_REST_Z - 0.4, STEM_TOP_REST_Z - CROSS[2])
    a, w, h = CROSS
    stem = stem.union(box(-a / 2, a / 2, -w / 2, w / 2, STEM_TOP_REST_Z - h, STEM_TOP_REST_Z))
    stem = stem.union(box(-w / 2, w / 2, -a / 2, a / 2, STEM_TOP_REST_Z - h, STEM_TOP_REST_Z))
    stem = stem.cut(cyl_z(MAGNET_D, MAGNET_BOTTOM_REST_Z - 0.5, MAGNET_BOTTOM_REST_Z + MAGNET_H))
    return housing, stem


def buy_magnet():
    return cyl_z(MAGNET_D, MAGNET_BOTTOM_REST_Z, MAGNET_BOTTOM_REST_Z + MAGNET_H)


def buy_stylus():
    zc = BALL_BOTTOM_Z + BALL_D / 2
    ball = W("XY").sphere(BALL_D / 2).translate((0, 0, zc))
    shank = cyl_z(1.0, zc, zc + STYLUS_L).union(cyl_z(3.0, zc + STYLUS_L - 4, zc + STYLUS_L))
    return ball, shank


def buy_loadcell(z0):
    x, y, z = LOADCELL
    lc = box(-x / 2, x / 2, -8, -8 + y, z0, z0 + z)
    lc = lc.cut(box(-x / 2 - 1, x / 2 + 1, 10, 22, z0 + 2.5, z0 + z - 2.5))   # parallelogram window
    return lc


def buy_xy_micro():
    x, y, z = XY_MICRO
    s = box(-x / 2, x / 2, -y / 2, y / 2, BASE_TOP_Z, BASE_TOP_Z + z)
    s = s.union(cyl_z(9.5, 0, 40).rotate((0, 0, 0), (0, 1, 0), -90).translate((-x / 2, 0, BASE_TOP_Z + 10)))
    s = s.union(cyl_z(9.5, 0, 40).rotate((0, 0, 0), (1, 0, 0), 90).translate((0, -y / 2, BASE_TOP_Z + 18)))
    return s


def buy_column():
    return box(-20, 20, COLUMN_Y[0], COLUMN_Y[1], BASE_TOP_Z, COLUMN_TOP_Z)


def buy_stage():
    body = box(-20, 20, 40, COLUMN_Y[0], STAGE_Z[0], STAGE_Z[1])
    carriage = box(-17, 17, 34, 40, 150, 185)
    mx, my, mz = MOTOR_NEMA11
    motor = box(-mx / 2, mx / 2, 50.5 - my / 2, 50.5 + my / 2, STAGE_Z[1], STAGE_Z[1] + mz)
    return body, carriage, motor


def buy_encoder(holder_z0, xs):
    head = box(ENC_ARM_X, ENC_ARM_X + 1.6, -10, 10, holder_z0 - 4, holder_z0 + 9.1)
    chip = box(ENC_ARM_X + 1.6, ENC_ARM_X + 2.7, -2.5, 2.5, holder_z0 - 1, holder_z0 + 4)
    strip = box(xs - 1.5, xs, -5, 5, holder_z0 - 25, 120)
    return head.union(chip), strip


def cam_dir():
    """Unit vector from the stub top towards the camera (front, CAM_TILT_DEG from vertical, tilt
    in the Y-Z plane: image X = bench X has no height term, image Y gets the Bz height correction)."""
    t = math.radians(CAM_TILT_DEG)
    return (0.0, -math.sin(t), math.cos(t))


def aim(shape, d, at):
    """Rotate a shape built along +Z onto direction d, then move its origin to `at`."""
    ax = (-d[1], d[0], 0.0)                      # Z x d
    ang = math.degrees(math.acos(d[2]))
    if ang > 1e-9:
        shape = shape.rotate((0, 0, 0), ax, ang)
    return shape.translate(at)


def buy_camera():
    d = cam_dir()
    cam = cyl_z(33, 0, 100).union(cyl_z(20, -12, 0))      # body d33 x 100 + lens nose d20 x 12
    start = tuple(STUB_TOP_Z * (i == 2) + (CAM_DIST + 12) * d[i] for i in range(3))
    return aim(cam, d, start), d, start


def buy_mcu():
    return box(-150, -80, -10, 72.5, BASE_TOP_Z, BASE_TOP_Z + 15)     # NUCLEO-64 + carrier (70 x 82.5)


# ------------------------------------------------------------------ assembly
COL = {
    "made_metal": (0.72, 0.74, 0.78), "plate": (0.45, 0.47, 0.52), "made_print": (0.95, 0.55, 0.15), "pcb": (0.1, 0.45, 0.2),
    "switch": (0.25, 0.25, 0.3), "stem": (0.9, 0.2, 0.2), "magnet": (0.2, 0.3, 0.85),
    "buy": (0.35, 0.4, 0.5), "ruby": (0.85, 0.05, 0.15), "sensor": (0.1, 0.1, 0.1),
    "motor": (0.15, 0.15, 0.15), "strip": (0.2, 0.2, 0.6), "cam": (0.9, 0.9, 0.92), "stub": (0.95, 0.85, 0.3),
    "spring": (0.8, 0.5, 0.25),
}


PUSH_GROUP = ["buy_ruby_ball", "buy_stylus_shank", "made_tip_holder", "made_enc_arm", "buy_as5311_head",
              "buy_loadcell_500g", "made_rod_block", "buy_ext_rod_d8", "made_carriage_bracket", "buy_stage_carriage"]
STEM_GROUP = ["buy_switch_stem", "buy_magnet_d3x2", "made_stub"]
SPRING_GROUP = ["made_spring_clamp", "buy_spring_wire", "buy_tip_ball_d1", "buy_index_pin"]
# parts of one bought item drawn as overlapping solids
SAME_ITEM = {frozenset(("buy_ruby_ball", "buy_stylus_shank")), frozenset(("buy_spring_wire", "buy_tip_ball_d1"))}


def build(spring_angle=0.0):
    parts = {}  # name -> (shape, colour key, kind, explode dz)
    housing, stem = buy_switch()
    holder, hz0 = tip_holder()
    lc_z0 = hz0 + HOLDER[2]
    bracket, zb = carriage_bracket()
    sb, xs = strip_bracket(hz0)
    ball, shank = buy_stylus()
    enc_head, strip = buy_encoder(hz0, xs)
    st_body, st_car, motor = buy_stage()
    cam, _cam_d, cam_start = buy_camera()
    rod = cyl_z(ROD_D, lc_z0 + LOADCELL[2], zb + 8, 0, ROD_Y)
    rod_block = box(-6, 6, ROD_Y - 6, ROD_Y + 6, lc_z0 + LOADCELL[2], lc_z0 + LOADCELL[2] + 6).cut(
        cyl_z(ROD_D, lc_z0 + LOADCELL[2] - 1, lc_z0 + LOADCELL[2] + 7, 0, ROD_Y))
    d = cam_dir()
    ring_at = tuple(cam_start[i] + 30 * d[i] for i in range(3))
    cmount = aim(camera_mount(), d, ring_at)
    oh = (d[0] / math.hypot(d[0], d[1]), d[1] / math.hypot(d[0], d[1]))   # outward, horizontal
    post_xy = (ring_at[0] + 30 * oh[0], ring_at[1] + 30 * oh[1])
    cpost = cyl_z(12, BASE_TOP_Z, ring_at[2] + 5, *post_xy)
    bar = box(0, 7, -5, 5, -5, 5).rotate((0, 0, 0), (0, 0, 1), math.degrees(math.atan2(-oh[1], -oh[0])))
    cpost = cpost.union(bar.translate((post_xy[0], post_xy[1], ring_at[2])))
    clamp, wire, tball, pin = spring_set(spring_angle)

    P = parts
    P["made_base_plate"] = (base_plate(), "made_metal", "machined", -110)
    P["made_socket_block"] = (socket_block(), "made_metal", "machined", -30)
    P["made_card_carrier"] = (card_carrier(), "made_metal", "machined", -62)
    P["made_plate_1p5"] = (plate(), "plate", "machined", 0)
    P["made_sensor_card"] = (sensor_card(), "pcb", "pcb", -46)
    P["buy_sensor_tmag5170"] = (sensor_pkg(), "sensor", "buy", -46)
    P["buy_switch_housing"] = (housing, "switch", "buy", 12)
    P["buy_switch_stem"] = (stem, "stem", "buy", 22)
    P["buy_magnet_d3x2"] = (buy_magnet(), "magnet", "buy", 10)
    P["made_stub"] = (stub(), "stub", "printed", 40)
    P["made_index_plate"] = (index_plate(), "made_metal", "machined", 0)
    P["made_index_posts"] = (index_posts(), "made_metal", "machined", 0)
    P["made_ref_bridge"] = (ref_bridge(), "made_metal", "machined", 0)
    P["made_spring_clamp"] = (clamp, "made_print", "printed", 0)
    P["buy_spring_wire"] = (wire, "spring", "buy", 0)
    P["buy_tip_ball_d1"] = (tball, "ruby", "buy", 0)
    P["buy_index_pin"] = (pin, "made_metal", "buy", 0)
    P["buy_ruby_ball"] = (ball, "ruby", "buy", 60)
    P["buy_stylus_shank"] = (shank, "buy", "buy", 60)
    P["made_tip_holder"] = (holder, "made_print", "printed", 75)
    P["made_enc_arm"] = (enc_arm(hz0), "made_metal", "machined", 75)
    P["buy_as5311_head"] = (enc_head, "pcb", "buy", 75)
    P["buy_as5311_strip"] = (strip, "strip", "buy", 0)
    P["made_strip_bracket"] = (sb, "made_metal", "machined", 0)
    P["buy_loadcell_500g"] = (buy_loadcell(lc_z0), "buy", "buy", 90)
    P["made_rod_block"] = (rod_block, "made_print", "printed", 100)
    P["buy_ext_rod_d8"] = (rod, "made_metal", "buy", 110)
    P["made_carriage_bracket"] = (bracket, "made_metal", "machined", 120)
    P["buy_stage_body"] = (st_body, "buy", "buy", 120)
    P["buy_stage_carriage"] = (st_car, "buy", "buy", 120)
    P["buy_motor_nema11"] = (motor, "motor", "buy", 140)
    P["buy_column_2040"] = (buy_column(), "made_metal", "buy", 0)
    P["buy_xy_micrometer"] = (buy_xy_micro(), "buy", "buy", -95)
    P["buy_usb_microscope"] = (cam, "cam", "buy", 0)
    P["made_camera_mount"] = (cmount.union(cpost), "made_print", "printed", 0)
    P["buy_mcu_nucleo"] = (buy_mcu(), "pcb", "buy", 0)
    meta = {"holder_z0": hz0, "loadcell_z0": lc_z0, "strip_x": xs, "cam_start": cam_start}
    return parts, meta


def posed(parts, push=0.0, travel=0.0, spring=None):
    """Parts in one pose. push: pusher moved down from home (negative = raised). travel: stem
    group pressed down. spring: None (removed) or (angle_deg, offset)."""
    out = {}
    for n, v in parts.items():
        if n in SPRING_GROUP:
            continue
        sh = v[0]
        if n in PUSH_GROUP and push:
            sh = sh.translate((0, 0, -push))
        if n in STEM_GROUP and travel:
            sh = sh.translate((0, 0, -travel))
        out[n] = sh
    if spring is not None:
        for n, sh in zip(SPRING_GROUP, spring_set(*spring)):
            out[n] = sh
    return out


def pose_list():
    """Poses for the interference check: home, contact, press transitions, bottom-out, wobble at
    every index angle (pusher raised), spring slide-in transitions, retract."""
    P = [("home", 0.0, 0.0, None), ("contact", HOME_CLEAR, 0.0, None)]
    for t in (0.5, 1.0, 2.0, 3.0, 3.5):
        P.append((f"press {t:.1f} mm", HOME_CLEAR + t, t, None))
    P.append(("bottom-out", HOME_CLEAR + TRAVEL, TRAVEL, None))
    P.append(("retract", -Z_RETRACT_WOBBLE, 0.0, None))
    n = int(round(360 / INDEX_STEP_DEG))
    for k in range(n):
        a = k * INDEX_STEP_DEG
        P.append((f"wobble {a:.0f} deg", -Z_RETRACT_WOBBLE, 0.0, (a, 0.0)))
    for a in (0.0, 90.0, 180.0, 270.0):
        for off in (SPRING_PRELOAD + 0.5, SPRING_PRELOAD + 3.0):
            P.append((f"spring slide {a:.0f} deg +{off:.1f}", -Z_RETRACT_WOBBLE, 0.0, (a, off)))
    P.append(("wobble, pusher at home (spring parked out)", 0.0, 0.0, (0.0, SPRING_PRELOAD + 3.0)))
    P.append(("display: home, spring engaged at 0 deg", 0.0, 0.0, (0.0, 0.0)))
    return P


def interference(shapes, tol=0.05):
    """All-pairs overlap with a bounding-box prefilter. Returns [(a, b, volume)]."""
    names = list(shapes)
    bbs = {n: shapes[n].val().BoundingBox() for n in names}
    hits = []
    for i, a in enumerate(names):
        A = bbs[a]
        for b in names[i + 1:]:
            if frozenset((a, b)) in SAME_ITEM:
                continue
            B = bbs[b]
            if A.xmin >= B.xmax or B.xmin >= A.xmax or A.ymin >= B.ymax or B.ymin >= A.ymax or A.zmin >= B.zmax or B.zmin >= A.zmax:
                continue
            v = shapes[a].intersect(shapes[b]).val().Volume()
            if v > tol:
                hits.append((a, b, v))
    return hits


def sight_line(shapes, d_ray=3.0):
    """Camera line of sight: a d3 cylinder from 0.3 mm above the stub-top target to the camera
    nose must not touch any part (the camera and its mount excluded)."""
    d = cam_dir()
    p0 = cq.Vector(0, 0, STUB_TOP_Z + 1.0)          # start disc is tilted: its low edge stays above the stub
    ray = W(cq.Plane(origin=p0, xDir=cq.Vector(1, 0, 0), normal=cq.Vector(*d))).circle(d_ray / 2).extrude(CAM_DIST - 1.0)
    hits = []
    for n, sh in shapes.items():
        if n in ("buy_usb_microscope", "made_camera_mount"):
            continue
        v = sh.intersect(ray).val().Volume()
        if v > 1e-3:
            hits.append((n, v))
    return hits


EXPLODE_DX = {"buy_magnet_d3x2": 22.0}

SECTION = ["made_socket_block", "made_card_carrier", "made_plate_1p5", "made_sensor_card", "buy_sensor_tmag5170",
           "buy_switch_housing", "buy_switch_stem", "buy_magnet_d3x2", "made_stub", "buy_ruby_ball",
           "buy_stylus_shank", "made_tip_holder", "buy_xy_micrometer", "buy_loadcell_500g",
           "made_index_plate", "made_ref_bridge"]


def checks(parts, meta, poses=True):
    """Geometry checks that keep the CAD consistent with DESIGN.md / sim."""
    fails = []
    def bb(n):
        return parts[n][0].val().BoundingBox()
    die_to_mag_bottom_rest = MAGNET_BOTTOM_REST_Z - SENSOR_DIE_Z
    if abs(die_to_mag_bottom_rest - (GAP_BOTTOM + TRAVEL)) > 1e-6:
        fails.append("magnet rest gap != sim gap + travel")
    if abs(bb("made_sensor_card").zmax - PCB_TOP_Z) > 1e-6:
        fails.append("card top not at PCB_TOP_Z")
    if abs(bb("made_plate_1p5").zmax) > 1e-6 or abs(bb("made_plate_1p5").zlen - PLATE_T) > 1e-6:
        fails.append("plate top/thickness")
    blk = parts["made_socket_block"][0]
    # the card top bears on the datum ring (underside of the block at PCB_TOP_Z)
    c = CARD_SIZE / 2
    ring_probe = box(-c + 0.5, c - 0.5, -c + 0.5, c - 0.5, PCB_TOP_Z, PCB_TOP_Z + 0.2).cut(
        box(-SWITCH_POCKET / 2, SWITCH_POCKET / 2, -SWITCH_POCKET / 2, SWITCH_POCKET / 2, PCB_TOP_Z - 1, PCB_TOP_Z + 1))
    if blk.intersect(ring_probe).val().Volume() < 0.5 * ring_probe.val().Volume():
        fails.append("datum ring above the card missing")
    # card insertable from below: nothing of the block inside the card footprint below the datum
    sweep = box(-c, c, -c, c, BASE_TOP_Z + XY_MICRO[2] - 5, PCB_TOP_Z - 0.01)
    if blk.intersect(sweep).val().Volume() > 1e-3:
        fails.append("card cannot be inserted from below (block material in the card path)")
    # card clamp screws and dowels land in the ring, inside the card, outside the switch opening
    for x, y in CARD_SCREWS + CARD_DOWELS:
        if not (SWITCH_POCKET / 2 + 0.6 < max(abs(x), abs(y)) and max(abs(x), abs(y)) + 1.1 < c):
            fails.append(f"card screw/dowel at ({x}, {y}) not in the datum ring")
    # pusher coaxial with the switch, ball above the stub by HOME_CLEAR
    ball = bb("buy_ruby_ball")
    if abs(ball.center.x) > 1e-6 or abs(ball.center.y) > 1e-6:
        fails.append("ball not on the switch axis")
    if abs(ball.zmin - (STUB_TOP_Z + HOME_CLEAR)) > 1e-3:
        fails.append("ball home clearance")
    if MAGNET_BOTTOM_REST_Z - TRAVEL <= PCB_TOP_Z + SENSOR_PKG[2]:
        fails.append("magnet hits sensor at bottom-out")
    if STUB_BOTTOM_Z - TRAVEL <= HOUSING_TOP_Z:
        fails.append("stub hits housing at bottom-out")
    # magnetic keep-out (DESIGN 3.7): motor >= 100 mm, encoder head >= 40 mm, nothing magnetic
    # in the wobble set (spring phosphor bronze, ruby, aluminium, printed clamp)
    b = bb("buy_motor_nema11")
    dx = max(b.xmin, -b.xmax, 0); dy = max(b.ymin, -b.ymax, 0); dz = max(b.zmin - SENSOR_DIE_Z, SENSOR_DIE_Z - b.zmax, 0)
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dist < 100:
        fails.append(f"Z motor only {dist:.0f} mm from the sensor")
    if bb("buy_as5311_head").xmin < 40:
        fails.append("encoder head closer than 40 mm")
    report = {"poses": 0, "pairs": 0}
    if poses:
        for name, push, travel, spring in pose_list():
            sh = posed(parts, push, travel, spring)
            for a, b2, v in interference(sh):
                ok = False
                if {a, b2} == {"buy_ruby_ball", "made_stub"} and push >= HOME_CLEAR:
                    ok = v < 0.05
                if not ok:
                    fails.append(f"[{name}] overlap {a} / {b2}: {v:.2f} mm3")
            if spring is not None and spring[1] == 0.0:
                # tip ball must touch the stub wall (tangent), no gap
                gap = math.hypot(*sh["buy_tip_ball_d1"].val().BoundingBox().center.toTuple()[:2]) - (STUB_D / 2 + TIP_BALL_D / 2)
                if abs(gap) > 1e-3:
                    fails.append(f"[{name}] spring tip not on the stub wall ({gap:+.3f} mm)")
            if name.startswith("wobble") and "home" not in name:
                for n, v in sight_line(sh):
                    fails.append(f"[{name}] camera line of sight blocked by {n} ({v:.2f} mm3)")
            if name == "wobble, pusher at home (spring parked out)":
                if not sight_line(sh):
                    fails.append("pusher at home should block the view (retract check is not testing anything)")
            report["poses"] += 1
    meta["check_report"] = report
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    parts, meta = build()
    fails = checks(parts, meta)
    summary = {
        "sensor_die_z": SENSOR_DIE_Z, "magnet_bottom_rest_z": MAGNET_BOTTOM_REST_Z,
        "gap_bottom_out": MAGNET_BOTTOM_REST_Z - TRAVEL - SENSOR_DIE_Z,
        "stub_top_z": STUB_TOP_Z, "stub_top_to_magnet_centre": STUB_TOP_Z - (MAGNET_BOTTOM_REST_Z + MAGNET_H / 2),
        "ball_bottom_z": BALL_BOTTOM_Z, "encoder_head_x": ENC_ARM_X,
        "spring_k_N_per_mm_calc": 3 * 110e3 * math.pi * SPRING_D ** 4 / 64 / SPRING_L ** 3,
        "poses_checked": meta.get("check_report", {}).get("poses"),
    }
    print(json.dumps(summary, indent=1))
    if fails:
        print("FAIL:\n  " + "\n  ".join(fails))
        sys.exit(1)
    print("checks OK")
    if args.check:
        return
    os.makedirs(os.path.join(OUT, "parts"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "stl"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "step"), exist_ok=True)
    assy = cq.Assembly(name="switch_bench")
    render = {}
    for n, (shape, ck, kind, dz) in parts.items():
        assy.add(shape, name=n, color=cq.Color(*COL[ck]))
        p = os.path.join(OUT, "parts", n + ".stl")
        cq.exporters.export(shape, p, tolerance=0.02, angularTolerance=0.15)
        render[n] = {"color": COL[ck], "kind": kind, "explode_dz": dz, "explode_dx": EXPLODE_DX.get(n, 0)}
        if kind == "printed":
            cq.exporters.export(shape, os.path.join(OUT, "stl", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
        if n == "made_stub":
            for fit in COUPON_FITS:
                tag = f"{fit:+.2f}".replace("+", "p").replace("-", "m").replace(".", "")
                cq.exporters.export(stub(fit), os.path.join(OUT, "stl", f"made_stub_coupon_fit_{tag}.stl"), tolerance=0.01, angularTolerance=0.1)
        if kind in ("machined", "pcb"):
            cq.exporters.export(shape, os.path.join(OUT, "step", n + ".step"))
    assy.export(os.path.join(OUT, "switch_bench_assembly.step"))
    # section (y > 0 half) of the switch / socket / pusher stack for the close-up render
    os.makedirs(os.path.join(OUT, "section"), exist_ok=True)
    half = box(-80, 80, 0, 80, -60, 80)   # keep the back half; the camera looks from -Y
    for n in SECTION:
        cut = parts[n][0].intersect(half)
        if cut.val().Volume() > 1e-6:
            cq.exporters.export(cut, os.path.join(OUT, "section", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
    with open(os.path.join(OUT, "parts", "render.json"), "w") as f:
        json.dump(render, f, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
