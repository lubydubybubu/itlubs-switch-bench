#!/usr/bin/env python3
"""Write the JLCPCB fabrication / assembly package for one board to pcb/<board>/fab/.

  gerbers/                  Gerber X2 + Excellon drill (PTH / NPTH separate)
  <board>-vX-gerbers.zip    the above, zipped (for a later upload by the owner; nothing is uploaded here)
  bom-jlcpcb.csv            JLCPCB BOM (Comment, Designator, Footprint, LCSC Part #), SMT parts
  cpl-jlcpcb.csv            JLCPCB CPL (Designator, Mid X, Mid Y, Layer, Rotation), SMT parts
  bom-full.csv              every part incl. through-hole (hand-soldered) and DNP
  <board>.pdf               copper / silk / fab layers, one page per layer
  drc.rpt                   DRC report

usage: python3 tools/make_fab.py sensor-card|main-board      (from pcb/)
"""
import csv
import os
import re
import shutil
import subprocess
import sys
import zipfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PDIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from parts import lcsc_for  # noqa: E402

REV = "v1.0"

# KiCad -> JLCPCB placement rotation offsets (kicad-jlcpcb-tools convention). Matched against the
# JLC package name (parts.py 'jlc_fp', else the footprint name). Check JLC's placement preview anyway.
JLC_ROT = [
    (r"^SOT-223", 180), (r"^SOT-23", 180), (r"^LQFP-", 270), (r"^VQFN-", 270), (r"^QFN-", 270),
    (r"^TSSOP-", 270), (r"^HTSSOP-", 270), (r"^CP_Elec_", 180),
]


def run(*cmd):
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True)


def natkey(r):
    m = re.match(r"([A-Z]+)(\d+)", r)
    return (m.group(1), int(m.group(2))) if m else (r, 0)


def main(name):
    bdir = os.path.join(PDIR, name)
    pcb = os.path.join(bdir, name + ".kicad_pcb")
    fab = os.path.join(bdir, "fab")
    board = pcbnew.LoadBoard(pcb)
    layers = ["F.Cu"] + (["In1.Cu", "In2.Cu"] if board.GetCopperLayerCount() == 4 else []) + [
        "B.Cu", "F.Paste", "B.Paste", "F.Silkscreen", "B.Silkscreen", "F.Mask", "B.Mask", "Edge.Cuts"]
    os.makedirs(fab, exist_ok=True)
    gdir = os.path.join(fab, "gerbers")
    shutil.rmtree(gdir, ignore_errors=True)
    os.makedirs(gdir)
    run("kicad-cli", "pcb", "export", "gerbers", "-o", gdir + "/", "-l", ",".join(layers),
        "--subtract-soldermask", pcb)
    run("kicad-cli", "pcb", "export", "drill", "-o", gdir + "/", "--format", "excellon",
        "--excellon-separate-th", "--excellon-units", "mm", "--generate-map", "--map-format", "gerberx2", pcb)
    for f in os.listdir(gdir):
        if f.endswith(".gbrjob"):
            os.remove(os.path.join(gdir, f))
    zpath = os.path.join(fab, f"{name}-{REV}-gerbers.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(gdir)):
            z.write(os.path.join(gdir, f), f)

    edge = board.GetBoardEdgesBoundingBox()
    x0, y1 = pcbnew.ToMM(edge.GetX()), pcbnew.ToMM(edge.GetBottom())
    groups, full, cpl = {}, [], []
    for fp in board.GetFootprints():
        ref, val = fp.GetReference(), fp.GetValue()
        fpname = fp.GetFPIDAsString().split(":")[-1]
        part = lcsc_for(ref, val, fp.GetFPIDAsString())
        if part.get("nopart"):
            continue
        dnp = fp.IsDNP()
        full.append(dict(ref=ref, value=val, footprint=fpname, mpn=part.get("mpn", ""), mfr=part.get("mfr", ""),
                         note=part.get("note", ""), lcsc=part["lcsc"],
                         assembly="DNP" if dnp else ("JLCPCB SMT" if part["smt"] else "hand-solder (THT)")))
        if dnp or not part["smt"]:
            continue
        if not part["lcsc"]:
            sys.exit(f"{ref} {val} {fpname}: SMT part without an LCSC code (tools/parts.py)")
        groups.setdefault((fpname, part["lcsc"]), []).append((ref, val))
        pos = fp.GetPosition()
        rot = fp.GetOrientationDegrees()
        pkg = part.get("jlc_fp", fpname)
        for pat, off in JLC_ROT:
            if re.match(pat, pkg):
                rot += off
                break
        cpl.append((ref, round(pcbnew.ToMM(pos.x) - x0, 4), round(y1 - pcbnew.ToMM(pos.y), 4),
                    "Top" if fp.GetLayer() == pcbnew.F_Cu else "Bottom", round(rot % 360, 1)))

    with open(os.path.join(fab, "bom-jlcpcb.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (fpname, lcsc), items in sorted(groups.items(), key=lambda kv: min(natkey(r) for r, _ in kv[1])):
            refs = sorted((r for r, _ in items), key=natkey)
            vals = sorted({v for _, v in items})
            w.writerow(["/".join(vals), ",".join(refs), fpname, lcsc])
    with open(os.path.join(fab, "cpl-jlcpcb.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for row in sorted(cpl, key=lambda r: natkey(r[0])):
            w.writerow([row[0], f"{row[1]}mm", f"{row[2]}mm", row[3], row[4]])
    with open(os.path.join(fab, "bom-full.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Value", "Footprint", "Manufacturer", "MPN", "LCSC Part #", "Assembly", "Note"])
        for r in sorted(full, key=lambda r: natkey(r["ref"])):
            w.writerow([r["ref"], r["value"], r["footprint"], r["mfr"], r["mpn"], r["lcsc"], r["assembly"], r["note"]])

    run("kicad-cli", "pcb", "export", "pdf", "-o", fab + os.sep, "--mode-multipage", "--include-border-title",
        "-l", ",".join([l for l in layers if l.endswith(".Cu") or "Silk" in l] + ["F.Fab", "B.Fab", "Edge.Cuts"]),
        "--cl", "Edge.Cuts", pcb)
    subprocess.run(["kicad-cli", "pcb", "drc", "--severity-all", "--schematic-parity",
                    "-o", os.path.join(fab, "drc.rpt"), pcb])
    print(name, "BOM lines:", len(groups), "CPL parts:", len(cpl))


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("sensor-card", "main-board"):
        sys.exit(__doc__)
    main(sys.argv[1])
