#!/usr/bin/env python3
"""Build the switch-bench boards from their schematics: outline, stackup, footprints, nets,
placement, net classes, rule areas, planes.  Routing follows (route_pcb.py).

  sensor-card   22 x 22 x 1.2 mm, 2 layers.  TOP: only U1 at the switch centre (KS-20 housing sits
                there); BOTTOM: U2 (coaxial), EEPROM, decoupling, vertical JST-SH (cable down).
                The 16..22 mm square ring is the datum ring (clamped against the printed socket):
                copper keep-out and solder-mask opening on both sides.
  main-board    100 x 80 mm, 4 layers (JLC04161H-7628: F.Cu / In1 GND / In2 +3V3 / B.Cu).

Placement is explicit for every IC and connector; passives go next to the pin they serve
(ANCHOR) or next to the pads they connect to (greedy search), so the result is deterministic.
Coordinates are board-local mm: origin at the board centre (card) or top-left corner (main
board), +x right, +y down (KiCad view from the top).

usage: python3 tools/build_pcb.py sensor-card|main-board      (from pcb/)
"""
import copy
import json
import math
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCBDIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from parts import lcsc_for  # noqa: E402

FPDIR = os.environ.get("KICAD9_FOOTPRINT_DIR", "/usr/share/kicad/footprints")
LIB = "switchbench"
mm = pcbnew.FromMM
OX, OY = 100.0, 100.0          # board-local -> KiCad mm offset


def fp_libdir(lib):
    return os.path.join(PCBDIR, "lib", lib + ".pretty") if lib == LIB else os.path.join(FPDIR, lib + ".pretty")


def P(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# ====================================================================== board configs
CARD = dict(
    name="sensor-card", layers=2, thickness=1.2,
    outline=(-11.0, -11.0, 11.0, 11.0),
    # ref: (x, y, rot, side)
    fixed={
        "U1": (0.0, 0.0, 0, "F"),                    # KS-20 centre (U1 pads + peg holes in one footprint)
        "U2": (0.0, 0.0, 90, "B"),                   # coaxial with U1, bottom
        "J1": (0.0, 5.0, 180, "B"),                  # vertical JST-SH, cable down through the carrier slot
        "U3": (0.0, -4.6, 90, "B"),                  # EEPROM
        # holes (CAD +y = KiCad -y): dowels CAD (-9.5, 9.5), (9.5, -9.5); M2 CAD (9.5, 9.5), (-9.5, -9.5)
        "H1": (-9.5, -9.5, 0, "F"), "H2": (9.5, 9.5, 0, "F"),
        "H3": (9.5, -9.5, 0, "F"), "H4": (-9.5, 9.5, 0, "F"),
    },
    anchor={"C1": ("U2", "4", 0, "B"), "C2": ("U2", "4", 0, "B"), "C3": ("U3", "4", 0, "B")},
    # the greedy placer stays inside the inner 16 x 16 mm and away from the peg holes (bottom side)
    place_area=(-7.7, -7.7, 7.7, 7.7),
    keepout=[(-6.3, -1.2, -3.85, 1.2), (3.85, -1.2, 6.3, 1.2)],
    default_side="B",
)

W, H = 100.0, 80.0
MAIN = dict(
    name="main-board", layers=4, thickness=1.6, rev="0.3",
    outline=(0.0, 0.0, W, H),
    fixed={
        # left edge: USB-C (opening to the edge)
        "J3": (3.65, 14.0, 270, "F"),
        # right edge, top: 12 V terminal (wire entry to the edge) next to the motor driver, so the motor
        # current loop J1 -> U8 -> U6 -> J4 stays in the top-right corner, away from J10 / U7 (bottom left)
        "J1": (94.8, 10.5, 270, "F"),
        # top edge: SWD, AS5311, link header
        "J2": (36.0, 3.2, 90, "F"), "J5": (56.0, 4.9, 90, "F"), "J9": (76.0, 3.6, 90, "F"),
        # right edge: motor, e-stop, limits
        "J4": (95.5, 29.6, 90, "F"), "J6": (95.5, 39.0, 90, "F"),
        "J7": (95.5, 51.0, 90, "F"), "J8": (95.5, 64.0, 90, "F"),
        # bottom edge: load cell, sensor card (right angle, mouth to the edge), NTC
        "J10": (38.0, 76.0, 0, "F"), "J11": (62.0, 76.6, 0, "F"), "J12": (78.0, 76.0, 0, "F"),
        # ICs
        "U4": (48.0, 34.0, 0, "F"),        # MCU
        "Y1": (35.0, 33.5, 0, "F"),        # straight left of PF0/PF1 (pins 5, 6)
        "D6": (36.0, 23.0, 0, "F"), "R6": (36.0, 26.0, 0, "F"),     # status LED clear of the pin 1-7 escape
        "U6": (80.0, 33.0, 270, "F"),      # TMC2209: motor-output row (pins 22-28) towards J4
        "U7": (40.0, 63.0, 0, "F"),        # ADS1220
        "U5": (12.0, 14.0, 90, "F"),       # USB ESD
        "U1": (17.0, 46.0, 0, "F"), "L1": (25.0, 46.0, 0, "F"),     # buck
        "U2": (20.0, 26.0, 0, "F"), "U3": (20.0, 33.0, 0, "F"),     # LDOs
        # 12 V input: F1 -> D2 (input TVS) -> U8 eFuse (IN on top, OUT at the bottom towards U6)
        "F1": (86.0, 10.5, 180, "F"), "D2": (86.0, 15.0, 0, "F"), "U8": (74.0, 13.0, 270, "F"),
        # U8 support parts at their pins (U8 rot 270: IN 1/2, UVLO 3, OVP 5, RTN 8 on the top row, y 10.14;
        # ILIM 11, dVdT 12, OUT 15/16 on the bottom row, y 15.86)
        "C45": (78.5, 10.14, 0, "F"), "C44": (81.75, 7.8, 90, "F"),        # IN: 100 nF, 1 uF 100 V 1206
        "R29": (74.3, 7.9, 180, "F"),                                       # UVLO 3 / OVP 5 ladder tap
        "R28": (78.5, 7.8, 180, "F"),                                       # ladder top: VIN_F pad towards C44
        "R31": (72.9, 18.4, 270, "F"), "C46": (74.5, 18.4, 270, "F"),      # ILIM, dVdT
        # TMC2209 right column (U6 rot 270, x 82.45): VS 28 (y 31.5), BRB 27, OB1 26, OA1 24, BRA 23, VS 22
        # (y 34.5).  VS caps at the two corners, sense resistors above / below, a 2.5 mm lane between them
        # for OB1 / OA1 to J4
        "C32": (79.75, 28.8, 180, "F"),    # charge pump 22 nF: pad 1 over CPO (pin 4), pad 2 over CPI (pin 5)
        "C47": (84.25, 28.5, 0, "F"), "C30": (90.0, 29.5, 90, "F"), "R12": (86.0, 30.6, 0, "F"),
        "R11": (86.0, 35.4, 0, "F"), "C28": (84.25, 37.5, 0, "F"), "C29": (90.0, 36.6, 270, "F"),
        "D1": (78.3, 20.6, 270, "F"),      # SS34 across +12V at the eFuse OUT pins (TPS2660 12.1)
        "C1": (83.0, 22.5, 0, "F"),        # 330 uF THT bulk right above the TMC2209 VS pins (22, 28), 6 mm
        "D3": (30.0, 38.0, 0, "F"), "D4": (14.0, 22.0, 0, "F"),
        # rev 0.3: VBUS soft start between the USB-C / ESD and D4's anode (pad 2, right), CT cap at pin 4
        "U9": (17.4, 16.6, 0, "F"), "C48": (17.4, 19.5, 180, "F"),
        "H1": (3.5, 3.5, 0, "F"), "H2": (W - 3.5, 3.5, 0, "F"), "H3": (3.5, H - 3.5, 0, "F"),
        "H4": (W - 3.5, H - 3.5, 0, "F"),
    },
    # sense resistors at the TMC2209 BRA / BRB pins (decoupling anchors come from DECOUPLE below)
    anchor={},
    # gap from the pin to the anchored part: fan-out via (route_pcb.py) between them
    place_area=(0.6, 0.6, W - 0.6, H - 0.6),
    anchor_gap=3.5,
    keepout=[],
    default_side="F",
)
CONFIGS = {"sensor-card": CARD, "main-board": MAIN}

# decoupling and protection parts, bound by reference to the IC pin they serve (rev 0.1 picked "the first free
# capacitor on the pin's net", which put e.g. the buck input caps next to the MCU).  Order = placement order:
# the high-frequency 100 nF goes first and gets the closest spot, the bulk ceramics next to it.
# build_pcb.py checks that every part shares a net with its pin; tools/check_layout.py checks the distances.
DECOUPLE = {
    "main-board": {
        # U1 TPS54202: VIN pin 3 (100 nF first, then 2 x 10 uF), BOOT
        "C4": ("U1", "3"), "C2": ("U1", "3"), "C3": ("U1", "3"), "C5": ("U1", "6"),
        # LDOs: input 1 uF, output 100 nF + 4.7 uF
        "C9": ("U2", "1"), "C11": ("U2", "5"), "C10": ("U2", "5"),
        "C12": ("U3", "1"), "C14": ("U3", "5"), "C13": ("U3", "5"),
        # MCU: VDD 16 / 32 / 48 / 64, 4.7 uF at 64, VBAT 1, VREF+ 28 (100 nF), VDDA 29 (1 uF), NRST 7
        "C15": ("U4", "16"), "C16": ("U4", "32"), "C17": ("U4", "48"), "C18": ("U4", "64"), "C19": ("U4", "64"),
        "C20": ("U4", "1"), "C22": ("U4", "28"), "C21": ("U4", "29"), "C23": ("U4", "7"),
        "C24": ("Y1", "1"), "C25": ("Y1", "3"),
        "C27": ("U5", "5"),
        # TMC2209: VS 22 (100 nF + 10 uF) and VS 28 (100 nF + 10 uF), VCP, CPO/CPI, 5VOUT, VCC_IO
        # (VS bypass C47 / C30 at pin 28, C28 / C29 at pin 22 and the sense resistors R12 / R11 are fixed
        # around the motor-output column, see MAIN["fixed"]; checked through NEAR)
        "C31": ("U6", "6"), "C33": ("U6", "8"), "C34": ("U6", "15"),       # (C32: fixed, CPO 4 / CPI 5)
        "D7": ("U6", "22"),                                   # +12V braking shunt at the bridge supply
        # ADS1220: AVDD 12 (100 nF), REFP0 9 (1 uF), DVDD 13 (100 nF)
        "C38": ("U7", "12"), "C39": ("U7", "9"), "C40": ("U7", "13"),
        # TPS26600: IN 1/2 (100 nF, 1 uF), dVdT 12, ILIM 11, OUT Schottky (TPS2660 12.1: close to OUT / GND)
        # (C44, C45, C46, R29, R31, D1 are fixed next to U8, see MAIN["fixed"]; checked through NEAR)
    },
}
# second pins for parts whose both pads serve the same IC (pre-wired and checked like DECOUPLE)
SECOND = {"main-board": [("C32", "U6", "5")]}           # TMC2209 charge pump: CPO 4 and CPI 5
# fixed parts whose distance to a pin tools/check_layout.py also checks
NEAR = {"main-board": {"C32": ("U6", "4"), "C47": ("U6", "28"), "C30": ("U6", "28"), "R12": ("U6", "27"), "R11": ("U6", "23"),
                        "C28": ("U6", "22"), "C29": ("U6", "22"), "C45": ("U8", "1"), "C44": ("U8", "2"), "R28": ("U8", "1"), "R29": ("U8", "3"), "C46": ("U8", "12"),
                        "R31": ("U8", "11"), "D1": ("U8", "16")}}


# ====================================================================== netlist
def export_netlist(sch, path):
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml", "-o", path, sch],
                   check=True, stdout=subprocess.DEVNULL)
    root = ET.parse(path).getroot()
    comps = {}
    for c in root.iter("comp"):
        sp = c.find("sheetpath")
        comps[c.get("ref")] = dict(
            value=c.findtext("value"), fp=c.findtext("footprint"),
            path=sp.get("tstamps") + c.findtext("tstamps" if c.find("tstamps") is not None else "tstamp"),
            dnp=any(p.get("name") == "dnp" for p in c.iter("property")))
    pads = {}
    for n in root.iter("net"):
        for node in n.iter("node"):
            pads[(node.get("ref"), node.get("pin"))] = n.get("name")
    return comps, pads


# ====================================================================== project file
NETCLASS_RULES = {
    "sensor-card": [("Power", ["+3V3A", "GND"])],
    "main-board": [
        ("HighCurrent", ["/Power/VIN_*"]),
        # motor / sense / VS nets end on 0.25 mm QFN-28 pads at 0.5 mm pitch: 0.3 mm tracks (about 1 A rms
        # on 1 oz outer copper for a 10 K rise; the Z motor runs well below that, see pcb/README.md)
        ("Motor", ["+12V", "/Motion/MOT_*", "/Motion/TMC_BR*", "/Motion/TMC_VCP"]),
        # full hierarchical names: rev 0.2 had "VBUS" / "USB_D*", which matched nothing (/MCU/VBUS, /MCU/USB_D*)
        ("Power", ["+5V", "+3V3", "+3V3A", "/Power/+5V_BUCK", "/Power/BUCK_SW", "/MCU/VBUS", "VBUS_SW", "/Motion/TMC_5V"]),
        ("USB", ["/MCU/USB_D*"]),
    ],
}


def nc(name, track, clearance, via=(0.6, 0.3), dp=(0.2, 0.25), prio=0):
    return {"bus_width": 12, "clearance": clearance, "diff_pair_gap": dp[1], "diff_pair_via_gap": 0.25,
            "diff_pair_width": dp[0], "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "name": name, "pcb_color": "rgba(0, 0, 0, 0.000)", "priority": prio,
            "schematic_color": "rgba(0, 0, 0, 0.000)", "track_width": track,
            "via_diameter": via[0], "via_drill": via[1], "wire_width": 6}


def project_file(board_name):
    """.kicad_pro from project_template.kicad_pro (the latency board's JLC rule set, copied), own net classes."""
    d = json.load(open(os.path.join(HERE, "project_template.kicad_pro")))
    d["meta"]["filename"] = board_name + ".kicad_pro"
    d["erc"]["erc_exclusions"] = []
    d["sheets"] = []
    d["board"]["design_settings"]["drc_exclusions"] = []
    ns = d["net_settings"]
    if board_name == "sensor-card":
        ns["classes"] = [nc("Default", 0.2, 0.15, via=(0.5, 0.3), prio=2147483647), nc("Power", 0.3, 0.15, via=(0.5, 0.3), prio=0)]
    else:
        ns["classes"] = [nc("Default", 0.2, 0.15, prio=2147483647),
                         nc("HighCurrent", 0.8, 0.18, via=(0.8, 0.4), prio=0),
                         nc("Power", 0.4, 0.15, prio=1),
                         nc("Motor", 0.3, 0.15, prio=3),
                         nc("USB", 0.2, 0.15, dp=(0.2, 0.15), prio=2)]
    ns["netclass_patterns"] = [{"netclass": c, "pattern": p} for c, pats in NETCLASS_RULES[board_name] for p in pats]
    ns["netclass_assignments"] = None
    bd = d["board"]["design_settings"]
    bd["rules"].update({
        "min_clearance": 0.127, "min_track_width": 0.127, "min_via_diameter": 0.45,
        "min_through_hole_diameter": 0.2, "min_via_annular_width": 0.075, "min_hole_clearance": 0.2,
        "min_hole_to_hole": 0.25, "min_copper_edge_clearance": 0.3, "min_silk_clearance": 0.0,
    })
    # tools/silk.py trims footprint silk that collides with pads / other silk / the edge, so those
    # footprints differ from the library on purpose
    bd.setdefault("rule_severities", {})["lib_footprint_mismatch"] = "ignore"
    bd["track_widths"] = [0.0, 0.2, 0.3, 0.4, 0.8]
    bd["via_dimensions"] = [{"diameter": 0.0, "drill": 0.0}, {"diameter": 0.5, "drill": 0.3},
                            {"diameter": 0.6, "drill": 0.3}, {"diameter": 0.8, "drill": 0.4}]
    return d


# ====================================================================== empty board
LAYERS2 = """	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
"""
LAYERS4 = """	(layers
		(0 "F.Cu" signal)
		(4 "In1.Cu" power)
		(6 "In2.Cu" power)
		(2 "B.Cu" signal)
"""
LAYERS_USER = """		(9 "F.Adhes" user "F.Adhesive")
		(11 "B.Adhes" user "B.Adhesive")
		(13 "F.Paste" user)
		(15 "B.Paste" user)
		(5 "F.SilkS" user "F.Silkscreen")
		(7 "B.SilkS" user "B.Silkscreen")
		(1 "F.Mask" user)
		(3 "B.Mask" user)
		(17 "Dwgs.User" user "User.Drawings")
		(19 "Cmts.User" user "User.Comments")
		(21 "Eco1.User" user "User.Eco1")
		(23 "Eco2.User" user "User.Eco2")
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(29 "B.CrtYd" user "B.Courtyard")
		(35 "F.Fab" user)
		(33 "B.Fab" user)
	)
"""
STACKUP4 = """		(stackup
			(layer "F.SilkS" (type "Top Silk Screen"))
			(layer "F.Paste" (type "Top Solder Paste"))
			(layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "prepreg") (thickness 0.2104) (material "7628") (epsilon_r 4.4) (loss_tangent 0.02))
			(layer "In1.Cu" (type "copper") (thickness 0.0152))
			(layer "dielectric 2" (type "core") (thickness 1.065) (material "FR4") (epsilon_r 4.6) (loss_tangent 0.02))
			(layer "In2.Cu" (type "copper") (thickness 0.0152))
			(layer "dielectric 3" (type "prepreg") (thickness 0.2104) (material "7628") (epsilon_r 4.4) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))
			(layer "B.Paste" (type "Bottom Solder Paste"))
			(layer "B.SilkS" (type "Bottom Silk Screen"))
			(copper_finish "HAL lead-free")
			(dielectric_constraints no)
		)
"""
STACKUP2 = """		(stackup
			(layer "F.SilkS" (type "Top Silk Screen"))
			(layer "F.Paste" (type "Top Solder Paste"))
			(layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "core") (thickness 1.11) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))
			(layer "B.Paste" (type "Bottom Solder Paste"))
			(layer "B.SilkS" (type "Bottom Silk Screen"))
			(copper_finish "ENIG")
			(dielectric_constraints no)
		)
"""


def empty_board(cfg, path, title, comment):
    x0, y0, x1, y1 = cfg["outline"]
    txt = (f'(kicad_pcb\n\t(version 20241229)\n\t(generator "pcbnew")\n\t(generator_version "9.0")\n'
           f'\t(general\n\t\t(thickness {cfg["thickness"]})\n\t\t(legacy_teardrops no)\n\t)\n\t(paper "A4")\n'
           f'\t(title_block\n\t\t(title "{title}")\n\t\t(date "2026-12-29")\n\t\t(rev "{cfg.get('rev', '0.1')}")\n'
           f'\t\t(company "itlubs")\n\t\t(comment 1 "{comment}")\n\t)\n'
           + (LAYERS4 if cfg["layers"] == 4 else LAYERS2) + LAYERS_USER +
           '\t(setup\n' + (STACKUP4 if cfg["layers"] == 4 else STACKUP2) +
           '\t\t(pad_to_mask_clearance 0)\n\t\t(allow_soldermask_bridges_in_footprints no)\n'
           '\t\t(tenting front back)\n\t)\n\t(net 0 "")\n'
           f'\t(gr_rect\n\t\t(start {OX + x0} {OY + y0})\n\t\t(end {OX + x1} {OY + y1})\n'
           '\t\t(stroke\n\t\t\t(width 0.05)\n\t\t\t(type default)\n\t\t)\n\t\t(fill no)\n'
           '\t\t(layer "Edge.Cuts")\n\t)\n\t(embedded_fonts no)\n)\n')
    with open(path, "w") as f:
        f.write(txt)


# ====================================================================== build
def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "main-board"
    cfg = CONFIGS[name]
    pdir = os.path.join(PCBDIR, name)
    pcb = os.path.join(pdir, name + ".kicad_pcb")
    tmp = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"sb-{name}-net.xml")
    comps, padnet = export_netlist(os.path.join(pdir, name + ".kicad_sch"), tmp)
    padnet = {k: (v.replace("/", "{slash}") if v.startswith("unconnected-(") else v) for k, v in padnet.items()}

    title = {"sensor-card": "switch-bench sensor card (KS-20) v0.1", "main-board": "switch-bench main board v0.2"}[name]
    empty_board(cfg, pcb, title, "generated by pcb/tools/build_pcb.py + route_pcb.py")
    board = pcbnew.LoadBoard(pcb)
    nets = {}
    for n in sorted(set(padnet.values())):
        ni = pcbnew.NETINFO_ITEM(board, n)
        board.Add(ni)
        nets[n] = ni

    fps = {}
    for ref in sorted(comps):
        c = comps[ref]
        lib, fpn = c["fp"].split(":")
        fp = pcbnew.FootprintLoad(fp_libdir(lib), fpn)
        if fp is None:
            raise SystemExit(f"missing footprint {c['fp']} for {ref}")
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        fp.SetFPIDAsString(c["fp"])
        fp.SetPath(pcbnew.KIID_PATH(c["path"]))
        part = lcsc_for(ref, c["value"], c["fp"])
        if part.get("lcsc"):
            fp.SetField("LCSC", part["lcsc"])
        if part.get("mpn"):
            fp.SetField("MPN", part["mpn"])
        if c["dnp"]:
            fp.SetDNP(True)
            fp.SetExcludedFromPosFiles(True)
        fp.SetExcludedFromBOM(False)    # match the symbols (all in BOM); fab.py filters holes / jumpers
        if fp.GetLocalClearance() is not None and fp.GetLocalClearance() > 0:
            fp.SetLocalClearance(None)
        board.Add(fp)
        for pad in fp.Pads():
            n = padnet.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(nets[n])
        fps[ref] = fp

    placed = set()

    def put(ref, x, y, rot, side="F"):
        fp = fps[ref]
        if fp.IsFlipped() != (side == "B"):
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        fp.SetOrientationDegrees(0)
        fp.SetPosition(P(x, y))
        fp.SetOrientationDegrees(rot)
        placed.add(ref)

    for ref, (x, y, rot, side) in cfg["fixed"].items():
        if ref in fps:
            put(ref, x, y, rot, side)

    occ = {"F": [], "B": []}

    def bbox_local(fp, grow=0.0):
        cy = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd)
        bb = cy.BBox() if cy.OutlineCount() else fp.GetBoundingBox(False)
        return (pcbnew.ToMM(bb.GetX()) - OX - grow, pcbnew.ToMM(bb.GetY()) - OY - grow,
                pcbnew.ToMM(bb.GetRight()) - OX + grow, pcbnew.ToMM(bb.GetBottom()) - OY + grow)

    pa = cfg["place_area"]

    def overlaps(b, side):
        if b[0] < pa[0] or b[1] < pa[1] or b[2] > pa[2] or b[3] > pa[3]:
            return True
        return any(b[0] < o[2] and b[2] > o[0] and b[1] < o[3] and b[3] > o[1] for o in occ[side])

    for ref in placed:
        fp = fps[ref]
        pth = any(p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH for p in fp.Pads())
        sides = ["F", "B"] if pth else ["B" if fp.IsFlipped() else "F"]
        if ref.startswith("H"):
            sides = ["F", "B"]
        for s in sides:
            occ[s].append(bbox_local(fp, 0.05))
        # the card's U1 footprint carries B.CrtYd circles around the peg holes
    occ["B"].extend(cfg["keepout"])
    occ["F"].extend(cfg["keepout"])

    def pad_local(ref, num):
        for p in fps[ref].Pads():
            if p.GetNumber() == num:
                v = p.GetPosition()
                return pcbnew.ToMM(v.x) - OX, pcbnew.ToMM(v.y) - OY
        raise KeyError((ref, num))

    def try_place(ref, tx, ty, rots, side, maxr=14.0, step=0.25):
        r = 0.0
        while r <= maxr:
            n = max(1, int(2 * math.pi * r / step)) if r > 0 else 1
            for i in range(n):
                a = 2 * math.pi * i / n
                x, y = round((tx + r * math.cos(a)) / 0.05) * 0.05, round((ty + r * math.sin(a)) / 0.05) * 0.05
                for rot in rots:
                    put(ref, x, y, rot, side)
                    b = bbox_local(fps[ref], 0.1)
                    if not overlaps(b, side):
                        occ[side].append(b)
                        return
            r += step
        raise SystemExit(f"cannot place {ref} near ({tx:.1f},{ty:.1f}) on {side}: occupied " + str([tuple(round(v, 2) for v in o) for o in occ[side]]))

    # decoupling / anchors: explicit reference -> IC pin (DECOUPLE); the part must share a net with the pin
    anchor = {}
    offset = {}
    for r, (ic, pin, *off) in DECOUPLE.get(name, {}).items():
        net = padnet.get((ic, pin))
        mine = {padnet.get((r, p.GetNumber())) for p in fps[r].Pads()}
        if net is None or net not in mine:
            raise SystemExit(f"DECOUPLE {r} -> {ic}.{pin}: {r} is not on {net}")
        if r in placed or r in anchor:
            raise SystemExit(f"DECOUPLE {r}: already placed / anchored")
        anchor[r] = (ic, pin, 0, cfg["default_side"])
        if off:
            offset[r] = off[0]
    for r, a in cfg["anchor"].items():          # sense resistors after the decoupling
        anchor[r] = a
    for ref, (aref, apad, rot, side) in anchor.items():
        px, py = pad_local(aref, apad)
        a = fps[aref].GetPosition()
        ax, ay = pcbnew.ToMM(a.x) - OX, pcbnew.ToMM(a.y) - OY
        dx, dy = px - ax, py - ay
        d = math.hypot(dx, dy) or 1.0
        # far enough out that the pin's own fan-out via (route_pcb.py) fits between pin and capacitor
        gap = cfg.get("anchor_gap", 1.6)
        tx, ty = px + dx / d * gap, py + dy / d * gap
        if ref in offset:
            tx, ty = px + offset[ref][0], py + offset[ref][1]
        anet = padnet.get((aref, apad))

        def facing(r):
            put(ref, tx, ty, r, side)
            return min((math.hypot(pad_local(ref, p.GetNumber())[0] - px, pad_local(ref, p.GetNumber())[1] - py)
                        for p in fps[ref].Pads() if padnet.get((ref, p.GetNumber())) == anet), default=0)
        # per axis, the polarity that puts the connected pad towards the pin
        rots = [min((r0 % 360, (r0 + 180) % 360), key=facing) for r0 in (rot, rot + 90)]
        try_place(ref, tx, ty, rots, side, maxr=8.0, step=0.2)

    SKIP = {"GND", "+3V3", "+3V3A", "+5V", "+12V"}
    netsize = {}
    for n in padnet.values():
        netsize[n] = netsize.get(n, 0) + 1

    def target(ref):
        mynets = [p.GetNetname() for p in fps[ref].Pads()]
        mynets = [n for n in mynets if n and n not in SKIP and not n.startswith("unconnected")]
        local = [n for n in mynets if netsize.get(n, 0) <= 3]
        pts = [pad_local(r2, num) for n in (local or mynets) for (r2, num), n2 in padnet.items()
               if n2 == n and r2 != ref and r2 in placed]
        if not pts:
            return None
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)

    pending = [r for r in sorted(fps) if r not in placed]
    while pending:
        progress = False
        for ref in list(pending):
            t = target(ref)
            if t is None:
                continue
            try_place(ref, t[0], t[1], [0, 90], cfg["default_side"])
            pending.remove(ref)
            progress = True
        if not progress:
            cx, cy = (pa[0] + pa[2]) / 2, (pa[1] + pa[3]) / 2
            for ref in pending:
                try_place(ref, cx, cy, [0, 90], cfg["default_side"], maxr=60)
            break

    # ---------------------------------------------------------------- silk: small references
    for ref, fp in fps.items():
        t = fp.Reference()
        t.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        t.SetTextThickness(mm(0.12))
        fp.Value().SetVisible(False)
        for f in fp.GetFields():
            if not f.IsReference():
                f.SetVisible(False)
        if name == "sensor-card":
            # no silk on the card top (KS-20 housing seat) and none on the datum ring: hide all references
            t.SetVisible(False)

    # ---------------------------------------------------------------- zones / rule areas
    def poly(z, pts):
        ol = z.Outline()
        ol.NewOutline()
        for (x, y) in pts:
            ol.Append(mm(OX + x), mm(OY + y))

    def zone(layer, net, prio, pts):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(nets[net])
        z.SetAssignedPriority(prio)
        z.SetLocalClearance(mm(0.2))
        z.SetMinThickness(mm(0.2))
        z.SetThermalReliefGap(mm(0.25))
        z.SetThermalReliefSpokeWidth(mm(0.35))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        poly(z, pts)
        board.Add(z)
        return z

    x0, y0, x1, y1 = cfg["outline"]
    if name == "sensor-card":
        # datum ring: |x| or |y| >= 8 mm.  Keep-out (tracks, vias, pours) on both copper layers, and a
        # solder-mask opening on both sides (bare laminate against the printed ring).
        outer = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        inner = [(-8, -8), (-8, 8), (8, 8), (8, -8)]
        ring = outer + [outer[0]] + [inner[0]] + inner + [inner[0]]
        ka = pcbnew.ZONE(board)
        ka.SetIsRuleArea(True)
        ls = pcbnew.LSET()
        ls.AddLayer(pcbnew.F_Cu)
        ls.AddLayer(pcbnew.B_Cu)
        ka.SetLayerSet(ls)
        ka.SetDoNotAllowTracks(True)
        ka.SetDoNotAllowVias(True)
        ka.SetDoNotAllowCopperPour(True)
        ka.SetDoNotAllowPads(False)
        ka.SetDoNotAllowFootprints(False)
        ka.SetZoneName("datum ring")
        ol = ka.Outline()
        ol.NewOutline()
        for (x, y) in outer:
            ol.Append(mm(OX + x), mm(OY + y))
        ol.NewHole()
        for (x, y) in inner:
            ol.Append(mm(OX + x), mm(OY + y), 0, 0)
        board.Add(ka)
        for layer in (pcbnew.F_Mask, pcbnew.B_Mask):
            s = pcbnew.PCB_SHAPE(board)
            s.SetShape(pcbnew.SHAPE_T_POLY)
            s.SetFilled(True)
            s.SetLayer(layer)
            s.SetWidth(0)
            sp = pcbnew.SHAPE_POLY_SET()
            sp.NewOutline()
            for (x, y) in outer:
                sp.Append(mm(OX + x), mm(OY + y))
            sp.NewHole()
            for (x, y) in inner:
                sp.Append(mm(OX + x), mm(OY + y), 0, 0)
            s.SetPolyShape(sp)
            board.Add(s)
        # GND pours on F.Cu / B.Cu are added after routing (route_pcb.py), so Freerouting routes GND
    else:
        zone(pcbnew.In1_Cu, "GND", 0, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        zone(pcbnew.In2_Cu, "+3V3", 0, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        # silk: board name, bottom
        t = pcbnew.PCB_TEXT(board)
        t.SetText("itlubs-switch-bench main board v0.2")
        t.SetLayer(pcbnew.B_SilkS)
        t.SetPosition(P(50, 72))
        t.SetTextSize(pcbnew.VECTOR2I(mm(1.2), mm(1.2)))
        t.SetTextThickness(mm(0.18))
        t.SetMirrored(True)
        board.Add(t)

    board.GetDesignSettings().SetCopperLayerCount(cfg["layers"])
    board.Save(pcb)
    with open(os.path.join(pdir, name + ".kicad_pro"), "w") as f:
        json.dump(project_file(name), f, indent=2)
        f.write("\n")
    print(f"{name}: placed {len(fps)} footprints, {len(nets)} nets")


if __name__ == "__main__":
    main()
