#!/usr/bin/env python3
"""Route a switch-bench board with Freerouting (Specctra DSN / SES round trip), then fill the zones.

usage: python3 tools/route_pcb.py sensor-card|main-board [passes]     (from pcb/)
  FREEROUTING_JAR   path of freerouting-1.9.0.jar (default ~/tools/freerouting-1.9.0.jar)
Needs java and, without a display, xvfb-run.
"""
import math
import os
import shutil
import signal
import subprocess
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCBDIR = os.path.dirname(HERE)


OX, OY = 100.0, 100.0
# GND pours on the outer layers, added after routing (board-local outline, see build_pcb.py)
POURS = {
    # card: inside the datum ring only, 0.4 mm short of the mask opening at |x|, |y| = 8
    "sensor-card": [(-7.6, -7.6, 7.6, 7.6)],
    "main-board": [(0.0, 0.0, 100.0, 80.0)],
}


PLANE_NETS = {"main-board": {"GND", "+3V3"}, "sensor-card": set()}
CLR = 0.2           # via to other copper
SW, SCLR = 0.25, 0.16   # fan-out stub width and its clearance (rule 0.15; 0.5 mm QFP pins leave 0.2 mm)
VIA = (0.6, 0.3)
PW_CLR = 0.19        # pre-wire clearance: above the largest net-class clearance (HighCurrent 0.18)
CORRIDORS = (2.0, 1.0)   # mm kept free in front of each pin of a fine-pitch part by the bypass pre-wires


def _seg_dist(p, a, b):
    ax, ay = b[0] - a[0], b[1] - a[1]
    L2 = ax * ax + ay * ay
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / L2))
    return math.hypot(p[0] - a[0] - t * ax, p[1] - a[1] - t * ay)


def _rect_dist(p, r):
    dx = max(r[0] - p[0], 0, p[0] - r[2])
    dy = max(r[1] - p[1], 0, p[1] - r[3])
    return math.hypot(dx, dy)


def usbc_jumpers(board, name):
    """Join A6/B6 (D+) and A7/B7 (D-) of the USB-C receptacle behind its pad row: an F.Cu stub
    inwards from each pad to a small via (D- vias nearer the row than D+), and a B.Cu jumper
    between the two vias of a net.  Locked, so Freerouting keeps them."""
    if name != "main-board":
        return
    j = board.FindFootprintByReference("J3")
    pads = {p.GetNumber(): p for p in j.Pads()}
    nets = board.GetNetsByName()
    tomm, mm = pcbnew.ToMM, pcbnew.FromMM
    a6 = pads["A6"].GetPosition()
    c = j.GetPosition()
    inward = 1 if tomm(c.x) > tomm(a6.x) - 1e-6 and j.GetOrientationDegrees() in (-90, 270) else -1
    tip = tomm(a6.x) + inward * tomm(pads["A6"].GetBoundingBox().GetWidth()) / 2

    def add(a, b, net, layer):
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(pcbnew.VECTOR2I(mm(a[0]), mm(a[1])))
        t.SetEnd(pcbnew.VECTOR2I(mm(b[0]), mm(b[1])))
        t.SetWidth(mm(0.2))
        t.SetLayer(layer)
        t.SetNet(nets[net])
        t.SetLocked(True)
        board.Add(t)

    for (pa, pb), off in ((("A7", "B7"), 0.6), (("A6", "B6"), 1.6)):
        net = pads[pa].GetNetname()
        x = tip + inward * off
        ys = []
        for pn in (pa, pb):
            v = pads[pn].GetPosition()
            px, py = tomm(v.x), tomm(v.y)
            add((px, py), (x, py), net, pcbnew.F_Cu)
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(pcbnew.VECTOR2I(mm(x), mm(py)))
            via.SetWidth(mm(0.45))
            via.SetDrill(mm(0.3))
            via.SetNet(nets[net])
            via.SetLocked(True)
            board.Add(via)
            ys.append(py)
        add((x, ys[0]), (x, ys[1]), net, pcbnew.B_Cu)


# eFuse PowerPAD: TPS2660 datasheet layout (p.5 / 11.1): the exposed pad is RTN, tied to pin 8 and through
# multiple vias to an RTN plane that must stay isolated from system GND (reverse-polarity block).
# The footprint's 12 thermal vias land on this B.Cu island; build_pcb / check_layout name the same numbers.
RTN_ISLAND = {"main-board": ("U8", "8", "17", "EF_RTN", 3.4, 2.6)}   # ref, strap pin, pad, net, half w / h (mm)


def rtn_island(board, name):
    """locked F.Cu strap pin 8 -> exposed pad, and an isolated EF_RTN pour on B.Cu under U8 (priority over
    the GND pour; solid connection so the thermal vias are not choked by spokes)"""
    if name not in RTN_ISLAND:
        return
    ref, spin, epad, netname, hw, hh = RTN_ISLAND[name]
    fp = board.FindFootprintByReference(ref)
    tomm, mm = pcbnew.ToMM, pcbnew.FromMM
    pads = {}
    for p in fp.Pads():
        pads.setdefault(p.GetNumber(), []).append(p)
    big = max(pads[epad], key=lambda p: p.GetSize().x * p.GetSize().y)
    pin = pads[spin][0]
    net = pin.GetNet()
    assert pin.GetNetname().split("/")[-1] == netname == big.GetNetname().split("/")[-1], pin.GetNetname()
    a, c = pin.GetPosition(), big.GetPosition()
    # along the pin axis (the one of x / y in which the pin is farther from the pad centre)
    ax, ay = tomm(c.x) - tomm(a.x), tomm(c.y) - tomm(a.y)
    reach = 1.9
    end = (tomm(a.x) + math.copysign(reach, ax), tomm(a.y)) if abs(ax) > abs(ay) else \
          (tomm(a.x), tomm(a.y) + math.copysign(reach, ay))
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(a)
    t.SetEnd(pcbnew.VECTOR2I(mm(end[0]), mm(end[1])))
    t.SetWidth(mm(0.4))
    t.SetLayer(pcbnew.F_Cu)
    t.SetNet(net)
    t.SetLocked(True)
    board.Add(t)
    z = pcbnew.ZONE(board)
    z.SetLayer(pcbnew.B_Cu)
    z.SetNet(net)
    z.SetAssignedPriority(5)
    z.SetLocalClearance(mm(0.25))
    z.SetMinThickness(mm(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetZoneName("EF_RTN island")
    cx, cy = tomm(c.x), tomm(c.y)
    ol = z.Outline()
    ol.NewOutline()
    for (x, y) in [(cx - hw, cy - hh), (cx + hw, cy - hh), (cx + hw, cy + hh), (cx - hw, cy + hh)]:
        ol.Append(mm(x), mm(y))
    board.Add(z)
    print(f"| {ref}: pin {spin} strap + {netname} island on B.Cu")


def prewire(board, name):
    """Short locked F.Cu wires from every bypass / protection part to the IC pin it serves (build_pcb.py
    DECOUPLE and NEAR), before fan-out and Freerouting: the autorouter otherwise joins such pads by
    whatever path it finds first (rev 0.1 had 25 - 45 mm bypass loops).  Plane nets (GND, +3V3) are
    left to the fan-out vias.  Straight, L-shaped or pin-axis-then-L paths; the shortest clear one wins."""
    sys.path.insert(0, HERE)
    from build_pcb import DECOUPLE, NEAR, SECOND
    pairs = [(r, v[:2]) for r, v in list(DECOUPLE.get(name, {}).items()) + list(NEAR.get(name, {}).items())]
    pairs += [(r, (ic, pin)) for r, ic, pin in SECOND.get(name, [])]
    if not pairs:
        return 0, []
    tomm, mm = pcbnew.ToMM, pcbnew.FromMM
    nets = board.GetNetsByName()
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    pads = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.IsOnLayer(pcbnew.F_Cu):
                bb = p.GetBoundingBox()
                pads.append(((tomm(bb.GetX()), tomm(bb.GetY()), tomm(bb.GetRight()), tomm(bb.GetBottom())),
                             p.GetNetname()))
    corridors = {L: [] for L in CORRIDORS}
    # escape corridors: the strip in front of every pin of a multi-pin part (>= 8 pads, CORRIDORS outwards)
    # stays free, so a bypass wire never boxes in a neighbouring signal pin (they share the pad's net)
    for fp in board.GetFootprints():
        if len(fp.Pads()) < 8:
            continue
        c = fp.GetPosition()
        cx, cy = tomm(c.x), tomm(c.y)
        for p in fp.Pads():
            if not p.IsOnLayer(pcbnew.F_Cu) or p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            if not p.GetNetname() or p.GetNetname().startswith("unconnected-"):
                continue                       # no-connect pins need no escape
            bb = p.GetBoundingBox()
            x0, y0, x1, y1 = tomm(bb.GetX()), tomm(bb.GetY()), tomm(bb.GetRight()), tomm(bb.GetBottom())
            dx, dy = (x0 + x1) / 2 - cx, (y0 + y1) / 2 - cy
            if math.hypot(dx, dy) < 0.01:
                continue
            for L in CORRIDORS:
                if abs(dx) >= abs(dy):
                    r = (x1, y0, x1 + L, y1) if dx > 0 else (x0 - L, y0, x0, y1)
                else:
                    r = (x0, y1, x1, y1 + L) if dy > 0 else (x0, y0 - L, x1, y0)
                corridors[L].append((r, p.GetNetname()))
    segs = []
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            c = (tomm(t.GetPosition().x), tomm(t.GetPosition().y))
            segs.append((c, c, tomm(t.GetWidth(pcbnew.F_Cu)) / 2, t.GetNetname()))
        elif t.GetLayer() == pcbnew.F_Cu:
            segs.append(((tomm(t.GetStart().x), tomm(t.GetStart().y)), (tomm(t.GetEnd().x), tomm(t.GetEnd().y)),
                         tomm(t.GetWidth()) / 2, t.GetNetname()))
    edge = board.GetBoardEdgesBoundingBox()
    ex0, ey0, ex1, ey1 = tomm(edge.GetX()), tomm(edge.GetY()), tomm(edge.GetRight()), tomm(edge.GetBottom())

    def clear(path, net, hw, corridor=0.0):
        obst = pads + corridors.get(corridor, [])
        for a, b in zip(path, path[1:]):
            L = math.dist(a, b)
            n = max(2, int(L / 0.05))
            pts = [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]
            for q in pts:
                if q[0] < ex0 + 0.5 or q[1] < ey0 + 0.5 or q[0] > ex1 - 0.5 or q[1] > ey1 - 0.5:
                    return False
            for rect, n2 in obst:
                if n2 != net and min(_rect_dist(q, rect) for q in pts) < hw + PW_CLR:
                    return False
            for c0, c1, w2, n2 in segs:
                if n2 != net and min(_seg_dist(q, c0, c1) for q in pts) < hw + w2 + PW_CLR:
                    return False
        return True

    def ends(ref, ic, pin):
        ipad = next(p for p in fps[ic].Pads() if p.GetNumber() == pin)
        cpad = min((p for p in fps[ref].Pads() if p.GetNetname() == ipad.GetNetname()),
                   key=lambda p: (p.GetPosition() - ipad.GetPosition()).EuclideanNorm())
        return ipad, cpad

    # nearest pairs first (the 100 nF next to a pin gets the straight path); a later part on the same pin
    # may also end on the pad of a part already wired to it (e.g. the rail TVS on the 10 uF next to VS)
    pairs.sort(key=lambda rp: (ends(rp[0], *rp[1])[0].GetPosition() - ends(rp[0], *rp[1])[1].GetPosition()).EuclideanNorm())
    joined = {}
    done, failed = 0, []
    for ref, (ic, pin) in pairs:
        ipad, cpad = ends(ref, ic, pin)
        net = ipad.GetNetname()
        if net in PLANE_NETS[name]:
            continue
        if len({q.GetNumber() for q in fps[ic].Pads()}) >= 48 and not fps[ref].GetValue().endswith(("nF", "pF")):
            continue                 # MCU: only the high-frequency caps get pre-wires, its pins are dense
        P0 = (tomm(ipad.GetPosition().x), tomm(ipad.GetPosition().y))
        Q = (tomm(cpad.GetPosition().x), tomm(cpad.GetPosition().y))
        c = fps[ic].GetPosition()
        cands = []
        for P in [P0] + joined.get((ic, pin), []):
            dx, dy = P[0] - tomm(c.x), P[1] - tomm(c.y)
            ax = ((1 if dx > 0 else -1), 0) if abs(dx) >= abs(dy) else (0, (1 if dy > 0 else -1))
            extra = 0.0 if P == P0 else math.dist(P, P0)        # the joined pad's own wire, roughly
            cands += [(extra, pth) for pth in shapes(P, Q, ax)]
        # orthogonal shapes first (a diagonal leaving or entering a pad at a shallow angle makes a copper
        # sliver), diagonal ones only when nothing orthogonal fits
        def ortho(pth):
            return all(abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6 for a, b in zip(pth, pth[1:]))
        cands.sort(key=lambda ep: (not ortho(ep[1]), ep[0] + sum(math.dist(a, b) for a, b in zip(ep[1], ep[1][1:]))))
        cands = [pth for _, pth in cands]
        pw = min(tomm(ipad.GetBoundingBox().GetWidth()), tomm(ipad.GetBoundingBox().GetHeight()))
        widths = [w for w in (0.4, 0.3, 0.25) if w <= pw + 1e-6] or [0.2]
        hit = None
        for L in CORRIDORS + (0.0,):             # the longest escape corridor that still allows a path
            for w in widths:
                for pth in cands:
                    if clear(pth, net, w / 2, L):
                        hit = (pth, w)
                        break
                if hit:
                    break
            if hit:
                if L < CORRIDORS[0]:
                    print(f"| pre-wire {ref}: pin escape corridors kept to {L} mm")
                break
        if not hit:
            failed.append(ref)
            continue
        pth, w = hit
        joined.setdefault((ic, pin), []).append(Q)
        for a, b in zip(pth, pth[1:]):
            if math.dist(a, b) < 0.02:
                continue
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pcbnew.VECTOR2I(mm(a[0]), mm(a[1])))
            t.SetEnd(pcbnew.VECTOR2I(mm(b[0]), mm(b[1])))
            t.SetWidth(mm(w))
            t.SetLayer(pcbnew.F_Cu)
            t.SetNet(nets[net])
            t.SetLocked(True)
            board.Add(t)
            segs.append((a, b, w / 2, net))
        done += 1
    return done, failed


def shapes(P, Q, ax):
    """candidate wire shapes from P (pin, leaving along axis ax) to Q"""
    if True:  # noqa: SIM108 (kept indented with the loop it came from)
        cands = [[P, Q], [P, (Q[0], P[1]), Q], [P, (P[0], Q[1]), Q]]
        for d in (0.6, 0.9, 1.2, 1.6, 2.0, 2.5):
            E = (P[0] + ax[0] * d, P[1] + ax[1] * d)
            cands += [[P, E, Q], [P, E, (Q[0], E[1]), Q], [P, E, (E[0], Q[1]), Q]]
        for k in range(1, 10):                     # Z shapes through a sweep of middle lines
            mx = P[0] + (Q[0] - P[0]) * k / 10
            my = P[1] + (Q[1] - P[1]) * k / 10
            cands += [[P, (mx, P[1]), (mx, Q[1]), Q], [P, (P[0], my), (Q[0], my), Q]]
            for d in (0.6, 1.2, 2.0):
                E = (P[0] + ax[0] * d, P[1] + ax[1] * d)
                cands += [[P, E, (mx, E[1]), (mx, Q[1]), Q], [P, E, (E[0], my), (Q[0], my), Q]]
        return cands


def fanout(board, name):
    """Short stub + via from every SMD pad on a plane net (In1 GND / In2 +3V3) to its plane:
    Freerouting 1.9 does not connect SMD pads to planes by itself."""
    planes = PLANE_NETS[name]
    if not planes:
        return 0, []
    tomm = pcbnew.ToMM
    nets = board.GetNetsByName()
    pads = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            bb = p.GetBoundingBox()
            pads.append(((tomm(bb.GetX()), tomm(bb.GetY()), tomm(bb.GetRight()), tomm(bb.GetBottom())),
                         p.GetNetname(), p.IsOnLayer(pcbnew.F_Cu), p.IsOnLayer(pcbnew.B_Cu)))
    edge = board.GetBoardEdgesBoundingBox()
    ex0, ey0, ex1, ey1 = tomm(edge.GetX()), tomm(edge.GetY()), tomm(edge.GetRight()), tomm(edge.GetBottom())
    vias, segs, failed = [], [], []
    for t in board.GetTracks():          # prerouted copper (USB-C jumpers) is an obstacle too
        if t.GetClass() == "PCB_VIA":
            vias.append(((tomm(t.GetPosition().x), tomm(t.GetPosition().y)), t.GetNetname()))
        else:
            segs.append(((tomm(t.GetStart().x), tomm(t.GetStart().y)), (tomm(t.GetEnd().x), tomm(t.GetEnd().y)),
                         tomm(t.GetWidth()) / 2, t.GetNetname(), t.GetLayer()))
    vr = VIA[0] / 2
    # ICs first (most pads first): their pins have the least room, passives can move their via around
    for fp in sorted(board.GetFootprints(), key=lambda f: (-len(f.Pads()), f.GetReference())):
        c = fp.GetPosition()
        cx, cy = tomm(c.x), tomm(c.y)
        # GND pins first: on a QFP the VSS pin then gets the straight-out spot and the VDD pin next to it
        # takes the staggered one (both fit; the other way round the VSS pin is boxed in)
        for p in sorted(fp.Pads(), key=lambda p: p.GetNetname() != "GND"):
            net = p.GetNetname()
            if net not in planes or p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            layer = pcbnew.B_Cu if fp.IsFlipped() else pcbnew.F_Cu
            v = p.GetPosition()
            px, py = tomm(v.x), tomm(v.y)
            bb = p.GetBoundingBox()
            sx, sy = tomm(bb.GetWidth()) / 2, tomm(bb.GetHeight()) / 2
            if math.hypot(px - cx, py - cy) < 0.01 and len(fp.Pads()) > 4:
                continue           # exposed pad: thermal vias come from the footprint
            dx, dy = px - cx, py - cy
            if abs(dx) >= abs(dy):
                ax, ay = (1 if dx >= 0 else -1), 0
            else:
                ax, ay = 0, (1 if dy >= 0 else -1)
            cands = []
            ext = sx if ax else sy
            for k in range(24):
                d = ext + vr + 0.1 + 0.15 * k
                for side in (0, 0.5, -0.5, 1.0, -1.0, 1.5, -1.5, 2.0, -2.0):
                    cands.append((px + ax * d + ay * side, py + ay * d + ax * side))
            for k in range(10):
                d = (sy if ax else sx) + vr + 0.1 + 0.15 * k
                for sgn in (1, -1):
                    cands.append((px + ay * d * sgn, py + ax * d * sgn))

            def clear(q):
                if q[0] < ex0 + 0.8 or q[1] < ey0 + 0.8 or q[0] > ex1 - 0.8 or q[1] > ey1 - 0.8:
                    return False
                L = math.hypot(q[0] - px, q[1] - py)
                n = max(2, int(L / 0.05))
                stub = [(px + (q[0] - px) * k / n, py + (q[1] - py) * k / n) for k in range(n + 1)]
                for rect, n2, onf, onb in pads:
                    if n2 == net:
                        continue
                    if _rect_dist(q, rect) < vr + CLR:
                        return False
                    if (onf if layer == pcbnew.F_Cu else onb) and min(_rect_dist(m, rect) for m in stub) < SW / 2 + SCLR:
                        return False
                for a, b, hw, n2, lay in segs:
                    if n2 != net and (_seg_dist(q, a, b) < vr + hw + CLR or
                                      (lay == layer and min(_seg_dist(m, a, b) for m in stub) < hw + SW / 2 + SCLR)):
                        return False
                for vq, n2 in vias:
                    if math.hypot(q[0] - vq[0], q[1] - vq[1]) < 2 * vr + (CLR if n2 != net else 0.2):
                        return False
                    if n2 != net and min(math.hypot(m[0] - vq[0], m[1] - vq[1]) for m in stub) < vr + SW / 2 + SCLR:
                        return False
                return True

            ep = [e for e in fp.Pads() if e.GetNetname() == net and e is not p
                  and math.hypot(tomm(e.GetPosition().x) - cx, tomm(e.GetPosition().y) - cy) < 0.01]
            if ep:
                # QFN pin on the exposed pad's net: a short stub inward onto the pad (its thermal vias reach the plane)
                ebb = ep[0].GetBoundingBox()
                q = (min(max(px, tomm(ebb.GetX()) + 0.3), tomm(ebb.GetRight()) - 0.3),
                     min(max(py, tomm(ebb.GetY()) + 0.3), tomm(ebb.GetBottom()) - 0.3))
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(px), pcbnew.FromMM(py)))
                t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1])))
                t.SetWidth(pcbnew.FromMM(SW))
                t.SetLayer(layer)
                t.SetNet(nets[net])
                board.Add(t)
                segs.append(((px, py), q, SW / 2, net, layer))
                continue
            for q in cands:
                if not clear(q):
                    continue
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(px), pcbnew.FromMM(py)))
                t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1])))
                t.SetWidth(pcbnew.FromMM(SW))
                t.SetLayer(layer)
                t.SetNet(nets[net])
                board.Add(t)
                via = pcbnew.PCB_VIA(board)
                via.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1])))
                via.SetWidth(pcbnew.FromMM(VIA[0]))
                via.SetDrill(pcbnew.FromMM(VIA[1]))
                via.SetNet(nets[net])
                board.Add(via)
                vias.append((q, net))
                segs.append(((px, py), q, SW / 2, net, layer))
                break
            else:
                failed.append((fp.GetReference(), p.GetNumber(), px, py, net, layer))

    def stub_to_via(px, py, net, layer):
        """last resort: a straight stub to the nearest fan-out via of the same net"""
        for vq, n2 in sorted(vias, key=lambda v: math.hypot(v[0][0] - px, v[0][1] - py)):
            L = math.hypot(vq[0] - px, vq[1] - py)
            if n2 != net or L > 3.0:
                continue
            n = max(2, int(L / 0.05))
            stub = [(px + (vq[0] - px) * k / n, py + (vq[1] - py) * k / n) for k in range(n + 1)]
            if any(n3 != net and (onf if layer == pcbnew.F_Cu else onb)
                   and min(_rect_dist(m, rect) for m in stub) < SW / 2 + SCLR for rect, n3, onf, onb in pads):
                continue
            if any(n3 != net and lay == layer and min(_seg_dist(m, a, b) for m in stub) < hw + SW / 2 + SCLR
                   for a, b, hw, n3, lay in segs):
                continue
            if any(n3 != net and min(math.hypot(m[0] - v2[0], m[1] - v2[1]) for m in stub) < vr + SW / 2 + SCLR
                   for v2, n3 in vias):
                continue
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(px), pcbnew.FromMM(py)))
            t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(vq[0]), pcbnew.FromMM(vq[1])))
            t.SetWidth(pcbnew.FromMM(SW))
            t.SetLayer(layer)
            t.SetNet(nets[net])
            board.Add(t)
            segs.append(((px, py), vq, SW / 2, net, layer))
            return True
        return False

    failed = [(r, n) for (r, n, px, py, net, layer) in failed if not stub_to_via(px, py, net, layer)]
    return len(vias), failed


# solid zone connections: fine-pitch ICs on the main board; everything on the tiny card (its pour
# is small and spokes get starved between the tightly packed parts)
SOLID = {"main-board": ("U4", "U6", "U7"), "sensor-card": ("C1", "C2", "C3", "U2", "U3", "J1")}


def pours(board, name):
    gnd = board.FindNet("GND")
    for fp in board.GetFootprints():
        # fine-pitch ICs (exposed pad with thermal vias, 0.5 mm pins): solid to the pours, spokes would
        # be starved between the neighbouring pins
        if fp.GetReference() in SOLID.get(name, ()):
            fp.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
        # through-hole GND pins of connectors: solid (spokes get starved by tracks passing the pin)
        if fp.GetReference().startswith("J"):
            for p in fp.Pads():
                if p.GetNetname() == "GND" and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                    p.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
    for (x0, y0, x1, y1) in POURS[name]:
        for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
            z = pcbnew.ZONE(board)
            z.SetLayer(layer)
            z.SetNet(gnd)
            z.SetAssignedPriority(0)
            z.SetLocalClearance(pcbnew.FromMM(0.25))
            z.SetMinThickness(pcbnew.FromMM(0.25))
            z.SetThermalReliefGap(pcbnew.FromMM(0.25))
            z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.4))
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
            ol = z.Outline()
            ol.NewOutline()
            for (x, y) in [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]:
                ol.Append(pcbnew.FromMM(OX + x), pcbnew.FromMM(OY + y))
            board.Add(z)


def unconnected_file(pcb, work):
    """unconnected items by kicad-cli DRC on a saved board (its zones as saved: filled before saving)"""
    import json
    out = os.path.join(work, "count.json")
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "-o", out, pcb], check=True, capture_output=True)
    with open(out) as f:
        return len(json.load(f).get("unconnected_items", []))


def prune_dangling(pcb, work, rounds=6):
    """Delete tracks that DRC reports as dangling (an SES import leaves stubs where Freerouting pulled a
    wire tight against the locked pre-wires); repeated, since removing one stub can expose the next.
    Works on the saved file (SWIG proxies go stale after removals); returns the number removed."""
    import json
    gone = 0
    for _ in range(rounds):
        out = os.path.join(work, "dangling.json")
        subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "-o", out, pcb], check=True,
                       capture_output=True)
        with open(out) as f:
            ids = {i["uuid"] for v in json.load(f)["violations"] if v["type"] == "track_dangling"
                   for i in v["items"]}
        if not ids:
            break
        # one removal pass per process: a second LoadBoard after Remove() returns a dead SWIG proxy
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--remove-tracks", pcb] + sorted(ids),
                           capture_output=True, text=True)
        m = [ln for ln in r.stdout.splitlines() if ln.startswith("REMOVED ")]
        if not m:
            raise SystemExit(f"track removal failed (rc {r.returncode}): {r.stderr[-500:]}")
        n = int(m[-1].split()[1])
        if not n:
            break
        gone += n
    return gone


def remove_tracks(pcb, ids):
    board = pcbnew.LoadBoard(pcb)
    drop = [t for t in board.GetTracks() if t.m_Uuid.AsString() in set(ids) and not t.IsLocked()]
    for t in drop:
        board.Remove(t)
    board.Save(pcb)
    print(f"REMOVED {len(drop)}", flush=True)


def drop_slivers(board, tol=10000):
    """Remove near-zero segments and near-duplicate segments (endpoints within tol nm) that an SES
    import can leave; Freerouting fails to normalise such nets and stops on a modal dialog."""
    segs = [t for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"]
    gone = 0
    seen = []
    drop = []
    for t in segs:
        a, b = t.GetStart(), t.GetEnd()
        if (a - b).EuclideanNorm() < tol:
            drop.append(t)
            continue
        key = (t.GetLayer(), t.GetNetCode())
        dup = False
        for k, p, q in seen:
            if k == key and (((p - a).EuclideanNorm() < tol and (q - b).EuclideanNorm() < tol) or
                             ((p - b).EuclideanNorm() < tol and (q - a).EuclideanNorm() < tol)):
                dup = True
                break
        if dup:
            drop.append(t)
        else:
            seen.append((key, a, b))
    for t in drop:              # removed last: proxies go stale after BOARD.Remove()
        board.Remove(t)
        gone += 1
    return gone


def freeroute(board, jar, passes, work, dsn, ses, optimize=False):
    """one Specctra round trip; existing wires go out with the DSN and come back with the SES
    (slivers are removed beforehand in their own process, see stage_slivers)"""
    if os.path.exists(ses):
        os.remove(ses)
    assert pcbnew.ExportSpecctraDSN(board, dsn)
    # main board: -mt 0 = no post-route optimizer (it can run for hours there; the rounds below
    # re-route what is left instead). The small card gets the optimizer, which finishes its last
    # connection.
    cmd = ["java", "-Xmx3g", "-jar", jar, "-de", dsn, "-do", ses, "-mp", str(passes)]
    if not optimize:
        cmd += ["-mt", "0"]
    if not os.environ.get("DISPLAY"):
        cmd = ["xvfb-run", "-a"] + cmd
    print("+", " ".join(cmd))
    with open(os.path.join(work, "freerouting.log"), "a") as log:
        proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            rc = proc.wait(timeout=int(os.environ.get("FREEROUTING_TIMEOUT", "2400")))
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            raise
    if rc or not os.path.exists(ses):
        raise SystemExit(f"freerouting failed (rc {rc}), see {work}/freerouting.log")
    assert pcbnew.ImportSpecctraSES(board, ses)


def work_paths(name):
    work = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"sb-route-{name}")
    os.makedirs(work, exist_ok=True)
    return work, os.path.join(work, "count.kicad_pcb")


def stage(args):
    """one step in its own process (pcbnew's SWIG proxies die after a few loads / removals in one process)"""
    r = subprocess.run([sys.executable, "-u", os.path.abspath(__file__)] + args, capture_output=True, text=True)
    for ln in r.stdout.splitlines():
        if ln.startswith("| "):
            print(ln[2:], flush=True)
    if r.returncode:
        raise SystemExit(f"{args[0]} failed (rc {r.returncode}): {r.stderr[-800:]}")


def stage_prepare(name):
    """USB-C jumpers, bypass pre-wires, plane fan-out -> work copy"""
    _, count = work_paths(name)
    board = pcbnew.LoadBoard(os.path.join(PCBDIR, name, name + ".kicad_pcb"))
    usbc_jumpers(board, name)
    rtn_island(board, name)
    n, failed = prewire(board, name)
    if n or failed:
        print(f"| pre-wired {n} bypass connections" + (f", no clear path for {failed}" if failed else ""))
    n, failed = fanout(board, name)
    if n or failed:
        print(f"| fan-out: {n} plane vias" + (f", no spot for {failed}" if failed else ""))
    board.Save(count)


def stage_round(name, passes):
    """one Freerouting round trip on the work copy, planes filled"""
    work, count = work_paths(name)
    jar = os.environ.get("FREEROUTING_JAR", os.path.expanduser("~/tools/freerouting-1.9.0.jar"))
    board = pcbnew.LoadBoard(count)
    freeroute(board, jar, passes, work, os.path.join(work, name + ".dsn"), os.path.join(work, name + ".ses"),
              optimize=name == "sensor-card")
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())      # planes (In1 / In2) count for connectivity
    board.Save(count)


def stage_slivers(name):
    """drop sliver / duplicate segments from the work copy (removal and DSN export in one process can crash)"""
    _, count = work_paths(name)
    board = pcbnew.LoadBoard(count)
    n = drop_slivers(board)
    board.Save(count)
    if n:
        print(f"| removed {n} sliver / duplicate segments")


def stage_finish(name):
    """outer GND pours on the work copy -> the project board (the .kicad_pro is kept as it is)"""
    _, count = work_paths(name)
    pdir = os.path.join(PCBDIR, name)
    pcb = os.path.join(pdir, name + ".kicad_pcb")
    board = pcbnew.LoadBoard(count)
    pours(board, name)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    keep = open(os.path.join(pdir, name + ".kicad_pro")).read()
    board.Save(pcb)
    with open(os.path.join(pdir, name + ".kicad_pro"), "w") as f:
        f.write(keep)
    print(f"| {name}: routed {len(board.GetTracks())} tracks / vias")


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "main-board"
    passes = sys.argv[2] if len(sys.argv) > 2 else "40"
    work, count = work_paths(name)
    stage(["--prepare", name])
    prep = os.path.join(work, "prepared.kicad_pcb")
    shutil.copy(count, prep)
    history = []
    for rnd in range(int(os.environ.get("ROUTE_ROUNDS", "4"))):
        # Freerouting keeps the earlier wiring; when two rounds bring nothing, start again from the
        # prepared copy (a fresh first round lands differently every time)
        if len(history) >= 3 and min(history[-2:]) >= history[-3]:
            print("no progress: restarting from the prepared board")
            shutil.copy(prep, count)
            history = []
        stage(["--slivers", name])
        try:
            stage(["--round", name, passes])
        except SystemExit as e:          # a pcbnew crash leaves the work copy as it was: try once more
            print(f"round {rnd + 1}: {e}; retrying")
            stage(["--round", name, passes])
        n = prune_dangling(count, work)
        if n:
            print(f"removed {n} dangling stubs")
        left = unconnected_file(count, work)
        print(f"round {rnd + 1}: {left} unconnected", flush=True)
        history.append(left)
        if not left:
            break
    stage(["--finish", name])


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--remove-tracks":
        remove_tracks(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) > 2 and sys.argv[1] == "--prepare":
        stage_prepare(sys.argv[2])
    elif len(sys.argv) > 3 and sys.argv[1] == "--round":
        stage_round(sys.argv[2], int(sys.argv[3]))
    elif len(sys.argv) > 2 and sys.argv[1] == "--slivers":
        stage_slivers(sys.argv[2])
    elif len(sys.argv) > 2 and sys.argv[1] == "--finish":
        stage_finish(sys.argv[2])
    else:
        main()
