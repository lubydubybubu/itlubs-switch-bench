#!/usr/bin/env python3
"""Silk clean-up after routing: DRC (kicad-cli, JSON) -> for every silk warning, move the
reference that collides to a free spot next to its footprint (or onto the fab layer when there is
none), and delete footprint silk graphics that overlap pads, other silk or the board edge.
Repeats until DRC has no silk warnings or nothing changes.

usage: python3 tools/silk.py main-board      (from pcb/)
"""
import json
import os
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCBDIR = os.path.dirname(HERE)
SILK = ("silk_overlap", "silk_over_copper", "silk_edge_clearance", "silk_mask_clearance")


def drc(pcb):
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "drc.json")
        subprocess.run(["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", out, pcb],
                       check=True, capture_output=True)
        with open(out) as f:
            return [v for v in json.load(f)["violations"] if v["type"] in SILK]


def find(board, uuid):
    for fp in board.GetFootprints():
        if fp.Reference().m_Uuid.AsString() == uuid:
            return fp, fp.Reference()
        for g in fp.GraphicalItems():
            if g.m_Uuid.AsString() == uuid:
                return fp, g
    return None, None


def clear_spot(board, fp, text, pads):
    """try positions around the courtyard; True when one is free of pads, silk and the edge"""
    bb = None
    for pad in pads[fp.GetReference()]:         # the pads' extent (silk outlines hug it)
        pb = pad.GetBoundingBox()
        if bb is None:
            bb = pb
        else:
            bb.Merge(pb)
    if bb is None:
        return False
    bb.Inflate(pcbnew.FromMM(0.25))
    c = bb.GetCenter()
    th = text.GetTextSize().y
    edge = board.GetBoardEdgesBoundingBox()
    cands = [pcbnew.VECTOR2I(c.x, bb.GetTop() - th), pcbnew.VECTOR2I(c.x, bb.GetBottom() + th),
             pcbnew.VECTOR2I(bb.GetLeft() - text.GetBoundingBox().GetWidth() // 2 - th // 2, c.y),
             pcbnew.VECTOR2I(bb.GetRight() + text.GetBoundingBox().GetWidth() // 2 + th // 2, c.y)]
    keep = text.GetPosition()
    for p in cands:
        text.SetPosition(p)
        tb = text.GetBoundingBox()
        tb.Inflate(pcbnew.FromMM(0.15))
        if not edge.Contains(tb.GetOrigin()) or not edge.Contains(tb.GetEnd()):
            continue
        hit = False
        for other in board.GetFootprints():
            if not other.GetBoundingBox(False).Intersects(tb):
                continue
            for pad in pads[other.GetReference()]:
                if pad.GetBoundingBox().Intersects(tb):
                    hit = True
                    break
            if hit:
                break
            silk = list(other.GraphicalItems())
            if other is not fp and other.Reference().IsVisible():
                silk.append(other.Reference())
            for g in silk:
                if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS) and g.GetBoundingBox().Intersects(tb):
                    hit = True
                    break
            if hit:
                break
        if not hit:
            for t in board.GetTracks():
                if t.GetLayer() == fp.GetLayer() and t.GetBoundingBox().Intersects(tb) and t.GetClass() == "PCB_VIA":
                    hit = True
                    break
        if not hit:
            return True
    text.SetPosition(keep)
    return False


def main(name):
    """one pass per process: a board loaded a second time in the same process hands back stale SWIG
    proxies (SwigPyObject without methods)"""
    for rnd in range(6):
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--round", name, str(rnd)])
        if r.returncode == 3:
            return
        if r.returncode:
            sys.exit(r.returncode)


def one_round(name, rnd):
    pcb = os.path.join(PCBDIR, name, name + ".kicad_pcb")
    if True:
        v = drc(pcb)
        print(f"round {rnd + 1}: {len(v)} silk warnings", flush=True)
        if not v:
            sys.exit(3)
        board = pcbnew.LoadBoard(pcb)
        # pads per footprint from the board list (FOOTPRINT.Pads() comes back unwrapped after
        # items were removed from a footprint in this session)
        pads = {}
        for pad in board.GetPads():
            pads.setdefault(pad.GetParentFootprint().GetReference(), []).append(pad)
        changed = 0
        done = set()
        drop = []
        for viol in v:
            for it in viol["items"]:
                if it["uuid"] in done:
                    continue
                fp, obj = find(board, it["uuid"])
                if obj is None:
                    continue
                done.add(it["uuid"])
                if isinstance(obj, pcbnew.PCB_FIELD) or obj.GetClass() == "PCB_FIELD":
                    if rnd < 2 and clear_spot(board, fp, obj, pads):
                        changed += 1
                    else:
                        obj.SetLayer(pcbnew.F_Fab if fp.GetLayer() == pcbnew.F_Cu else pcbnew.B_Fab)
                        changed += 1
                else:
                    drop.append((fp, obj))
                break       # one item per violation is enough
        # footprint graphics are removed last: SWIG proxies go stale after FOOTPRINT.Remove()
        for fp, obj in drop:
            fp.Remove(obj)
            changed += 1
        if not changed:
            print("no progress")
            sys.exit(3)
        board.Save(pcb)


if __name__ == "__main__":
    if len(sys.argv) > 3 and sys.argv[1] == "--round":
        one_round(sys.argv[2], int(sys.argv[3]))
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else "main-board")
