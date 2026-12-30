#!/usr/bin/env python3
"""Parametric model of the Hall switch bench, phase 2 (DESIGN.md 6, 11), CadQuery.

Made parts are real models; bought parts are simplified dimensioned placeholders (names start
with "buy_"). Every made part has a kind:
  printed  FDM on the owner's Bambu H2D (PRINT table: material, orientation, layer, walls,
           infill, supports, inserts; grams and hours are estimated from the solid)
  stock    bought stock, cut and drilled (none left in the printed-frame version)
  pcb      KiCad board outline (pcb/)
Printed-frame version (DESIGN 6.1, 6.6): base, XY slide, Z foot / top / carriage, tip arm and
strip post are printed; the Z motion is bought commodity parts (2x 8 mm rods, 3x LM8UU, T8x2
lead screw, NEMA17). Position is read at the tip by the AS5311 against a strip on a printed post
that rises from the same base as the socket, so the frame and the screw are outside the
position path. No part needs CNC; the plate and the socket block keep their CNC fallbacks
(DESIGN 6.5) if the coupon test misses the 12 um height target.

usage:
  python3 rig.py                 # out/: assembly STEP, STL per printed part (print orientation),
                                 # coupons, printed/pcb STEP, out/print_table.md, per-part STL for renders
  python3 rig.py --check         # geometry checks only (CI)
"""
import argparse
import json
import math
import os
import sys
from collections import namedtuple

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


def cyl_x(d, x0, x1, y=0.0, z=0.0):
    return W("YZ").circle(d / 2).extrude(x1 - x0).translate((x0, y, z))


def cyl_y(d, y0, y1, x=0.0, z=0.0):
    return W("XZ").circle(d / 2).extrude(-(y1 - y0)).translate((x, y0, z))


def tube_z(od, idia, z0, z1, x=0.0, y=0.0):
    return cyl_z(od, z0, z1, x, y).cut(cyl_z(idia, z0 - 1, z1 + 1, x, y))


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
    printed XY slide (brass inserts in the slide), so the socket comes off as one piece for a
    card change."""
    s = SOCKET_SIZE
    z0 = SEAT_TOP_Z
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
    groove to the block groove. The flange underside lies on the XY slide."""
    z0 = SEAT_TOP_Z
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


# ------------------------------------------------------------------ fasteners
# Every structural screw is modelled with its head, washer, shank and nut, and checked (CI):
#   collision  the solids take part in the all-pairs overlap check in every pose
#   engagement shank length inside the thread element (insert / tapped hole / nut) >= minimum
#   host       the thread element has its hole (insert bore / tap drill) and material around it
#   seat       the annulus under the head (or washer) is supported by the seat part
#   tool       a hex-key path behind the head is free (parts fitted later are listed as absent)
# P = point on the seat face, dir = into the joint; a, b = thread element along dir from P.
F = namedtuple("F", "group d head P dir L washer seat seat_hole seat_min kind host a b min_eng nut tool skip")
INSERT_BORE = {2.0: INSERT_M2, 2.5: INSERT_M25, 3.0: INSERT_M3}
MIN_ENGAGE = {"insert": lambda d: max(2.0, d), "tapped": lambda d: d, "tapped_al": lambda d: 1.5 * d,
              "plastic": lambda d: 2.0 * d, "nut": lambda d: NUT_M3[1]}


def _plane(P, d, xdir=None):
    n = cq.Vector(*d).normalized()
    if xdir is None:
        xdir = (cq.Vector(0, 0, 1) if abs(n.z) < 0.9 else cq.Vector(1, 0, 0)).cross(n)
    else:
        xdir = cq.Vector(*xdir)
    return cq.Plane(origin=cq.Vector(*P), xDir=xdir.normalized(), normal=n)


def ax_cyl(P, d, dia, a, b):
    """Cylinder on the axis through P along d, from a to b (mm along d)."""
    return W(_plane(P, d)).workplane(offset=a).circle(dia / 2).extrude(b - a)


def ax_hex(P, d, af, a, b, vertex_dir):
    return W(_plane(P, d, vertex_dir)).workplane(offset=a).polygon(6, 2 * af / math.sqrt(3)).extrude(b - a)


def fastener_solid(f):
    hd, hh = f.head
    t = f.washer[1] if f.washer else 0.0
    s = ax_cyl(f.P, f.dir, hd, -t - hh, -t).union(ax_cyl(f.P, f.dir, f.d, -t, -t + f.L))
    if f.washer:
        s = s.union(ax_cyl(f.P, f.dir, f.washer[0], -t, 0.0))
    if f.nut:
        af, m, a0, vdir = f.nut
        s = s.union(ax_hex(f.P, f.dir, af, a0, a0 + m, vdir))
    return s


def fastener_specs(m):
    """All structural fasteners (DESIGN 6.9). Lengths are stock ISO lengths."""
    hz0, cz0 = m["holder_z0"], m["carriage_z0"]
    czt = cz0 + CARRIAGE[4]
    Z, mZ, X, mX, Y, mY = (0, 0, 1), (0, 0, -1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)
    out = []

    def add(group, spec, P, d, L, seat, seat_hole, kind, host, a, b, washer=None, seat_min=0.95, nut=None, tool=25.0, skip=()):
        dd, hd, hh = spec
        out.append(F(group, dd, (hd, hh), P, d, L, washer, seat, seat_hole, seat_min, kind, host, a, b,
                     MIN_ENGAGE[kind](dd), nut, tool, frozenset(skip)))
    z0, z1 = SEAT_TOP_Z, SOCKET_BLOCK_TOP_Z
    rd, rh = HEAD_RECESS_M25
    off_slide = ("made_xy_slide", "made_base", "fst_slide_clamp", "fst_xy_push", "fst_xy_pull", "fst_socket_m3")   # card work: socket off
    for x, y in CARRIER_SCREWS:      # M2.5 x 6 from below, heads in the flange counterbores
        add("carrier_m25", SCREW_M25, (x, y, z0 + rh), Z, 6.0, "made_card_carrier", 2.8, "insert", "made_socket_block",
            CARRIER_FLANGE_T - rh, CARRIER_FLANGE_T - rh + INSERT_LEN[2.5], skip=off_slide)
    for x, y in CARD_SCREWS:         # M2 x 4 from below into the ring inserts (before the carrier). The card holes
        # (pcb/sensor-card, 9.5 mm) put the d3.8 head 0.4 mm over the 22 mm card edge: 83 % FR-4 bearing,
        # accepted for this card revision (tech-debt: holes to 9.0 mm in the next card spin)
        add("card_m2", SCREW_M2, (x, y, PCB_TOP_Z - CARD_T), Z, 4.0, "made_sensor_card", 2.2, "insert", "made_socket_block",
            CARD_T, CARD_T + INSERT_LEN[2.0], seat_min=0.80, skip=off_slide + ("made_card_carrier", "fst_carrier_m25"))
    for sx in (-1, 1):
        for sy in (-1, 1):           # M2.5 x 6, plate to block (before the index plate)
            add("plate_m25", SCREW_M25, (sx * 18, sy * 18, 0.0), mZ, 6.0, "made_plate_1p5", 2.8, "insert", "made_socket_block",
                PLATE_T, PLATE_T + INSERT_LEN[2.5], skip=("made_index_plate", "fst_index_m3"))
    for x, y in STAGE_SCREWS:        # M3 x 12, block to slide inserts (through the index-plate access holes)
        add("socket_m3", SCREW_M3, (x, y, z1 - 3.2), mZ, 12.0, "made_socket_block", 3.4, "insert", "made_xy_slide",
            z1 - 3.2 - SEAT_TOP_Z, z1 - 3.2 - SEAT_TOP_Z + INSERT_LEN[3.0], tool=20.0)   # short key arm under the tip arm (home pose)
    for x, y in XY_SLIDE_CLAMPS:     # M3 x 16 + fender washer over the d6 adjustment holes
        add("slide_clamp", SCREW_M3, (x, y, SEAT_TOP_Z), mZ, 16.0, "made_xy_slide", XY_ADJ_HOLE, "insert", "made_base",
            XY_SLIDE[1], XY_SLIDE[1] + INSERT_LEN[3.0], washer=WASHER_M3_FENDER)
    for side, push, pull, _span in XY_ADJ:
        f = XY_LUG[1]
        if side == "-X":
            Pp, Pq, d = (-f, push, XY_PUSH_Z), (-f, pull, XY_PUSH_Z), X
        else:
            Pp, Pq, d = (push, -f, XY_PUSH_Z), (pull, -f, XY_PUSH_Z), Y
        gap = XY_LUG[1] - XY_SLIDE[0] / 2
        # push: M3 x 8 in a lug insert, tip on the slide edge (no seat); pull: M3 x 12 + fender
        # washer through a d6 lug hole into an insert in the slide edge
        add("xy_push", SCREW_M3, Pp, d, gap, None, 0.0, "insert", "made_base", 0.0, INSERT_LEN[3.0], seat_min=0.0)
        add("xy_pull", SCREW_M3, Pq, d, 12.0, "made_base", XY_ADJ_HOLE, "insert", "made_xy_slide", gap, gap + INSERT_LEN[3.0],
            washer=WASHER_M3_FENDER)
    for x, y in INDEX_POSTS:         # M3 x 16 through the posts into block inserts
        a = INDEX_Z[1] - SOCKET_BLOCK_TOP_Z
        add("index_m3", SCREW_M3, (x, y, INDEX_Z[1]), mZ, 16.0, "made_index_plate", 3.4, "insert", "made_socket_block",
            a, a + INSERT_LEN[3.0])
    ft = FOOT[4]
    for x, y in FOOT_SCREWS:         # M3 x 16 in 20 mm deep counterbores into base inserts
        a = ft - 20 - BASE_TOP_Z
        add("foot_m3", SCREW_M3, (x, y, ft - 20), mZ, 16.0, "made_z_foot", 3.4, "insert", "made_base", a, a + INSERT_LEN[3.0])
    nut_a = 16.0 - 0.2 - NUT_M3[1]
    for zc, part in ((ft - 11, "made_z_foot"), ((ZTOP[4] + ZTOP[5]) / 2, "made_z_top")):
        for sx in (-1, 1):           # rod pinch: M3 x 16 from the back (counterbore), nut in a drop-in slot
            add("pinch_foot" if part == "made_z_foot" else "pinch_top", SCREW_M3, (sx * PINCH_X, PINCH_SEAT_Y, zc), mY, 16.0,
                part, 3.4, "nut", None, nut_a, nut_a + NUT_M3[1], nut=(NUT_M3[0], NUT_M3[1], nut_a, (0, 0, 1)))
    h = MOTOR_HOLES / 2
    for sx in (-1, 1):
        for sy in (-1, 1):           # M3 x 35 from under the bridge, through the posts into the motor
            a = ZTOP[5] + COUPLER[1] - (ZTOP[4] + 14)
            add("motor_m3", SCREW_M3, (LEAD_X + sx * h, ZROD_Y + sy * h, ZTOP[4] + 14), Z, 35.0, "made_z_top", 3.4, "tapped",
                "buy_motor_nema17", a, a + 4.5)
    r = NUT_T8_HOLES[0] / 2
    for k in range(4):               # M3 x 10 thread-forming through the nut flange into PA-CF pilots
        ang = math.radians(45 + 90 * k)
        add("nut_t8", SCREW_M3, (LEAD_X + r * math.cos(ang), ZROD_Y + r * math.sin(ang), czt + NUT_T8[1]), mZ, 10.0, "buy_t8_nut",
            NUT_T8_HOLES[1], "plastic", "made_z_carriage", NUT_T8[1], NUT_T8[1] + NUT_T8_PILOT)
    for y in LC_FIXED_HOLES:         # M4 x 14 from the top (counterbores) into the load-cell fixed end
        add("lc_fixed", SCREW_M4, (0.0, y, cz0 + 8.0), mZ, 14.0, "made_z_carriage", 4.5, "tapped_al", "buy_loadcell_500g",
            8.0, 8.0 + LOADCELL[2])
    switch = ("made_stub", "buy_switch_stem", "buy_switch_housing", "buy_magnet_d4x2")
    for y in LC_FREE_HOLES:          # M4 x 14 from below (tip-arm counterbores) into the free end; before the switch goes in
        add("lc_free", SCREW_M4, (0.0, y, hz0 + 4.0), Z, 14.0, "made_tip_arm", 4.5, "tapped_al", "buy_loadcell_500g",
            8.0, 8.0 + LOADCELL[2], tool=20.0, skip=switch)
    for y in (-7.0, 7.0):            # M2 x 5, AS5311 adapter board to the head plate (before the strip post)
        add("as5311_m2", SCREW_M2, (ENC_ARM_X + 1.6, y, hz0 + 2.5), mX, 5.0, "buy_as5311_head", 2.4, "insert", "made_tip_arm",
            1.6, 1.6 + INSERT_LEN[2.0], skip=("made_strip_post", "buy_as5311_strip", "fst_post_m3"))
    for y in (-15.0, 15.0):          # M3 x 12 + washer through the flange slots into base inserts
        add("post_m3", SCREW_M3, (69.0, y, BASE_TOP_Z + 6), mZ, 12.0, "made_strip_post", 3.4, "insert", "made_base",
            6.0, 6.0 + INSERT_LEN[3.0], washer=WASHER_M3, seat_min=0.6)
    bx, by = MAIN_BOARD_XY
    mx, my = MAIN_BOARD
    i = MAIN_BOARD_HOLE_INSET
    for x in (bx + i, bx + mx - i):
        for y in (by + i, by + my - i):   # M3 x 6 into the standoff inserts
            add("board_m3", SCREW_M3, (x, y, BASE_TOP_Z + 9.6), mZ, 6.0, "made_main_board", 3.2, "insert", "made_base",
                1.6, 1.6 + INSERT_LEN[3.0])
    return out


def fastener_groups(specs):
    g = {}
    for f in specs:
        sh = fastener_solid(f)
        n = "fst_" + f.group
        g[n] = sh if n not in g else g[n].union(sh)
    return g


# joints that must be fastened (seat part, thread host or "nut" for through-bolts): minimum count
JOINTS = {("buy_t8_nut", "made_z_carriage"): 4, ("made_z_carriage", "buy_loadcell_500g"): 2,
          ("made_tip_arm", "buy_loadcell_500g"): 2, ("made_z_top", "buy_motor_nema17"): 4, ("made_z_foot", "made_base"): 4,
          ("made_z_foot", "nut"): 2, ("made_z_top", "nut"): 2, ("made_strip_post", "made_base"): 2,
          ("buy_as5311_head", "made_tip_arm"): 2, ("made_main_board", "made_base"): 4, ("made_index_plate", "made_socket_block"): 4,
          ("made_socket_block", "made_xy_slide"): 4, ("made_xy_slide", "made_base"): 4, ("made_card_carrier", "made_socket_block"): 2,
          ("made_sensor_card", "made_socket_block"): 2, ("made_plate_1p5", "made_socket_block"): 4}


def fastener_checks(specs, shapes):
    """Engagement, host, seat and tool access for every fastener (shapes = home pose)."""
    fails, rows = [], []
    for f in specs:
        t = f.washer[1] if f.washer else 0.0
        eng = max(0.0, min(-t + f.L, f.b) - max(-t, f.a))
        tag = f"{f.group} M{f.d:g}x{f.L:g} at ({f.P[0]:.1f}, {f.P[1]:.1f}, {f.P[2]:.1f})"
        if eng < f.min_eng - 1e-6:
            fails.append(f"{tag}: thread engagement {eng:.1f} < {f.min_eng:.1f} mm ({f.kind})")
        if f.kind != "nut":
            bore = INSERT_BORE[f.d] if f.kind == "insert" else f.d
            host = shapes[f.host]
            core = ax_cyl(f.P, f.dir, bore - 0.02, f.a + 0.05, f.b - 0.05)
            if host.intersect(core).val().Volume() > 0.02 * core.val().Volume():
                fails.append(f"{tag}: no {f.kind} bore in {f.host}")
            ring = ax_cyl(f.P, f.dir, bore + 1.6, f.a + 0.05, f.b - 0.05).cut(ax_cyl(f.P, f.dir, bore + 0.02, f.a, f.b))
            frac = host.intersect(ring).val().Volume() / ring.val().Volume()
            if frac < 0.85:
                fails.append(f"{tag}: only {frac * 100:.0f} % material around the {f.kind} in {f.host}")
        if f.seat:
            od = f.washer[0] if f.washer else f.head[0]
            ann = ax_cyl(f.P, f.dir, od, 0.0, 0.3).cut(ax_cyl(f.P, f.dir, f.seat_hole, -1, 1))
            sup = shapes[f.seat].intersect(ann).val().Volume() / ann.val().Volume()
            if sup < f.seat_min:
                fails.append(f"{tag}: head seat {sup * 100:.0f} % supported on {f.seat} (< {f.seat_min * 100:.0f} %)")
        else:
            sup = None
        if f.tool:
            key = HEX_KEY[f.d] * 2 / math.sqrt(3) + 0.4
            st = -t - f.head[1]
            path = ax_cyl(f.P, f.dir, key, st - f.tool, st - 0.05)
            pb = bbox(path)
            for n, sh in shapes.items():
                if n in f.skip or n == "fst_" + f.group:
                    continue
                b = bbox(sh)
                if b.xmin >= pb.xmax or pb.xmin >= b.xmax or b.ymin >= pb.ymax or pb.ymin >= b.ymax or b.zmin >= pb.zmax or pb.zmin >= b.zmax:
                    continue
                if sh.intersect(path).val().Volume() > 0.01:
                    fails.append(f"{tag}: hex key path blocked by {n}")
        rows.append((f, eng, sup))
    for (seat, host), n in JOINTS.items():
        have = sum(1 for f in specs if f.seat == seat and (f.host == host or (host == "nut" and f.kind == "nut")))
        if have < n:
            fails.append(f"joint {seat} -> {host}: {have} fasteners, needs {n}")
    return fails, rows


def fastener_table(rows):
    """BOM of the modelled fasteners (out/fasteners.md)."""
    agg = {}
    for f, eng, sup in rows:
        k = (f"M{f.d:g} x {f.L:g}", f.group)
        a = agg.setdefault(k, [0, f, eng, sup])
        a[0] += 1
        a[2] = min(a[2], eng)
    L = ["# 나사 목록 (rig.py가 생성, 모델과 검사에 쓰는 그대로)\n",
         "모든 나사는 머리·와셔·나사부·너트까지 모델링되어 자세별 겹침 검사에 들어가고, 물림 길이·인서트/탭 구멍과 둘레 재료·머리 자리·육각 렌치 경로를 `rig.py --check`가 봅니다. "
         "물림 최소: 인서트 1d(M2는 2 mm), 탭(강철/알루미늄) 1d, 로드셀(알루미늄) 1.5d, 플라스틱 직결 2d, 너트는 너트 높이 전부.\n",
         "| 나사 | 수 | 위치 | 머리 자리 | 와셔 | 물리는 곳 | 물림 mm (최소) |", "|---|---|---|---|---|---|---|"]
    for (size, grp), (n, f, eng, sup) in agg.items():
        w = f"{f.washer[0]:g} × {f.washer[1]:g}" if f.washer else "–"
        host = {"insert": f"황동 인서트 M{f.d:g} in `{f.host}`", "tapped": f"탭 in `{f.host}`", "tapped_al": f"탭 in `{f.host}`",
                "plastic": f"직결(파일럿) in `{f.host}`", "nut": "M3 너트(위에서 넣는 홈)"}[f.kind]
        seat = f"`{f.seat}`" if f.seat else "(밀기 나사, 자리 없음)"
        L.append(f"| {size} | {n} | {grp} | {seat} | {w} | {host} | {eng:.1f} ({f.min_eng:.1f}) |")
    tot = {}
    for (size, _g), (n, *_r) in agg.items():
        tot[size] = tot.get(size, 0) + n
    L.append("\n합계: " + ", ".join(f"{k} ×{v}" for k, v in sorted(tot.items())) +
             f"; M3 너트 ×{sum(1 for f, *_ in rows if f.nut)}, M3 펜더 와셔 ×{sum(1 for f, *_ in rows if f.washer == WASHER_M3_FENDER)}, "
             f"M3 와셔 ×{sum(1 for f, *_ in rows if f.washer == WASHER_M3)}\n")
    return "\n".join(L)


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


def tip_arm():
    """Printed tip arm (PLA, one part): tip block under the load-cell free end, a 13 mm rib to +X
    and the plate that carries the AS5311 adapter board (2x M2 inserts, horizontal). It replaces
    the printed tip holder + aluminium flat bar + printed head adapter: the whole ball -> head path
    is one PLA part (DESIGN 6.6). The brass tube with the ceramic ball is pressed in from below
    between the two M4 x 14 that go up from counterbores into the load-cell free end."""
    x, y, z = HOLDER
    z0 = BALL_BOTTOM_Z + BALL_D / 2 + STYLUS_L
    zb = z0 - TIP_ARM_DROP
    h = box(-x / 2, x / 2, -y / 2, y / 2, zb, z0 + z)
    h = h.union(box(x / 2 - 1, ENC_ARM_X - 6 + 1, -4.0, 4.0, zb, z0 + 9.1))      # rib
    h = h.union(box(ENC_ARM_X - 6, ENC_ARM_X, -10, 10, zb, z0 + 9.1))            # head plate
    h = h.cut(cyl_z(STYLUS_TUBE[0], zb - 1, z0 + 5))                             # tube bore (FDM holes come out ~0.1 small: press fit)
    for yy in LC_FREE_HOLES:
        h = h.cut(cyl_z(4.5, zb - 1, z0 + z + 1, 0, yy))                         # M4 clearance
        h = h.cut(cyl_z(SCREW_M4[1] + 1.0, zb - 1, z0 + 4, 0, yy))             # head counterbore from below
    for yy in (-7.0, 7.0):
        h = h.cut(cyl_x(INSERT_M2, ENC_ARM_X - 4, ENC_ARM_X + 1, yy, z0 + 2.5))  # adapter board M2 inserts
    return h, z0


def z_carriage(zb):
    """Printed Z carriage (PA-CF; outside the position path): seats for 3 LM8UU (2 on the -X rod,
    1 on the +X rod), the anti-backlash T8 nut from the top (flange on the top face, 4x M3 into
    pilots, body and spring section in stepped bores), the load-cell fixed end under it (2x M4 x 14
    from the top, heads on an 8 mm floor at the bottom of 8.5 mm counterbores). The lead screw lies
    in the X-Z plane of the tip, so the press force adds no moment about Y (the tilt that the
    48 mm encoder arm turns into a Z error); a brass bias weight in a pocket at -X gives a
    constant moment that keeps the bushing play on one side at every force (DESIGN 6.6)."""
    x0, x1, y0, y1, hgt = CARRIAGE
    zt = zb + hgt
    c = box(x0, x1, y0, y1, zb, zt)
    for sx in (-1, 1):
        c = c.cut(cyl_z(LM8UU[0] + 0.05, zb - 1, zt + 1, sx * ZROD_X, ZROD_Y))
    fd, ft, bd, bl = NUT_T8
    sd, sl = NUT_T8_SPRING
    c = c.cut(cyl_z(bd + 0.3, zb - 1, zt + 1, LEAD_X, ZROD_Y))                    # body + lead screw clearance
    c = c.cut(cyl_z(sd + 0.6, zt - bl - sl - 0.5, zt - bl + 0.01, LEAD_X, ZROD_Y))  # spring section envelope
    r = NUT_T8_HOLES[0] / 2
    for k in range(4):
        a = math.radians(45 + 90 * k)
        c = c.cut(cyl_z(3.0, zt - NUT_T8_PILOT, zt + 1, LEAD_X + r * math.cos(a), ZROD_Y + r * math.sin(a)))  # pilots (print d2.6)
    for yy in LC_FIXED_HOLES:
        c = c.cut(cyl_z(4.5, zb - 1, zb + 8.01, 0, yy))                          # M4 clearance through the 8 mm floor
        c = c.cut(cyl_z(8.5, zb + 8, zt + 1, 0, yy))                             # head + key counterbore
    bx0, bx1, by0, by1, bh = BIAS_BRASS
    c = c.cut(box(bx0, bx1, by0, by1, zt - bh, zt + 1))                        # bias weight pocket
    return c


def z_moving_hw(zb):
    """Bought parts that ride with the carriage: 3 LM8UU, the anti-backlash T8 nut (flange with
    4x d3.4 on a 16 mm PCD on the top face, body and spring section below) and the brass bias
    weight (12 x 12 x 20 bar, glued in its pocket)."""
    zt = zb + CARRIAGE[4]
    od, ln = LM8UU
    b = tube_z(od, ZROD_D + 0.02, zb + 2, zb + 2 + ln, -ZROD_X, ZROD_Y)
    b = b.union(tube_z(od, ZROD_D + 0.02, zt - 2 - ln, zt - 2, -ZROD_X, ZROD_Y))
    b = b.union(tube_z(od, ZROD_D + 0.02, zb + (CARRIAGE[4] - ln) / 2, zb + (CARRIAGE[4] + ln) / 2, ZROD_X, ZROD_Y))
    fd, ft, bd, bl = NUT_T8
    sd, sl = NUT_T8_SPRING
    n = tube_z(fd, LEAD_D + 0.02, zt, zt + ft, LEAD_X, ZROD_Y)
    r = NUT_T8_HOLES[0] / 2
    for k in range(4):
        a = math.radians(45 + 90 * k)
        n = n.cut(cyl_z(NUT_T8_HOLES[1], zt - 1, zt + ft + 1, LEAD_X + r * math.cos(a), ZROD_Y + r * math.sin(a)))
    n = n.union(tube_z(bd, LEAD_D + 0.02, zt - bl, zt, LEAD_X, ZROD_Y))
    n = n.union(tube_z(sd, LEAD_D + 0.02, zt - bl - sl, zt - bl, LEAD_X, ZROD_Y))
    bx0, bx1, by0, by1, bh = BIAS_BRASS
    w = box(bx0, bx1, by0, by1, zt - bh, zt)
    return b, n, w


def _pinch(part, y0, y1, zc, z_open):
    """Rod pinch bolt geometry (M3 x 16 along -Y): clearance bore, head counterbore from the back
    face down to PINCH_SEAT_Y, drop-in nut slot open to z_open (the top face)."""
    na = 16.0 - 0.2 - NUT_M3[1]
    ny0, ny1 = PINCH_SEAT_Y - na - NUT_M3[1] - 0.15, PINCH_SEAT_Y - na + 0.15
    for sx in (-1, 1):
        x = sx * PINCH_X
        part = part.cut(cyl_y(3.4, y0 - 1, PINCH_SEAT_Y + 0.01, x, zc))
        part = part.cut(cyl_y(6.5, PINCH_SEAT_Y, y1 + 1, x, zc))
        part = part.cut(box(x - NUT_M3[0] / 2 - 0.15, x + NUT_M3[0] / 2 + 0.15, ny0, ny1,
                            zc - NUT_M3[0] / math.sqrt(3) - 0.15, z_open + 1))
    return part


def z_foot():
    """Printed Z foot (PETG) on the base: blind bores for the rod ends with pinch slots (M3 x 16
    along Y with drop-in nuts), a 608ZZ that guides the lower end of the lead screw, 4x M3 x 16 in
    20 mm counterbores into base inserts (clear of the rods, the 608 and the pinch bolts)."""
    x0, x1, y0, y1, zt = FOOT
    f = box(x0, x1, y0, y1, BASE_TOP_Z, zt)
    for sx in (-1, 1):
        f = f.cut(cyl_z(ZROD_D + 0.15, ZROD_Z0, zt + 1, sx * ZROD_X, ZROD_Y))
        xa, xb = sorted((sx * ZROD_X, sx * (x1 + 1)))
        f = f.cut(box(xa, xb, ZROD_Y - 0.6, ZROD_Y + 0.6, zt - 22, zt + 1))      # pinch slot
    f = _pinch(f, y0, y1, zt - 11, zt)
    f = f.cut(cyl_z(BRG_608[0] + 0.1, zt - BRG_608[2], zt + 1, LEAD_X, ZROD_Y))
    f = f.cut(cyl_z(10.0, BASE_TOP_Z + 2, zt, LEAD_X, ZROD_Y))
    for x, y in FOOT_SCREWS:
        f = f.cut(cyl_z(3.4, BASE_TOP_Z - 1, zt + 1, x, y)).cut(cyl_z(6.5, zt - 20, zt + 1, x, y))
    return f


def z_top():
    """Printed top bridge (PETG: the motor runs warm): rod tops with pinch slots (M3 x 16 along Y,
    drop-in nuts), hole for the lead screw, 4 posts (coupler space) under the NEMA17 face; the
    motor screws (M3 x 35) go up from 14 mm counterbores under the bridge."""
    x0, x1, y0, y1, z0, z1 = ZTOP
    t = box(x0, x1, y0, y1, z0, z1)
    for sx in (-1, 1):
        t = t.cut(cyl_z(ZROD_D + 0.15, z0 - 1, z1 + 1, sx * ZROD_X, ZROD_Y))
        xa, xb = sorted((sx * ZROD_X, sx * (x1 + 1)))
        t = t.cut(box(xa, xb, ZROD_Y - 0.6, ZROD_Y + 0.6, z0 - 1, z1 + 1))
    t = _pinch(t, y0, y1, (z0 + z1) / 2, z1)
    t = t.cut(cyl_z(12.0, z0 - 1, z1 + 1, LEAD_X, ZROD_Y))
    h = MOTOR_HOLES / 2
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = LEAD_X + sx * h, ZROD_Y + sy * h
            t = t.union(cyl_z(8.0, z1, z1 + COUPLER[1], x, y)).cut(cyl_z(3.4, z0 - 1, z1 + COUPLER[1] + 1, x, y))
            t = t.cut(cyl_z(6.5, z0 - 1, z0 + 14, x, y))
    return t


def strip_post(holder_z0):
    """Printed post (PLA) for the AS5311 strip: the strip is glued on its -X face (printed on the
    smooth PEI, so the face is flat), the post stands on the base next to the socket pedestal:
    socket and strip share one short all-PLA loop (DESIGN 6.6). 2x M3 through slots into base
    inserts set the strip-head gap with a shim."""
    xs = ENC_ARM_X + 1.6 + 1.1 + ENC_GAP + 1.5         # strip face + strip thickness
    t, hw = STRIP_POST
    top = holder_z0 + STRIP_Z[1] + 3
    p = box(xs, xs + t, -hw, hw, BASE_TOP_Z, top)
    p = p.union(box(xs, 76, -20, 20, BASE_TOP_Z, BASE_TOP_Z + 6))
    for yy in (-8.0, 8.0):
        g = W("XZ").polyline([(xs + t, BASE_TOP_Z + 6), (75.0, BASE_TOP_Z + 6), (xs + t, BASE_TOP_Z + 46)]).close().extrude(1.5, both=True)
        p = p.union(g.translate((0, yy, 0)))
    for yy in (-15.0, 15.0):
        p = p.cut(box(66, 72, yy - 1.7, yy + 1.7, BASE_TOP_Z - 1, BASE_TOP_Z + 7))
    return p, xs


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


def base():
    """Printed waffle base (PLA): 4 mm floor, 10 mm ribs, the socket pedestal (top = XY slide
    seat) with the 4 push-screw lugs, solid bosses under the Z foot and the strip post, and the 4
    main-board standoffs. Printed floor-down, no supports."""
    x0, x1, y0, y1 = BASE
    rh, rt, pitch = BASE_RIB
    zr = BASE_TOP_Z - rh
    b = box(x0, x1, y0, y1, zr - BASE_SKIN, zr)
    b = b.union(box(x0, x1, y0, y1, zr, BASE_TOP_Z).cut(box(x0 + 4, x1 - 4, y0 + 4, y1 - 4, zr - 1, BASE_TOP_Z + 1)))
    x = x0 + pitch
    while x < x1:
        b = b.union(box(x - rt / 2, x + rt / 2, y0, y1, zr, BASE_TOP_Z))
        x += pitch
    y = y0 + pitch
    while y < y1:
        b = b.union(box(x0, x1, y - rt / 2, y + rt / 2, zr, BASE_TOP_Z))
        y += pitch
    P = PEDESTAL
    ped_top = SEAT_TOP_Z - XY_SLIDE[1]
    b = b.union(box(-P, P, -P, P, zr, ped_top))
    fx0, fx1, fy0, fy1, _ = FOOT
    b = b.union(box(fx0, fx1, fy0, fy1, zr, BASE_TOP_Z))
    b = b.union(box(50, 78, -22, 22, zr, BASE_TOP_Z))                             # strip post boss
    lo, hi = XY_LUG
    for side, push, pull, (s0, s1) in XY_ADJ:
        if side == "-X":
            b = b.union(box(-hi, -lo, s0, s1, ped_top, XY_LUG_TOP_Z))
            b = b.cut(cyl_x(INSERT_M3, -hi - 1, -lo + 1, push, XY_PUSH_Z)).cut(cyl_x(XY_ADJ_HOLE, -hi - 1, -lo + 1, pull, XY_PUSH_Z))
        else:
            b = b.union(box(s0, s1, -hi, -lo, ped_top, XY_LUG_TOP_Z))
            b = b.cut(cyl_y(INSERT_M3, -hi - 1, -lo + 1, push, XY_PUSH_Z)).cut(cyl_y(XY_ADJ_HOLE, -hi - 1, -lo + 1, pull, XY_PUSH_Z))
    for x, y in XY_SLIDE_CLAMPS:
        b = b.cut(cyl_z(INSERT_M3, ped_top - 8, ped_top + 1, x, y))
    for x, y in FOOT_SCREWS:
        b = b.cut(cyl_z(INSERT_M3, BASE_TOP_Z - 6, BASE_TOP_Z + 1, x, y))
    for yy in (-15.0, 15.0):
        b = b.cut(cyl_z(INSERT_M3, BASE_TOP_Z - 6, BASE_TOP_Z + 1, 69, yy))
    bx, by = MAIN_BOARD_XY
    mx, my = MAIN_BOARD
    i = MAIN_BOARD_HOLE_INSET
    for x in (bx + i, bx + mx - i):
        for y in (by + i, by + my - i):
            b = b.union(cyl_z(7.0, zr, BASE_TOP_Z + 8, x, y)).cut(cyl_z(INSERT_M3, BASE_TOP_Z, BASE_TOP_Z + 9, x, y))
    return b


def xy_slide():
    """Printed XY slide (PLA) between the pedestal and the socket block, replacing the bought XY
    micrometer stage: loosen the 4 clamps, set X/Y with the opposed M3 push screws (0.5 mm pitch:
    1/36 turn = 14 um), clamp, re-check by contact depth (DESIGN 5.2). Brass inserts for the 4
    socket screws. Printed top face down (socket seat = bed face)."""
    sz, t = XY_SLIDE
    z0 = SEAT_TOP_Z - t
    p = box(-sz / 2, sz / 2, -sz / 2, sz / 2, z0, SEAT_TOP_Z)
    for x, y in XY_SLIDE_CLAMPS:
        p = p.cut(cyl_z(XY_ADJ_HOLE, z0 - 1, SEAT_TOP_Z + 1, x, y))
    for x, y in STAGE_SCREWS:
        p = p.cut(cyl_z(INSERT_M3, z0 - 1, SEAT_TOP_Z + 1, x, y))
    e = sz / 2
    for side, _push, pull, _span in XY_ADJ:                                     # pull-screw inserts in the slide edges
        if side == "-X":
            p = p.cut(cyl_x(INSERT_M3, -e - 0.5, -e + 7.0, pull, XY_PUSH_Z))
        else:
            p = p.cut(cyl_y(INSERT_M3, -e - 0.5, -e + 7.0, pull, XY_PUSH_Z))
    return p


def main_board():
    """Main board outline (pcb/main-board, 100 x 80) on 4 standoffs printed into the base, behind
    the Z axis, >= 100 mm from the sensor (TMC2209, buck inductor, 12 V motor currents)."""
    x, y = MAIN_BOARD
    bx, by = MAIN_BOARD_XY
    b = box(bx, bx + x, by, by + y, BASE_TOP_Z + 8, BASE_TOP_Z + 9.6)
    i = MAIN_BOARD_HOLE_INSET
    for hx in (bx + i, bx + x - i):
        for hy in (by + i, by + y - i):
            b = b.cut(cyl_z(3.2, BASE_TOP_Z + 7, BASE_TOP_Z + 11, hx, hy))       # pcb/main-board M3 holes
    return b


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
    """Ceramic (ZrO2 / Si3N4, G10) 2 mm ball glued on the end of a brass tube pressed into the tip
    arm; replaces the ruby CMM stylus. Non-magnetic like the ruby."""
    zc = BALL_BOTTOM_Z + BALL_D / 2
    ball = W("XY").sphere(BALL_D / 2).translate((0, 0, zc))
    tube = tube_z(STYLUS_TUBE[0], STYLUS_TUBE[1], zc + 0.45, zc + STYLUS_L + 5)
    return ball, tube


def buy_loadcell(z0):
    x, y, z = LOADCELL
    lc = box(-x / 2, x / 2, LOADCELL_Y0, LOADCELL_Y0 + y, z0, z0 + z)
    lc = lc.cut(box(-x / 2 - 1, x / 2 + 1, *LOADCELL_WINDOW, z0 + 2.5, z0 + z - 2.5))   # parallelogram window
    for yy in LC_FREE_HOLES + LC_FIXED_HOLES:
        lc = lc.cut(cyl_z(4.0, z0 - 1, z0 + z + 1, 0, yy))                       # M4 tapped (nominal d)
    return lc


def buy_z_static():
    """Bought Z parts that do not move: 2 rods, the lead screw, the 608ZZ, the coupler, the motor."""
    rods = cyl_z(ZROD_D, ZROD_Z0, ZROD_Z0 + ZROD_L, -ZROD_X, ZROD_Y).union(
        cyl_z(ZROD_D, ZROD_Z0, ZROD_Z0 + ZROD_L, ZROD_X, ZROD_Y))
    lead = cyl_z(LEAD_D, LEAD_Z0, LEAD_Z0 + LEAD_L, LEAD_X, ZROD_Y)
    od, idia, w = BRG_608
    brg = tube_z(od, idia + 0.02, FOOT[4] - w, FOOT[4], LEAD_X, ZROD_Y)
    z1 = ZTOP[5]
    coupler = tube_z(COUPLER[0], LEAD_D + 0.02, z1, z1 + COUPLER[1], LEAD_X, ZROD_Y)
    mx, my, mz = MOTOR_NEMA17
    zm = z1 + COUPLER[1]
    motor = box(LEAD_X - mx / 2, LEAD_X + mx / 2, ZROD_Y - my / 2, ZROD_Y + my / 2, zm, zm + mz)
    h = MOTOR_HOLES / 2
    for sx in (-1, 1):
        for sy in (-1, 1):
            motor = motor.cut(cyl_z(3.0, zm - 1, zm + 4.5, LEAD_X + sx * h, ZROD_Y + sy * h))   # M3 tapped, 4.5 deep
    return rods, lead, brg, coupler, motor


def buy_encoder(holder_z0, xs):
    head = box(ENC_ARM_X, ENC_ARM_X + 1.6, -10, 10, holder_z0 - 4, holder_z0 + 9.1)
    for yy in (-7.0, 7.0):
        head = head.cut(cyl_x(2.4, ENC_ARM_X - 1, ENC_ARM_X + 3, yy, holder_z0 + 2.5))
    chip = box(ENC_ARM_X + 1.6, ENC_ARM_X + 2.7, -2.5, 2.5, holder_z0 - 1, holder_z0 + 4)
    strip = box(xs - 1.5, xs, -5, 5, holder_z0 + STRIP_Z[0], holder_z0 + STRIP_Z[1])
    return head.union(chip), strip


# ------------------------------------------------------------------ 3D printing table
# rots: rotation(s) into print orientation [(axis, deg)]; walls / infill feed the gram estimate
Pr = namedtuple("Pr", "mat rots layer nozzle walls infill supports note")
_FLIP = [((1, 0, 0), 180)]
PRINT = {
    "made_base": Pr("PLA", [], 0.20, 0.4, 3, 0.15, "none",
                    "floor on the bed, ribs up; textured PEI ok; push-lug inserts are horizontal"),
    "made_xy_slide": Pr("PLA", _FLIP, 0.15, 0.4, 5, 0.40, "none", "socket seat (top face) on smooth PEI; pull-screw inserts are horizontal (slide edges)"),
    "made_z_foot": Pr("PETG", [], 0.20, 0.4, 4, 0.40, "none", "base face on the bed; 608ZZ press fit; rod pinch M3 x 16 + nuts in drop-in slots"),
    "made_z_top": Pr("PETG", [], 0.20, 0.4, 4, 0.40, "none", "bridge on the bed, motor posts up; PETG because the motor runs ~45 C; rod pinch M3 x 16 + nuts"),
    "made_z_carriage": Pr("PA-CF", [], 0.20, 0.4, 4, 0.50, "none",
                          "bottom on the bed (bushing bores vertical = round); dry the spool, hardened nozzle; PETG works too (DESIGN 6.6); T8 nut M3 pilots print d2.6"),
    "made_tip_arm": Pr("PLA", [], 0.10, 0.4, 6, 0.60, "none",
                       "bottom (ball end) on the bed; position path: PLA, not PA-CF (moisture growth); M4 counterbores from below, brass tube pressed"),
    "made_strip_post": Pr("PLA", [((0, 1, 0), -90)], 0.15, 0.4, 5, 0.40, "none",
                          "strip face on smooth PEI (flat strip seat); position path"),
    "made_plate_1p5": Pr("PLA", _FLIP, 0.10, 0.4, 3, 1.0, "none", "top face on smooth PEI; 15 layers; 4x M2.5 clearance"),
    "made_socket_block": Pr("PLA", _FLIP, 0.10, 0.4, 6, 0.40, "none",
                            "top face down; card datum = ironed top surface; 40 % gyroid; 2x d2 dowels pressed"),
    "made_card_carrier": Pr("PLA", [], 0.15, 0.4, 4, 0.40, "none (8 mm cable-groove bridge)", "flange on the bed; 2x M2.5 counterbored heads"),
    "made_index_plate": Pr("PLA", _FLIP, 0.15, 0.4, 4, 0.30, "none", "plate top on the bed, posts up"),
    "made_spring_clamp": Pr("PETG", [], 0.10, 0.4, 3, 1.0, "none", "flat; wire glued in the root groove"),
    "made_stub": Pr("PLA", _FLIP, 0.06, 0.2, 3, 1.0, "none", "top face on smooth PEI (ball contact); cross fit from the coupon set"),
}
# printed parts that are not in the assembly (calibration and coupons)
PRINT_ONLY = {
    "made_center_plug": Pr("PLA", [], 0.08, 0.4, 4, 1.0, "none", "tip alignment by contact depth (DESIGN 5.2)"),
}
DENSITY = {"PLA": 1.24, "PETG": 1.27, "PA-CF": 1.15}
SPEED = {"PLA": 1.0, "PETG": 0.8, "PA-CF": 0.6}     # relative to PLA
FLOW_MM3_S = 8.0                                     # average PLA flow at 0.4 / 0.2 mm on the H2D (walls + infill + moves)


def print_estimate(shape, pr):
    """Rough slicer-free estimate: shell (area x walls x line width) solid, the rest at the infill
    fraction; time from an average flow that scales with layer height and nozzle. +-40 %."""
    v = shape.val().Volume()
    a = shape.val().Area()
    line = 0.42 if pr.nozzle >= 0.4 else 0.22
    shell = min(v, 0.5 * a * pr.walls * line)        # half the area is top/bottom-ish, half walls
    printed = shell + pr.infill * (v - shell)
    grams = printed * DENSITY[pr.mat] / 1000.0
    flow = FLOW_MM3_S * (pr.layer / 0.2) * (pr.nozzle / 0.4) * SPEED[pr.mat]
    hours = printed / flow / 3600.0 + 0.05
    return grams, hours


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
    out["coupon_socket_onepiece"] = (socket_onepiece(), PRINT["made_socket_block"]._replace(note="plate + socket in one part"))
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

PUSH_GROUP = ["buy_ball_d2", "buy_stylus_tube", "made_tip_arm", "buy_as5311_head", "buy_loadcell_500g",
              "made_z_carriage", "buy_lm8uu_x3", "buy_t8_nut", "buy_bias_brass",
              "fst_lc_fixed", "fst_lc_free", "fst_nut_t8", "fst_as5311_m2"]
FASTENER_EXPLODE = {"fst_carrier_m25": -62, "fst_card_m2": -46, "fst_slide_clamp": -85, "fst_xy_push": -115, "fst_xy_pull": -115,
                    "fst_lc_fixed": 120, "fst_nut_t8": 120, "fst_lc_free": 75, "fst_as5311_m2": 75}
STEM_GROUP = ["buy_switch_stem", "buy_magnet_d4x2", "made_stub"]
SPRING_GROUP = ["made_spring_clamp", "buy_spring_wire", "buy_tip_ball_d1", "buy_index_pin"]
# parts of one bought item drawn as overlapping solids, or parts that touch by design at rest
SAME_ITEM = {frozenset(("buy_ball_d2", "buy_stylus_tube")), frozenset(("buy_spring_wire", "buy_tip_ball_d1"))}


def build(spring_angle=0.0):
    parts = {}  # name -> (shape, colour key, kind, explode dz)
    housing, stem = buy_switch()
    arm, hz0 = tip_arm()
    lc_z0 = hz0 + HOLDER[2]
    car_z0 = lc_z0 + LOADCELL[2]
    post, xs = strip_post(hz0)
    ball, tube = buy_stylus()
    enc_head, strip = buy_encoder(hz0, xs)
    rods, lead, brg, coupler, motor = buy_z_static()
    bushings, nut, bias = z_moving_hw(car_z0)
    clamp, wire, tball, pin = spring_set(spring_angle)

    P = parts
    P["made_base"] = (base(), "print", "printed", -115)
    P["made_xy_slide"] = (xy_slide(), "print", "printed", -85)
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
    P["buy_ball_d2"] = (ball, "ruby", "buy", 60)
    P["buy_stylus_tube"] = (tube, "metal", "buy", 60)
    P["made_tip_arm"] = (arm, "print", "printed", 75)
    P["buy_as5311_head"] = (enc_head, "pcb", "buy", 75)
    P["buy_as5311_strip"] = (strip, "strip", "buy", 0)
    P["made_strip_post"] = (post, "print", "printed", 0)
    P["buy_loadcell_500g"] = (buy_loadcell(lc_z0), "buy", "buy", 90)
    P["made_z_carriage"] = (z_carriage(car_z0), "print", "printed", 120)
    P["buy_lm8uu_x3"] = (bushings, "metal", "buy", 120)
    P["buy_t8_nut"] = (nut, "metal", "buy", 120)
    P["buy_bias_brass"] = (bias, "metal", "buy", 120)
    P["buy_z_rods_d8"] = (rods, "metal", "buy", 0)
    P["buy_t8_lead_screw"] = (lead, "metal", "buy", 0)
    P["buy_608zz"] = (brg, "metal", "buy", 0)
    P["buy_coupler_5x8"] = (coupler, "metal", "buy", 0)
    P["buy_motor_nema17"] = (motor, "motor", "buy", 0)
    P["made_z_foot"] = (z_foot(), "print", "printed", 0)
    P["made_z_top"] = (z_top(), "print", "printed", 0)
    P["made_main_board"] = (main_board(), "pcb", "pcb", 0)
    meta = {"holder_z0": hz0, "loadcell_z0": lc_z0, "carriage_z0": car_z0, "strip_x": xs}
    meta["fasteners"] = fastener_specs(meta)
    for n, sh in fastener_groups(meta["fasteners"]).items():
        P[n] = (sh, "metal", "buy", FASTENER_EXPLODE.get(n, 0))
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
           "buy_u2_tmag5273", "buy_switch_housing", "buy_switch_stem", "buy_magnet_d4x2", "made_stub", "buy_ball_d2",
           "buy_stylus_tube", "made_tip_arm", "made_xy_slide", "buy_loadcell_500g", "made_index_plate"]


def sensor_dist(b):
    dx = max(b.xmin, -b.xmax, 0); dy = max(b.ymin, -b.ymax, 0); dz = max(b.zmin - SENSOR_DIE_Z, SENSOR_DIE_Z - b.zmax, 0)
    return math.sqrt(dx * dx + dy * dy + dz * dz)


CTE = {"PLA": 68e-6, "switch": 100e-6}    # 1/K; switch housing / stem plastics (POM / PC / nylon, assumed)


def thermal_mismatch(meta):
    """Uniform warm-up of the position loop (um/K). Both sides start on the base top:
    strip side = strip post (PLA) up to the head reading height; switch side = pedestal + slide +
    socket block + plate (PLA) to Z 0, the switch + stub to the stub top, the tip arm (PLA) from the
    ball up to the reading height. Positive = the strip rises more than the tip (reads deeper)."""
    z_read = meta["holder_z0"] + 1.5
    strip = (z_read - BASE_TOP_Z) * CTE["PLA"]
    tip = (0 - BASE_TOP_Z) * CTE["PLA"] + STUB_TOP_Z * CTE["switch"] + (z_read - STUB_TOP_Z) * CTE["PLA"]
    return (strip - tip) * 1000.0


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
    z_stage = SEAT_TOP_Z
    if abs(bb("made_card_carrier").zmin - z_stage) > 1e-6:
        fails.append("carrier flange underside not on the XY slide top")
    for n in ("fst_carrier_m25", "fst_card_m2"):
        if bb(n).zmin < z_stage + 0.1:
            fails.append(f"{n}: head reaches below the flange underside (would sit on the slide)")
    if len(CARRIER_SCREWS) != 2:
        fails.append("DESIGN 6.2 holds the carrier with 2 M2.5 screws")
    blk = parts["made_socket_block"][0]
    c = CARD_SIZE / 2
    ring_probe = box(-c + 0.5, c - 0.5, -c + 0.5, c - 0.5, PCB_TOP_Z, PCB_TOP_Z + 0.2).cut(
        box(-SWITCH_POCKET / 2, SWITCH_POCKET / 2, -SWITCH_POCKET / 2, SWITCH_POCKET / 2, PCB_TOP_Z - 1, PCB_TOP_Z + 1))
    if blk.intersect(ring_probe).val().Volume() < 0.5 * ring_probe.val().Volume():
        fails.append("datum ring above the card missing")
    sweep = box(-c, c, -c, c, SEAT_TOP_Z - 5, PCB_TOP_Z - 0.01)
    if blk.intersect(sweep).val().Volume() > 1e-3:
        fails.append("card cannot be inserted from below (block material in the card path)")
    for x, y in CARD_SCREWS + CARD_DOWELS:
        if not (SWITCH_POCKET / 2 + 0.6 < max(abs(x), abs(y)) and max(abs(x), abs(y)) + 1.1 < c):
            fails.append(f"card screw/dowel at ({x}, {y}) not in the datum ring")
    if PEG_X + PEG_HOLE_CARD / 2 > SWITCH_POCKET / 2:
        fails.append("KS-20 peg holes outside the switch opening")
    ball = bb("buy_ball_d2")
    if abs(ball.center.x) > 1e-6 or abs(ball.center.y) > 1e-6:
        fails.append("ball not on the switch axis")
    if abs(ball.zmin - (STUB_TOP_Z + HOME_CLEAR)) > 1e-3:
        fails.append("ball home clearance")
    if MAGNET_BOTTOM_REST_Z - TRAVEL <= HOUSING_BOTTOM_Z + 0.6:
        fails.append("magnet hits the housing floor at bottom-out")
    if STUB_BOTTOM_Z - TRAVEL <= HOUSING_TOP_Z:
        fails.append("stub hits housing at bottom-out")
    # magnetic keep-out (DESIGN 3.7): motor >= 100 mm, moving steel (LM8UU) >= 60 mm at the lowest
    # pose, encoder head >= 40 mm
    dist = sensor_dist(bb("buy_motor_nema17"))
    if dist < 100:
        fails.append(f"Z motor only {dist:.0f} mm from the sensor")
    low = bbox(parts["buy_lm8uu_x3"][0].translate((0, 0, -(HOME_CLEAR + TRAVEL))))
    meta["lm8uu_dist"] = sensor_dist(low)
    if meta["lm8uu_dist"] < 60:
        fails.append(f"moving steel (LM8UU) only {meta['lm8uu_dist']:.0f} mm from the sensor at bottom-out")
    meta["motor_dist"] = dist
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
            ob = bbox(print_oriented(sh, PRINT[n].rots))
            if ob.xlen > PRINT_BED[0] or ob.ylen > PRINT_BED[1] or ob.zlen > PRINT_BED[2]:
                fails.append(f"{n} does not fit the print bed ({ob.xlen:.0f} x {ob.ylen:.0f} x {ob.zlen:.0f})")
        if kind not in ("printed", "stock", "pcb", "buy"):
            fails.append(f"{n}: unknown kind {kind}")
    # the socket block datum surfaces face the right way in print orientation
    ob = print_oriented(parts["made_socket_block"][0], PRINT["made_socket_block"][1])
    obb = bbox(ob)
    if abs(obb.zlen - (SOCKET_BLOCK_TOP_Z - SEAT_TOP_Z)) > 1e-6:
        fails.append("socket block print orientation lost its height")
    # the strip seat of the post is the bed face in print orientation (flat strip)
    op = print_oriented(parts["made_strip_post"][0], PRINT["made_strip_post"].rots)
    bed = op.faces("<Z").val()
    if abs(bbox(op).zlen - (bb("made_strip_post").xmax - meta["strip_x"])) > 1e-6 or \
            bed.Area() < STRIP_POST[1] * 2 * (bb("made_strip_post").zmax - BASE_TOP_Z) - 1.0:
        fails.append("strip post: strip face is not on the bed in print orientation")
    # the strip covers the head chip over the whole travel (bottom-out .. wobble retract), 3 mm margin
    st = bb("buy_as5311_strip")
    hz0 = meta["holder_z0"]
    lo_chip, hi_chip = hz0 - 1 - (HOME_CLEAR + TRAVEL), hz0 + 4 + Z_RETRACT_WOBBLE
    if st.zmin > lo_chip - 3 or st.zmax < hi_chip + 3:
        fails.append(f"AS5311 strip {st.zmin:.1f}..{st.zmax:.1f} does not cover the chip travel {lo_chip:.1f}..{hi_chip:.1f} (+-3)")
    # Z rods inside the foot and the top bridge, lead screw in the coupler and the 608
    if ZROD_Z0 < BASE_TOP_Z or ZROD_Z0 + ZROD_L > ZTOP[5] + 1e-6:
        fails.append("Z rods do not end inside the foot / top bridge")
    if not (LEAD_Z0 < FOOT[4] - BRG_608[2] and ZTOP[5] + 5 < LEAD_Z0 + LEAD_L < ZTOP[5] + COUPLER[1] - 5):
        fails.append("lead screw does not reach through the 608 and into the coupler")
    # the press force (x = 0) and the nut force are in one X-Z line: no force-dependent moment
    # about Y; the bias weight sits at -X, clear of the bushing seats
    if abs(LEAD_X) > 0.5:
        fails.append("lead screw not in the tip's X-Z plane (press force would tilt the encoder arm)")
    bx0, bx1, by0, by1, _ = BIAS_BRASS
    if not bx1 < 0 or (bx0 + bx1) / 2 > -15:
        fails.append("bias weight not on the -X side")
    # thermal: socket side and strip side rise from the same base; plastic-path mismatch (um/K)
    meta["thermal_um_per_K"] = thermal_mismatch(meta)
    if abs(meta["thermal_um_per_K"]) > 1.0:
        fails.append(f"position loop thermal mismatch {meta['thermal_um_per_K']:.2f} um/K > 1.0")
    # fasteners: engagement, thread host, head seat, hex-key access (home pose); collisions are in
    # the pose loop below (every fastener solid is a part there)
    ff, rows = fastener_checks(meta["fasteners"], posed(parts))
    fails += ff
    meta["fastener_rows"] = rows
    report = {"poses": 0}
    if poses:
        for name, push, travel, spring in pose_list():
            sh = posed(parts, push, travel, spring)
            for a, b2, v in interference(sh):
                ok = False
                if {a, b2} == {"buy_ball_d2", "made_stub"} and push >= HOME_CLEAR:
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


def insert_counts(specs):
    """Heat-set inserts per printed part, counted from the fastener model."""
    c = {}
    for f in specs:
        if f.kind == "insert":
            k = c.setdefault(f.host, {})
            k[f"M{f.d:g}"] = k.get(f"M{f.d:g}", 0) + 1
    return c


def print_table(rows):
    L = ["# 3D 프린트 부품 (rig.py가 생성)\n",
         "Bambu H2D, FDM. STL은 `out/stl/`에 **프린트 방향 그대로**(바닥면 Z = 0) 저장됩니다. 인서트는 황동 열압입(M2 ⌀3.2, M2.5 ⌀3.6, M3 ⌀4.0 구멍). "
         "g과 시간은 STL 부피에서 낸 **추정**입니다(벽 × 선폭 0.42 mm는 꽉 차게, 나머지는 채움 비율, 평균 유량 8 mm³/s @ 0.4/0.2 mm를 층 높이와 재료로 줄임; 슬라이서 값 아님, ±40 %). "
         "모든 부품이 서포트 없이 프린트되도록 방향을 정했습니다.\n",
         "| 부품 | 재료 | 노즐 mm | 층 mm | 벽 | 채움 | 서포트 | 크기 (프린트 방향) mm | g | h | 메모 |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    tot = {}
    for n, pr, size, g, h in rows:
        grp = "coupons" if n.startswith("coupons/") else "bench"
        t = tot.setdefault(grp, [0.0, 0.0, {}])
        t[0] += g
        t[1] += h
        t[2][pr.mat] = t[2].get(pr.mat, 0.0) + g
        L.append(f"| `{n}` | {pr.mat} | {pr.nozzle} | {pr.layer} | {pr.walls} | {pr.infill * 100:.0f} % | {pr.supports} | {size} | {g:.1f} | {h:.1f} | {pr.note} |")
    for grp, label in (("bench", "벤치 부품 합계(쿠폰 제외)"), ("coupons", "쿠폰 합계")):
        if grp in tot:
            g, h, mats = tot[grp]
            m = ", ".join(f"{k} {v:.0f} g" for k, v in sorted(mats.items()))
            L.append(f"| **{label}** | {m} |  |  |  |  |  |  | **{g:.0f}** | **{h:.1f}** |  |")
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
        "thermal_mismatch_um_per_K": meta.get("thermal_um_per_K"),
        "motor_to_sensor_mm": meta.get("motor_dist"), "lm8uu_to_sensor_mm_bottom_out": meta.get("lm8uu_dist"),
        "fasteners_checked": len(meta.get("fastener_rows", [])),
        "min_engagement_margin_mm": min((e - f.min_eng for f, e, _s in meta.get("fastener_rows", [])), default=None),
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
            pr = PRINT[n]
            o = print_oriented(shape, pr.rots)
            cq.exporters.export(o, os.path.join(OUT, "stl", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
            b = bbox(o)
            ic = insert_counts(meta["fasteners"]).get(n)
            if ic:
                pr = pr._replace(note=pr.note + "; brass inserts (from the fastener model): " + ", ".join(f"{k} ×{v}" for k, v in sorted(ic.items())))
            rows.append((n, pr, f"{b.xlen:.0f} × {b.ylen:.0f} × {b.zlen:.1f}", *print_estimate(shape, pr)))
        if kind in ("stock", "pcb", "printed"):
            cq.exporters.export(shape, os.path.join(OUT, "step", n + ".step"))
    extra = {"made_center_plug": center_plug()}
    for n, pr in PRINT_ONLY.items():
        o = print_oriented(extra[n], pr.rots)
        cq.exporters.export(o, os.path.join(OUT, "stl", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
        b = bbox(o)
        rows.append((n, pr, f"{b.xlen:.0f} × {b.ylen:.0f} × {b.zlen:.1f}", *print_estimate(extra[n], pr)))
    for n, (shape, pr) in coupons().items():
        o = print_oriented(shape, pr.rots)
        cq.exporters.export(o, os.path.join(OUT, "stl", "coupons", n + ".stl"), tolerance=0.01, angularTolerance=0.1)
        b = bbox(o)
        rows.append((f"coupons/{n}", pr, f"{b.xlen:.0f} × {b.ylen:.0f} × {b.zlen:.1f}", *print_estimate(shape, pr)))
    with open(os.path.join(OUT, "print_table.md"), "w") as f:
        f.write(print_table(rows))
    with open(os.path.join(OUT, "fasteners.md"), "w") as f:
        f.write(fastener_table(meta["fastener_rows"]))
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
