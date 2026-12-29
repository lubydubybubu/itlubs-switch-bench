#!/usr/bin/env python3
"""Parametric model of the Hall switch bench, phase 2 (DESIGN.md 6, 11), CadQuery.

Made parts are real models; bought parts are simplified dimensioned placeholders (names start
with "buy_"). Every made part has a kind:
  printed  FDM on the owner's Bambu H2D (PRINT table: material, orientation, layer, inserts)
  stock    bought aluminium stock, cut and hand-drilled (base plate, encoder arm, strip bars)
  pcb      KiCad board outline (pcb/)
No part needs CNC in the print-first plan; the plate and the socket block have CNC fallbacks
(DESIGN 6.5) if the coupon test misses the 12 um height target.

usage:
  python3 rig.py                 # out/: assembly STEP, STL per printed part (print orientation),
                                 # coupons, stock/pcb STEP, out/print_table.md, per-part STL for renders
  python3 rig.py --check         # geometry checks only (CI)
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
SIM_RESULTS = os.path.join(HERE, "..", "sim", "results", "results.json")

W = cq.Workplane


def box(x0, x1, y0, y1, z0, z1):
    return W("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def cyl_z(d, z0, z1, x=0.0, y=0.0):
    return W("XY").circle(d / 2).extrude(z1 - z0).translate((x, y, z0))


def bbox(shape):
    return shape.val().BoundingBox()


# ------------------------------------------------------------------ made parts
def plate(cutout=PLATE_CUTOUT):
    """1.5 mm KS-20 plate, printed (top face on the bed, 0.1 mm layers), 4x M2.5 to the socket block."""
    s = PLATE_SIZE
    p = box(-s / 2, s / 2, -s / 2, s / 2, -PLATE_T, 0)
    p = p.cut(box(-cutout / 2, cutout / 2, -cutout / 2, cutout / 2, -PLATE_T - 1, 1))
    for sx in (-1, 1):
        for sy in (-1, 1):
            p = p.cut(cyl_z(2.8, -5, 5, sx * 18, sy * 18))
    return p


def socket_block():
    """Printed block under the plate (60 x 60 on the XY stage), printed top face down: the plate
    seat is the bed side and the card datum (underside of the 3 mm ring around the 16 mm switch
    opening, Z = PCB_TOP_Z) is an upward, ironed top surface in print orientation. The card
    pocket is open to the bottom: the card goes in from below onto 2 dowels pressed into the ring
    and is clamped against the ring by 2 M2 screws into brass inserts (card thickness drops out).
    The card carrier closes the pocket from below. M3 screws from the top hold the block on the
    stage, so the socket comes off as one piece for a card change."""
    s = SOCKET_SIZE
    z0 = BASE_TOP_Z + XY_MICRO[2]
    z1 = SOCKET_BLOCK_TOP_Z
    h = SWITCH_POCKET / 2
    b = box(-s / 2, s / 2, -s / 2, s / 2, z0, z1)
    b = b.cut(box(-h, h, -h, h, PCB_TOP_Z, z1 + 1))                       # switch opening
    c = CARD_SIZE / 2 + 0.1                                               # FDM: 0.1 mm per side
    b = b.cut(box(-c, c, -c, c, z0 - 1, PCB_TOP_Z))                       # card pocket, open below
    f = CARRIER_FLANGE / 2 + 0.1
    b = b.cut(box(-f, f, -f, f, z0 - 1, z0 + CARRIER_FLANGE_T))           # carrier counterbore
    b = b.cut(box(-4, 4, -s / 2 - 1, -f + 0.5, z0 - 1, z0 + 1.5))         # cable groove to -Y
    for x, y in CARD_DOWELS:
        b = b.cut(cyl_z(1.95, PCB_TOP_Z - 0.1, PCB_TOP_Z + 3, x, y))      # d2 press fit (FDM undersize)
    for x, y in CARD_SCREWS:
        b = b.cut(cyl_z(INSERT_M2, PCB_TOP_Z - 0.1, PCB_TOP_Z + 3.0, x, y))
        # the M2 heads (d3.8) at 9.5 mm reach 0.3 mm past the 22.2 mm pocket: relief bores under the card
        b = b.cut(cyl_z(SCREW_M2[1] + 0.6, z0 - 1, PCB_TOP_Z - CARD_T, x, y))
    for sx in (-1, 1):
        for sy in (-1, 1):
            b = b.cut(cyl_z(INSERT_M25, z1 - 5, z1 + 1, sx * 18, sy * 18))       # plate M2.5 inserts
    for x, y in CARRIER_SCREWS:
        b = b.cut(cyl_z(INSERT_M25, z0 - 1, z0 + CARRIER_FLANGE_T + 4.5, x, y))  # carrier M2.5 inserts
    for x, y in STAGE_SCREWS:
        b = b.cut(cyl_z(3.4, z0 - 1, z1 + 1, x, y)).cut(cyl_z(6.2, z1 - 3.2, z1 + 1, x, y))
    for x, y in INDEX_POSTS:
        b = b.cut(cyl_z(INSERT_M3, z1 - 6, z1 + 1, x, y))                 # M3 inserts for the index plate
    return b


def socket_onepiece():
    """Coupon variant: plate and socket block printed as one part (no plate/block interface)."""
    return socket_block().union(plate())


def card_carrier():
    """Printed card carrier from below: flange in the counterbore, held by 2x M2.5 whose heads sit
    in counterbores in the flange underside (the flange bottom lies flat on the XY stage), boss
    stops 0.2 mm under the card, pocket for the card connector, U2 and the KS-20 peg tips,
    clearance for the dowel ends and the card's M2 screw heads, cable slot through the floor and a
    groove to the block groove."""
    z0 = BASE_TOP_Z + XY_MICRO[2]
    f = CARRIER_FLANGE / 2
    bz = PCB_TOP_Z - CARD_T - 0.2
    b = box(-f, f, -f, f, z0, z0 + CARRIER_FLANGE_T)
    c = CARD_SIZE / 2 - 0.15
    b = b.union(box(-c, c, -c, c, z0 + CARRIER_FLANGE_T, bz))
    b = b.cut(box(-8, 8, -8, 8, z0 + 1.5, bz + 1))                        # card connector / U2 / pegs
    for x, y in CARD_DOWELS + CARD_SCREWS:
        b = b.cut(cyl_z(4.4, z0 + 1.5, bz + 1, x, y))
    b = b.cut(box(-4, 4, -6, -2, z0 - 1, z0 + 2))                         # cable through the floor
    b = b.cut(box(-4, 4, -f - 1, -2, z0 - 1, z0 + 1.0))                   # cable groove under the flange
    rd, rh = HEAD_RECESS_M25
    for x, y in CARRIER_SCREWS:
        b = b.cut(cyl_z(2.8, z0 - 1, z0 + CARRIER_FLANGE_T + 1, x, y))
        b = b.cut(cyl_z(rd, z0 - 1, z0 + rh, x, y))                          # head counterbore
    return b


def screw(spec, x, y, z_head_bottom, length, head_down=False):
    """Socket head cap screw: head on z_head_bottom..+h (head_down: head below, shank up)."""
    d, hd, hh = spec
    if head_down:                      # inserted from below: head at the bottom, shank upwards
        return cyl_z(hd, z_head_bottom, z_head_bottom + hh, x, y).union(
            cyl_z(d, z_head_bottom + hh, z_head_bottom + hh + length, x, y))
    return cyl_z(hd, z_head_bottom, z_head_bottom + hh, x, y).union(
        cyl_z(d, z_head_bottom - length, z_head_bottom, x, y))


def fasteners():
    """Every screw of the socket stack: carrier M2.5 (from below, heads recessed in the flange),
    card M2 (from below, heads in the carrier pocket), plate M2.5 (from the top), stage M3 (from
    the top, heads in the block counterbores; their threads go into the XY stage, not modeled)."""
    z0 = BASE_TOP_Z + XY_MICRO[2]
    z1 = SOCKET_BLOCK_TOP_Z
    rd, rh = HEAD_RECESS_M25
    out = {}
    s = None
    for x, y in CARRIER_SCREWS:
        # head bottom 0.3 above the flange underside, M2.5 x 6 into the block insert
        sc = screw(SCREW_M25, x, y, z0 + rh - SCREW_M25[2], 6.0, head_down=True)
        s = sc if s is None else s.union(sc)
    out["buy_screws_carrier_m25"] = s
    s = None
    for x, y in CARD_SCREWS:
        sc = screw(SCREW_M2, x, y, PCB_TOP_Z - CARD_T - SCREW_M2[2], 4.0, head_down=True)   # M2 x 4
        s = sc if s is None else s.union(sc)
    out["buy_screws_card_m2"] = s
    s = None
    for sx in (-1, 1):
        for sy in (-1, 1):
            sc = screw(SCREW_M25, sx * 18, sy * 18, 0.0, 6.0)                 # M2.5 x 6 through the plate
            s = sc if s is None else s.union(sc)
    out["buy_screws_plate_m25"] = s
    s = None
    for x, y in STAGE_SCREWS:
        hb = z1 - 3.2 + 0.1
        sc = screw(SCREW_M3, x, y, hb, hb - z0)                              # shank down to the block bottom
        s = sc if s is None else s.union(sc)
    out["buy_screws_stage_m3"] = s
    return out


def sensor_card():
    """Sensor card outline (1.2 mm 2-layer PCB, pcb/sensor-card): U1 top centre, U2 bottom centre,
    KS-20 peg clearance holes, 2 dowel holes, 2 M2 clamp holes."""
    c = CARD_SIZE / 2
    p = box(-c, c, -c, c, PCB_TOP_Z - CARD_T, PCB_TOP_Z)
    for x, y in CARD_DOWELS:
        p = p.cut(cyl_z(2.05, PCB_TOP_Z - 3, PCB_TOP_Z + 1, x, y))
    for x, y in CARD_SCREWS:
        p = p.cut(cyl_z(2.2, PCB_TOP_Z - 3, PCB_TOP_Z + 1, x, y))
    for sx in (-1, 1):
        p = p.cut(cyl_z(PEG_HOLE_CARD, PCB_TOP_Z - 3, PCB_TOP_Z + 1, sx * PEG_X, 0))
    return p


def u1_pkg():
    x, y, z = U1_PKG
    return box(-x / 2, x / 2, -y / 2, y / 2, PCB_TOP_Z, PCB_TOP_Z + z)


def u2_pkg():
    x, y, z = U2_PKG
    zb = PCB_TOP_Z - CARD_T
    return box(-x / 2, x / 2, -y / 2, y / 2, zb - z, zb)


def stub(fit=CROSS_FIT):
    """FDM keycap stub (0.2 mm nozzle, printed top face down on smooth PEI): MX cross slot from
    below, solid flat top (ball contact, no cone: no self-centring side force), straight d8 outer
    wall for the wobble spring."""
    s = cyl_z(STUB_D, STUB_BOTTOM_Z, STUB_TOP_Z)
    a, w, _ = CROSS
    a += 2 * fit
    w += 2 * fit
    slot = box(-a / 2, a / 2, -w / 2, w / 2, STUB_BOTTOM_Z - 1, STEM_TOP_REST_Z).union(
        box(-w / 2, w / 2, -a / 2, a / 2, STUB_BOTTOM_Z - 1, STEM_TOP_REST_Z))
    return s.cut(slot)


def tip_holder():
    """Printed holder under the load-cell free end: M2 brass insert for the stylus, 2x M3 to the
    load cell, slot for the encoder arm on +X (M3 clamp screw into an insert)."""
    x, y, z = HOLDER
    z0 = BALL_BOTTOM_Z + BALL_D / 2 + STYLUS_L
    h = box(-x / 2, x / 2, -y / 2, y / 2, z0, z0 + z)
    h = h.cut(cyl_z(INSERT_M2, z0 - 1, z0 + 5))
    for yy in (-4.0, 4.0):
        h = h.cut(cyl_z(3.3, z0 + 4, z0 + z + 1, 0, yy))
    h = h.cut(box(x / 2 - 6, x / 2 + 1, -4.15, 4.15, z0 + 3, z0 + 9.25))   # arm socket 8.3 x 6.25
    h = h.cut(cyl_z(INSERT_M3, z0 + 1, z0 + 11, x / 2 - 3, 0))
    return h, z0


def enc_arm(holder_z0):
    """Aluminium flat bar 8 x 6 (stock, cut and drilled) from the tip holder to the head adapter."""
    x0 = HOLDER[0] / 2 - 5.5
    return box(x0, ENC_ARM_X - 6, -4.0, 4.0, holder_z0 + 3.1, holder_z0 + 9.1)


def head_adapter(holder_z0):
    """Printed adapter at the arm end that carries the AS5311 adapter board (2x M2 inserts)."""
    a = box(ENC_ARM_X - 6, ENC_ARM_X, -10, 10, holder_z0 - 4, holder_z0 + 9.1)
    return a.cut(box(ENC_ARM_X - 6.5, ENC_ARM_X - 2.5, -4.1, 4.1, holder_z0 + 3.05, holder_z0 + 9.15))


def carriage_bracket():
    """Printed L bracket: stage carriage -> extension rod (clamp bore, M3 inserts). It is in the
    force path but not in the position path (the encoder reads the tip against the column)."""
    zb = 150.0
    b = box(-17, 17, ROD_Y - 8, 34, zb, zb + 10)
    b = b.union(box(-17, 17, 28, 34, zb, zb + 30))     # bolted to the carriage front face (y = 34)
    b = b.cut(cyl_z(ROD_D + 0.15, zb - 1, zb + 11, 0, ROD_Y))
    return b, zb


def strip_bracket(holder_z0):
    """Aluminium flat bars (stock) from the column to the AS5311 strip (vertical)."""
    xs = ENC_ARM_X + 1.6 + 1.1 + ENC_GAP + 1.5         # strip face + strip thickness
    v = box(xs, xs + 4, -10, 10, holder_z0 - 25, 140)
    h = box(xs, xs + 4, -10, COLUMN_Y[0] + 5, 130, 140)
    h2 = box(20, xs + 4, COLUMN_Y[0], COLUMN_Y[0] + 10, 130, 140)
    return v.union(h).union(h2), xs


def index_plate():
    """Printed index plate with its 4 posts in one part (printed plate-top down, posts up):
    d32 opening, 12 index holes (30 deg) for the spring clamp pin, access holes over the stage
    screws, M3 clearance through the posts into the socket-block inserts."""
    s = SOCKET_SIZE
    z1 = SOCKET_BLOCK_TOP_Z
    p = box(-s / 2, s / 2, -s / 2, s / 2, INDEX_Z[0], INDEX_Z[1]).cut(cyl_z(INDEX_ID, INDEX_Z[0] - 1, INDEX_Z[1] + 1))
    for x, y in INDEX_POSTS:
        p = p.union(cyl_z(7.0, z1, INDEX_Z[0], x, y))
    for x, y in index_pin_xy():
        p = p.cut(cyl_z(2.1, INDEX_Z[0] - 1, INDEX_Z[1] + 1, x, y))
    for x, y in STAGE_SCREWS:
        p = p.cut(cyl_z(7.0, INDEX_Z[0] - 1, INDEX_Z[1] + 1, x, y))
    for x, y in INDEX_POSTS:
        p = p.cut(cyl_z(3.4, z1 - 1, INDEX_Z[1] + 1, x, y))
    return p


def center_plug():
    """Printed calibration plug for the 14.00 cutout (not in the assembly): 90 deg cone seat on
    the axis. Tip alignment without a camera (DESIGN 5.2): lower the ruby ball onto the cone
    with the load cell as contact sensor; the contact height is lowest when the ball is on the
    axis (45 deg cone: 1 um lateral = 1 um height), so the XY stage is set to the deepest point."""
    w = PLATE_CUTOUT - 0.15
    p = box(-w / 2, w / 2, -w / 2, w / 2, -PLATE_T - 2.0, 3.0)
    p = p.union(box(-9, 9, -9, 9, 0, 3.0))                                  # flange on the plate top
    cone = W("XY").circle(0.01).workplane(offset=2.0).circle(2.0).loft().translate((0, 0, 1.0))
    p = p.cut(cone).cut(cyl_z(4.0, 3.0, 4.0))
    return p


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
    wall; offset > SPRING_PRELOAD: slid out, wire straight and free. Returns clamp, wire, ball, pin."""
    rc = STUB_D / 2 + TIP_BALL_D / 2                      # ball centre radius in contact
    u_root = rc - SPRING_PRELOAD + offset
    u_tip = rc if offset < SPRING_PRELOAD else u_root
    clamp = box(CLAMP_U[0] + offset, CLAMP_U[1] + offset, CLAMP_T[0], CLAMP_T[1], INDEX_Z[1], CLAMP_TOP_Z)
    clamp = clamp.cut(box(-1.5 + offset, PIN_UT[0] + 1.0 + offset, PIN_UT[1] - 1.1, PIN_UT[1] + 1.1, INDEX_Z[1] - 1, CLAMP_TOP_Z + 1))
    p0 = cq.Vector(u_root, SPRING_L, SPRING_Z)
    p1 = cq.Vector(u_tip, 0.0, SPRING_Z)
    d = p1 - p0
    wire = W(cq.Plane(origin=p0, xDir=cq.Vector(0, 0, 1).cross(d.normalized()) if abs(d.normalized().z) < 0.99 else cq.Vector(1, 0, 0), normal=d.normalized())).circle(SPRING_D / 2).extrude(d.Length)
    ball = W("XY").sphere(TIP_BALL_D / 2).translate((u_tip, 0, SPRING_Z))
    pin = cyl_z(2.0, INDEX_Z[0], INDEX_Z[1] + 2.0, *PIN_UT)              # one loose index pin (brass)
    rot = lambda sh: sh.rotate((0, 0, 0), (0, 0, 1), angle_deg)
    return rot(clamp), rot(wire), rot(ball), rot(pin)


def base_plate():
    """Bought 8 mm aluminium plate, cut to size; holes drilled by hand (printed drill template)."""
    x0, x1, y0, y1, t = BASE
    b = box(x0, x1, y0, y1, BASE_TOP_Z - t, BASE_TOP_Z)
    for x, y in ((x0 + 10, y0 + 10), (x1 - 10, y0 + 10), (x0 + 10, y1 - 10), (x1 - 10, y1 - 10)):
        b = b.cut(cyl_z(5.5, BASE_TOP_Z - t - 1, BASE_TOP_Z + 1, x, y))
    return b


def main_board():
    """Main board outline (pcb/main-board, 100 x 80, turned 90 deg) on 4 printed standoffs at the
    back right of the base, >= 100 mm from the sensor (TMC2209, buck inductor, 12 V motor currents)."""
    x, y = MAIN_BOARD
    return box(102, 102 + y, 5, 5 + x, BASE_TOP_Z + 8, BASE_TOP_Z + 9.6)


# ------------------------------------------------------------------ bought placeholders
def buy_switch():
    """KS-20 placeholder: housings, stem with cross, magnet (separate), 2 locating pegs. The
    housing floor sits on the card top; a pocket in the floor clears the top-side sensor (U1)."""
    top = box(-7.7, 7.7, -7.55, 7.55, 0, HOUSING_TOP_Z).cut(box(-3.5, 3.5, -3.5, 3.5, 1, HOUSING_TOP_Z + 1))
    bot = box(-6.985, 6.985, -6.985, 6.985, HOUSING_BOTTOM_Z, 0)
    housing = top.union(bot).cut(box(-3.5, 3.5, -3.5, 3.5, HOUSING_BOTTOM_Z + 0.6, HOUSING_TOP_Z + 1))
    housing = housing.cut(cyl_z(HOUSING_RECESS[0], HOUSING_BOTTOM_Z - 0.1, HOUSING_BOTTOM_Z + HOUSING_RECESS[1]))
    for sx in (-1, 1):
        housing = housing.union(cyl_z(PEG_D - 0.1, HOUSING_BOTTOM_Z - PEG_LEN, HOUSING_BOTTOM_Z, sx * PEG_X, 0))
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
    return lc.cut(box(-x / 2 - 1, x / 2 + 1, 10, 22, z0 + 2.5, z0 + z - 2.5))   # parallelogram window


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


# ------------------------------------------------------------------ 3D printing table
# name: (material, rotation(s) into print orientation [(axis, deg)], layer mm, nozzle mm, notes)
PRINT = {
    "made_plate_1p5": ("PLA", [((1, 0, 0), 180)], 0.10, 0.4, "top face on smooth PEI; 15 layers; 4x M2.5 clearance"),
    "made_socket_block": ("PLA", [((1, 0, 0), 180)], 0.10, 0.4,
                          "top face down; card datum = ironed top surface; 6 walls, 40 % gyroid; inserts: 2x M2, 6x M2.5, 4x M3; 2x d2 dowels pressed"),
    "made_card_carrier": ("PLA", [], 0.15, 0.4, "flange on the bed; 2x M2.5 counterbored heads"),
    "made_index_plate": ("PLA", [((1, 0, 0), 180)], 0.15, 0.4, "plate top on the bed, posts up"),
    "made_spring_clamp": ("PETG", [], 0.10, 0.4, "flat; wire glued in the root groove"),
    "made_tip_holder": ("PLA", [], 0.10, 0.4, "stylus end on the bed; M2 insert (stylus), M3 insert (arm clamp)"),
    "made_head_adapter": ("PLA", [], 0.15, 0.4, "AS5311 adapter board on 2x M2 inserts"),
    "made_rod_block": ("PLA", [], 0.15, 0.4, "M3 insert for the rod clamp screw"),
    "made_carriage_bracket": ("PLA", [((1, 0, 0), -90)], 0.15, 0.4, "on its back face (layers along the load); 4x M3 inserts"),
    "made_stub": ("PLA", [((1, 0, 0), 180)], 0.06, 0.2, "top face on smooth PEI (ball contact); cross fit from the coupon set"),
}
# printed parts that are not in the assembly (calibration and coupons)
PRINT_ONLY = {
    "made_center_plug": ("PLA", [], 0.08, 0.4, "tip alignment by contact depth (DESIGN 5.2)"),
}


def print_oriented(shape, rots):
    for ax, deg in rots:
        shape = shape.rotate((0, 0, 0), ax, deg)
    b = bbox(shape)
    return shape.translate((-b.center.x, -b.center.y, -b.zmin))


def coupons():
    """Printed coupons (print-first plan, DESIGN 6.5): plate cutout sizes, the one-piece socket,
    stub cross fits."""
    out = {}
    for c in PLATE_COUPON_CUTOUTS:
        out[f"coupon_plate_cut{c:.2f}".replace(".", "p")] = (plate(c), PRINT["made_plate_1p5"])
    out["coupon_socket_onepiece"] = (socket_onepiece(), ("PLA", [((1, 0, 0), 180)], 0.10, 0.4, "plate + socket in one part"))
    for fit in COUPON_FITS:
        tag = f"{fit:+.2f}".replace("+", "p").replace("-", "m").replace(".", "")
        out[f"coupon_stub_fit_{tag}"] = (stub(fit), PRINT["made_stub"])
    return out


# ------------------------------------------------------------------ assembly
COL = {
    "metal": (0.72, 0.74, 0.78), "plate": (0.35, 0.55, 0.85), "print": (0.95, 0.55, 0.15), "pcb": (0.1, 0.45, 0.2),
    "switch": (0.25, 0.25, 0.3), "stem": (0.9, 0.2, 0.2), "magnet": (0.2, 0.3, 0.85),
    "buy": (0.35, 0.4, 0.5), "ruby": (0.85, 0.05, 0.15), "sensor": (0.1, 0.1, 0.1),
    "motor": (0.15, 0.15, 0.15), "strip": (0.2, 0.2, 0.6), "stub": (0.95, 0.85, 0.3),
    "spring": (0.8, 0.5, 0.25),
}

PUSH_GROUP = ["buy_ruby_ball", "buy_stylus_shank", "made_tip_holder", "made_enc_arm", "made_head_adapter",
              "buy_as5311_head", "buy_loadcell_500g", "made_rod_block", "buy_ext_rod_d8", "made_carriage_bracket",
              "buy_stage_carriage"]
STEM_GROUP = ["buy_switch_stem", "buy_magnet_d4x2", "made_stub"]
SPRING_GROUP = ["made_spring_clamp", "buy_spring_wire", "buy_tip_ball_d1", "buy_index_pin"]
# parts of one bought item drawn as overlapping solids, or parts that touch by design at rest
SAME_ITEM = {frozenset(("buy_ruby_ball", "buy_stylus_shank")), frozenset(("buy_spring_wire", "buy_tip_ball_d1")),
             frozenset(("made_enc_arm", "made_tip_holder")), frozenset(("made_enc_arm", "made_head_adapter"))}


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
    rod = cyl_z(ROD_D, lc_z0 + LOADCELL[2], zb + 10, 0, ROD_Y)
    rod_block = box(-6, 6, ROD_Y - 6, ROD_Y + 6, lc_z0 + LOADCELL[2], lc_z0 + LOADCELL[2] + 6).cut(
        cyl_z(ROD_D + 0.15, lc_z0 + LOADCELL[2] - 1, lc_z0 + LOADCELL[2] + 7, 0, ROD_Y))
    clamp, wire, tball, pin = spring_set(spring_angle)

    P = parts
    P["made_base_plate"] = (base_plate(), "metal", "stock", -110)
    P["made_socket_block"] = (socket_block(), "print", "printed", -30)
    P["made_card_carrier"] = (card_carrier(), "print", "printed", -62)
    P["made_plate_1p5"] = (plate(), "plate", "printed", 0)
    P["made_sensor_card"] = (sensor_card(), "pcb", "pcb", -46)
    P["buy_u1_mt9102et"] = (u1_pkg(), "sensor", "buy", -46)
    P["buy_u2_tmag5273"] = (u2_pkg(), "sensor", "buy", -46)
    P["buy_switch_housing"] = (housing, "switch", "buy", 12)
    P["buy_switch_stem"] = (stem, "stem", "buy", 22)
    P["buy_magnet_d4x2"] = (buy_magnet(), "magnet", "buy", 10)
    P["made_stub"] = (stub(), "stub", "printed", 40)
    P["made_index_plate"] = (index_plate(), "print", "printed", 0)
    P["made_spring_clamp"] = (clamp, "print", "printed", 0)
    P["buy_spring_wire"] = (wire, "spring", "buy", 0)
    P["buy_tip_ball_d1"] = (tball, "ruby", "buy", 0)
    P["buy_index_pin"] = (pin, "metal", "buy", 0)
    P["buy_ruby_ball"] = (ball, "ruby", "buy", 60)
    P["buy_stylus_shank"] = (shank, "buy", "buy", 60)
    P["made_tip_holder"] = (holder, "print", "printed", 75)
    P["made_enc_arm"] = (enc_arm(hz0), "metal", "stock", 75)
    P["made_head_adapter"] = (head_adapter(hz0), "print", "printed", 75)
    P["buy_as5311_head"] = (enc_head, "pcb", "buy", 75)
    P["buy_as5311_strip"] = (strip, "strip", "buy", 0)
    P["made_strip_bracket"] = (sb, "metal", "stock", 0)
    P["buy_loadcell_500g"] = (buy_loadcell(lc_z0), "buy", "buy", 90)
    P["made_rod_block"] = (rod_block, "print", "printed", 100)
    P["buy_ext_rod_d8"] = (rod, "metal", "buy", 110)
    P["made_carriage_bracket"] = (bracket, "print", "printed", 120)
    P["buy_stage_body"] = (st_body, "buy", "buy", 120)
    P["buy_stage_carriage"] = (st_car, "buy", "buy", 120)
    P["buy_motor_nema11"] = (motor, "motor", "buy", 140)
    P["buy_column_2040"] = (buy_column(), "metal", "buy", 0)
    P["buy_xy_micrometer"] = (buy_xy_micro(), "buy", "buy", -95)
    P["made_main_board"] = (main_board(), "pcb", "pcb", 0)
    for n, sh in fasteners().items():
        P[n] = (sh, "metal", "buy", {"buy_screws_carrier_m25": -62, "buy_screws_card_m2": -46}.get(n, 0))
    meta = {"holder_z0": hz0, "loadcell_z0": lc_z0, "strip_x": xs}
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
    for t in (0.5, 1.0, 2.0, 3.0):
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
    P.append(("display: home, spring engaged at 0 deg", 0.0, 0.0, (0.0, 0.0)))
    return P


def interference(shapes, tol=0.05):
    """All-pairs overlap with a bounding-box prefilter. Returns [(a, b, volume)]."""
    names = list(shapes)
    bbs = {n: bbox(shapes[n]) for n in names}
    hits = []
    for i, a in enumerate(names):
        A_ = bbs[a]
        for b in names[i + 1:]:
            if frozenset((a, b)) in SAME_ITEM:
                continue
            B = bbs[b]
            if A_.xmin >= B.xmax or B.xmin >= A_.xmax or A_.ymin >= B.ymax or B.ymin >= A_.ymax or A_.zmin >= B.zmax or B.zmin >= A_.zmax:
                continue
            v = shapes[a].intersect(shapes[b]).val().Volume()
            if v > tol:
                hits.append((a, b, v))
    return hits


EXPLODE_DX = {"buy_magnet_d4x2": 22.0}

SECTION = ["made_socket_block", "made_card_carrier", "made_plate_1p5", "made_sensor_card", "buy_u1_mt9102et",
           "buy_u2_tmag5273", "buy_switch_housing", "buy_switch_stem", "buy_magnet_d4x2", "made_stub", "buy_ruby_ball",
           "buy_stylus_shank", "made_tip_holder", "buy_xy_micrometer", "buy_loadcell_500g", "made_index_plate"]


def checks(parts, meta, poses=True):
    """Geometry checks that keep the CAD consistent with DESIGN.md / sim."""
    fails = []

    def bb(n):
        return bbox(parts[n][0])
    # sim fit (committed results.json): gap and the U2 depth
    try:
        sim = json.load(open(SIM_RESULTS))
        if abs(sim["fit"]["gap_bottom_mm"] - GAP_BOTTOM) > 0.01:
            fails.append(f"GAP_BOTTOM {GAP_BOTTOM} != sim fit {sim['fit']['gap_bottom_mm']:.3f}")
        if abs(sim["z_u2_mm"] - (U2_DIE_Z - SENSOR_DIE_Z)) > 1e-6:
            fails.append(f"U2 depth {U2_DIE_Z - SENSOR_DIE_Z:.2f} != sim {sim['z_u2_mm']:.2f}")
        if abs(sim["ks20_spec"]["travel_mm"] - TRAVEL) > 1e-9 or abs(sim["assumptions"]["card_mm"] - CARD_T) > 1e-9:
            fails.append("travel / card thickness differ from the sim")
        if abs(sim["assumptions"]["diameter_mm"] - MAGNET_D) > 1e-9 or abs(sim["assumptions"]["height_mm"] - MAGNET_H) > 1e-9:
            fails.append("magnet size differs from the sim")
    except (OSError, KeyError) as e:
        fails.append(f"sim results not readable: {e}")
    if abs(MAGNET_BOTTOM_REST_Z - SENSOR_DIE_Z - (GAP_BOTTOM + TRAVEL)) > 1e-6:
        fails.append("magnet rest gap != sim gap + travel")
    if abs(bb("made_sensor_card").zmax - PCB_TOP_Z) > 1e-6 or abs(bb("made_sensor_card").zlen - CARD_T) > 1e-6:
        fails.append("card top not at PCB_TOP_Z or thickness != CARD_T")
    if abs(bb("buy_u1_mt9102et").zmin - PCB_TOP_Z) > 1e-6 or abs(bb("buy_u1_mt9102et").center.x) > 1e-6:
        fails.append("U1 not on the card top at the switch centre")
    if abs(bb("buy_u2_tmag5273").zmax - (PCB_TOP_Z - CARD_T)) > 1e-6 or abs(bb("buy_u2_tmag5273").center.x) > 1e-6:
        fails.append("U2 not on the card bottom, coaxial")
    if abs(bb("made_plate_1p5").zmax) > 1e-6 or abs(bb("made_plate_1p5").zlen - PLATE_T) > 1e-6:
        fails.append("plate top/thickness")
    if abs(bb("buy_switch_housing").zmin - (PCB_TOP_Z - PEG_LEN)) > 1e-6:
        fails.append("KS-20 peg length / housing bottom")
    # carrier seating: flange underside on the XY stage top, every screw head above it
    z_stage = BASE_TOP_Z + XY_MICRO[2]
    if abs(bb("made_card_carrier").zmin - z_stage) > 1e-6:
        fails.append("carrier flange underside not on the XY stage top")
    for n in ("buy_screws_carrier_m25", "buy_screws_card_m2"):
        if bb(n).zmin < z_stage + 0.1:
            fails.append(f"{n}: head reaches below the flange underside (would sit on the stage)")
    if len(CARRIER_SCREWS) != 2:
        fails.append("DESIGN 6.2 holds the carrier with 2 M2.5 screws")
    blk = parts["made_socket_block"][0]
    c = CARD_SIZE / 2
    ring_probe = box(-c + 0.5, c - 0.5, -c + 0.5, c - 0.5, PCB_TOP_Z, PCB_TOP_Z + 0.2).cut(
        box(-SWITCH_POCKET / 2, SWITCH_POCKET / 2, -SWITCH_POCKET / 2, SWITCH_POCKET / 2, PCB_TOP_Z - 1, PCB_TOP_Z + 1))
    if blk.intersect(ring_probe).val().Volume() < 0.5 * ring_probe.val().Volume():
        fails.append("datum ring above the card missing")
    sweep = box(-c, c, -c, c, BASE_TOP_Z + XY_MICRO[2] - 5, PCB_TOP_Z - 0.01)
    if blk.intersect(sweep).val().Volume() > 1e-3:
        fails.append("card cannot be inserted from below (block material in the card path)")
    for x, y in CARD_SCREWS + CARD_DOWELS:
        if not (SWITCH_POCKET / 2 + 0.6 < max(abs(x), abs(y)) and max(abs(x), abs(y)) + 1.1 < c):
            fails.append(f"card screw/dowel at ({x}, {y}) not in the datum ring")
    if PEG_X + PEG_HOLE_CARD / 2 > SWITCH_POCKET / 2:
        fails.append("KS-20 peg holes outside the switch opening")
    ball = bb("buy_ruby_ball")
    if abs(ball.center.x) > 1e-6 or abs(ball.center.y) > 1e-6:
        fails.append("ball not on the switch axis")
    if abs(ball.zmin - (STUB_TOP_Z + HOME_CLEAR)) > 1e-3:
        fails.append("ball home clearance")
    if MAGNET_BOTTOM_REST_Z - TRAVEL <= HOUSING_BOTTOM_Z + 0.6:
        fails.append("magnet hits the housing floor at bottom-out")
    if STUB_BOTTOM_Z - TRAVEL <= HOUSING_TOP_Z:
        fails.append("stub hits housing at bottom-out")
    # magnetic keep-out (DESIGN 3.7): motor >= 100 mm, encoder head >= 40 mm
    b = bb("buy_motor_nema11")
    dx = max(b.xmin, -b.xmax, 0); dy = max(b.ymin, -b.ymax, 0); dz = max(b.zmin - SENSOR_DIE_Z, SENSOR_DIE_Z - b.zmax, 0)
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dist < 100:
        fails.append(f"Z motor only {dist:.0f} mm from the sensor")
    if bb("buy_as5311_head").xmin < 40:
        fails.append("encoder head closer than 40 mm")
    mb = bb("made_main_board")
    dmb = math.hypot(max(-mb.xmax, mb.xmin, 0), max(-mb.ymax, mb.ymin, 0))
    if dmb < 100:
        fails.append(f"main board (TMC2209, inductors) only {dmb:.0f} mm from the sensor")
    # printing: every printed part has a PRINT entry and fits the H2D bed in its print orientation
    for n, (sh, _ck, kind, _dz) in parts.items():
        if kind == "printed":
            if n not in PRINT:
                fails.append(f"printed part {n} has no PRINT entry")
                continue
            ob = bbox(print_oriented(sh, PRINT[n][1]))
            if ob.xlen > PRINT_BED[0] or ob.ylen > PRINT_BED[1] or ob.zlen > PRINT_BED[2]:
                fails.append(f"{n} does not fit the print bed ({ob.xlen:.0f} x {ob.ylen:.0f} x {ob.zlen:.0f})")
        if kind not in ("printed", "stock", "pcb", "buy"):
            fails.append(f"{n}: unknown kind {kind}")
    # the socket block datum surfaces face the right way in print orientation
    ob = print_oriented(parts["made_socket_block"][0], PRINT["made_socket_block"][1])
    obb = bbox(ob)
    if abs(obb.zlen - (SOCKET_BLOCK_TOP_Z - BASE_TOP_Z - XY_MICRO[2])) > 1e-6:
        fails.append("socket block print orientation lost its height")
    report = {"poses": 0}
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
                gap = math.hypot(*bbox(sh["buy_tip_ball_d1"]).center.toTuple()[:2]) - (STUB_D / 2 + TIP_BALL_D / 2)
                if abs(gap) > 1e-3:
                    fails.append(f"[{name}] spring tip not on the stub wall ({gap:+.3f} mm)")
            report["poses"] += 1
    meta["check_report"] = report
    return fails


def print_table(rows):
    L = ["# 3D 프린트 부품 (rig.py가 생성)\n",
         "Bambu H2D, FDM. STL은 `out/stl/`에 **프린트 방향 그대로**(바닥면 Z = 0) 저장됩니다. 인서트는 황동 열압입(M2 ⌀3.2, M2.5 ⌀3.6, M3 ⌀4.0 구멍).\n",
         "| 부품 | 재료 | 노즐 mm | 층 mm | 크기 (프린트 방향) mm | 메모 |", "|---|---|---|---|---|---|"]
    for n, mat, noz, lay, size, note in rows:
        L.append(f"| `{n}` | {mat} | {noz} | {lay} | {size} | {note} |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    parts, meta = build()
    fails = checks(parts, meta)
    summary = {
        "u1_die_z": SENSOR_DIE_Z, "u2_die_z": U2_DIE_Z, "magnet_bottom_rest_z": MAGNET_BOTTOM_REST_Z,
        "gap_bottom_out": MAGNET_BOTTOM_REST_Z - TRAVEL - SENSOR_DIE_Z,
        "stub_top_z": STUB_TOP_Z, "ball_bottom_z": BALL_BOTTOM_Z, "encoder_head_x": ENC_ARM_X,
        "spring_k_N_per_mm_calc": 3 * 110e3 * math.pi * SPRING_D ** 4 / 64 / SPRING_L ** 3,
        "printed_parts": sum(1 for v in parts.values() if v[2] == "printed") + len(PRINT_ONLY),
        "poses_checked": meta.get("check_report", {}).get("poses"),
    }
    print(json.dumps(summary, indent=1))
    if fails:
        print("FAIL:\n  " + "\n  ".join(fails))
        sys.exit(1)
    print("checks OK")
    if args.check:
        return
    for d in ("parts", "stl", "step", "stl/coupons"):
        os.makedirs(os.path.join(OUT, d), exist_ok=True)
    assy = cq.Assembly(name="switch_bench")
    render, rows = {}, []
    for n, (shape, ck, kind, dz) in parts.items():
        assy.add(shape, name=n, color=cq.Color(*COL[ck]))
        cq.exporters.export(shape, os.path.join(OUT, "parts", n + ".stl"), tolerance=0.02, angularTolerance=0.15)
        render[n] = {"color": COL[ck], "kind": kind, "explode_dz": dz, "explode_dx": EXPLODE_DX.get(n, 0)}
        if kind == "printed":
            mat, rots, lay, noz, note = PRINT[n]
            o = print_oriented(shape, rots)
            cq.exporters.export(o, os.path.join(OUT, "stl", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
            b = bbox(o)
            rows.append((n, mat, noz, lay, f"{b.xlen:.0f} × {b.ylen:.0f} × {b.zlen:.1f}", note))
        if kind in ("stock", "pcb"):
            cq.exporters.export(shape, os.path.join(OUT, "step", n + ".step"))
    extra = {"made_center_plug": center_plug()}
    for n, (mat, rots, lay, noz, note) in PRINT_ONLY.items():
        o = print_oriented(extra[n], rots)
        cq.exporters.export(o, os.path.join(OUT, "stl", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
        b = bbox(o)
        rows.append((n, mat, noz, lay, f"{b.xlen:.0f} × {b.ylen:.0f} × {b.zlen:.1f}", note))
    for n, (shape, (mat, rots, lay, noz, note)) in coupons().items():
        o = print_oriented(shape, rots)
        cq.exporters.export(o, os.path.join(OUT, "stl", "coupons", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
        b = bbox(o)
        rows.append((f"coupons/{n}", mat, noz, lay, f"{b.xlen:.0f} × {b.ylen:.0f} × {b.zlen:.1f}", note))
    with open(os.path.join(OUT, "print_table.md"), "w") as f:
        f.write(print_table(rows))
    assy.export(os.path.join(OUT, "switch_bench_assembly.step"))
    os.makedirs(os.path.join(OUT, "section"), exist_ok=True)
    half = box(-80, 80, 0, 80, -60, 80)   # keep the back half; the render camera looks from -Y
    for n in SECTION:
        cut = parts[n][0].intersect(half)
        if cut.val().Volume() > 1e-6:
            cq.exporters.export(cut, os.path.join(OUT, "section", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
    with open(os.path.join(OUT, "parts", "render.json"), "w") as f:
        json.dump(render, f, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
