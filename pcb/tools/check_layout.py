#!/usr/bin/env python3
"""Layout checks for the main board that DRC does not make (run after build_pcb.py / route_pcb.py).

  decoupling   every DECOUPLE part (build_pcb.py) has its pad on the served net within LIMIT of that IC pin
               (centre to centre), and, once routed, the copper path between the two is at most PATH_LIMIT
  bulk         C1 (330 uF) within BULK_LIMIT of both TMC2209 VS pins
  motor loop   the 12 V input (J1, U8) and the TMC2209 stay >= SEP_LIMIT from the ADS1220 / load-cell
               connector (J10, U7), so the motor current does not return under the bridge reference
  thermal      exposed pads (THERMAL): enough thermal vias on the pad's net; the eFuse PowerPAD (RTN) also has
               its pin strap and an isolated RTN island on B.Cu of at least the given filled area
  clamp        every part on a TVS-clamped net (CLAMPED) is rated above that TVS's clamp voltage at its rated
               pulse: capacitors with CAP_DERATE, diodes / resistors at rating, ICs at absolute maximum (ABS_MAX);
               a part without a rating fails, so a new part on the rail cannot slip in unchecked.  Also the
               eFuse OV / UV pin voltage and its reverse IN-OUT voltage with the input clamped
  netclasses   every net-class pattern matches at least one net
  cap nets     every capacitor has exactly the net pair in check_rules.CAP_NETS (a decoupling / timing / soft-start
               cap on the wrong net fails; tools/test_check_rules.py covers the rule, incl. a grounded CT)
  usb attach   (rev 0.3) everything behind VBUS is charged through the soft-start load switch (U9): only
               capacitors, the ESD part, the sense divider and the switch itself may touch VBUS (a diode or regulator
               there would bypass it); the charge taken directly from VBUS on a cold attach is at most
               USB_CHARGE_LIMIT (USB 2.0 7.2.4.1: 10 uF x 5 V = 50 uC) and the direct capacitance at most
               USB_CAP_LIMIT; the ramp current into the capacitance behind the switch (slew SRON / CT, with
               SR_TOL margin, every downstream rail counted as if it swung the full 5 V) is at most USB_RAMP_LIMIT;
               the CT capacitor must go from CT to the switch's VIN (TPS22917 9.3.2), not to GND

Prints a table; exits 1 on a failure.

usage: python3 tools/check_layout.py [main-board]      (from pcb/)
"""
import heapq
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCBDIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from build_pcb import DECOUPLE, NEAR, SECOND  # noqa: E402
from parts import lcsc_for  # noqa: E402
from check_rules import CAP_NETS, SOFT_START, cap_net_errors, ct_cap  # noqa: E402

LIMIT = {"small": 4.5, "bulk": 9.0, "shunt": 9.0}       # mm, pad centre to pin centre
PATH_LIMIT = {"small": 7.0, "bulk": 16.0, "shunt": 16.0}  # shunt: TVS / Schottky on a rail (energy, not HF)  # mm, routed copper path (tracks + vias), when routed
BULK_LIMIT = 13.0
SEP_LIMIT = 40.0

# exposed pads: ref -> (pad, net, min thermal vias, strap pin or None, island min area mm2 on B.Cu or None)
THERMAL = {"main-board": {"U8": ("17", "EF_RTN", 8, "8", 25.0),     # TPS2660 PowerPAD = RTN (datasheet 11.1)
                          "U6": ("29", "GND", 8, None, None)}}      # TMC2209 EP
# TVS-clamped nets: net -> TVS ref (its clamp 'vc' comes from parts.py)
CLAMPED = {"main-board": {"VIN_F": "D2", "+12V": "D7"}}
CAP_DERATE = 0.8          # clamp <= 80 % of a capacitor's rated voltage
ABS_MAX = {"U8": 62.0,    # TPS26600 IN / OUT abs max
           "U1": 30.0,    # TPS54202 VIN abs max (28 V recommended)
           "U6": 29.0}    # TMC2209 VS abs max
EXEMPT = {"F1": "PTC: not in the clamp path's voltage stress (trips only on over-current; Vmax 24 V >= input)",
          "C31": "TMC2209 charge-pump cap VCP-VS: sees ~5 V, rides on the rail"}
VIN_MAX = 12.6            # 12 V +5 %
EFUSE = ("U8", "R28", "R29", "R30", 5.0, 60.0)   # eFuse, ladder top / mid / bottom, OV/UV pin max, IN-OUT max
# USB attach (rev 0.3): VBUS -> U9 TPS22917 (CT soft start) -> VBUS_SW -> D4 -> +5V -> LDOs
USB_VBUS = "VBUS"
USB_DOWNSTREAM = ("VBUS_SW", "+5V", "+3V3", "+3V3A")   # charged through the switch
USB_ALLOWED = ("J3", "U5", "U9")   # besides capacitors and the VBUS_SENSE divider resistors
SRON = 2300.0             # TPS22917 turn-on slew constant at VIN 5 V, (mV/us) x pF (datasheet SLVSDW8B, SR = SRON / CT)
SR_TOL = 1.5              # margin on the slew constant (process, temperature, CT -10 %)
USB_CAP_LIMIT = 10.0      # uF directly on VBUS (USB 2.0 7.2.4.1)
USB_CHARGE_LIMIT = 50.0   # uC taken directly from VBUS on a cold attach (USB 2.0 7.2.4.1 envelope)
USB_RAMP_LIMIT = 100.0    # mA ramp current behind the switch (one unit load: not an inrush step)


def small(fp):
    """high-frequency bypass (nF / pF ceramics); 1 uF+ ceramics, resistors and diodes are 'bulk'"""
    v = fp.GetValue()
    return v.endswith("nF") or v.endswith("pF")


def farads(v):
    """'4.7uF', '100nF 100V', '330uF 35V' -> farads (None if not a capacitance)"""
    import re
    m = re.match(r"([0-9.]+)\s*(p|n|u)F", v)
    return float(m.group(1)) * {"p": 1e-12, "n": 1e-9, "u": 1e-6}[m.group(2)] if m else None


def ohms(v):
    import re
    m = re.match(r"([0-9.]+)\s*([kM]?)", v)
    return float(m.group(1)) * {"": 1, "k": 1e3, "M": 1e6}[m.group(2)]


def rating(f, key):
    return lcsc_for(f.GetReference(), f.GetValue(), f.GetFPIDAsString()).get(key)


def short(net):
    return net.split("/")[-1]


def check_thermal(board, fp, name):
    bad = 0
    for ref, (pad, net, nvia, strap, area) in THERMAL.get(name, {}).items():
        pads = [p for p in fp[ref].Pads() if p.GetNumber() == pad]
        vias = [p for p in pads if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and short(p.GetNetname()) == net]
        big = max(pads, key=lambda p: p.GetSize().x * p.GetSize().y)
        msg = [f"{len(vias)} vias (min {nvia})"]
        fail = len(vias) < nvia or short(big.GetNetname()) != net
        if strap:
            spad = next(p for p in fp[ref].Pads() if p.GetNumber() == strap)
            ok = any(t.GetClass() == "PCB_TRACK" and t.GetLayer() == pcbnew.F_Cu and short(t.GetNetname()) == net
                     and any(spad.HitTest(q) for q in (t.GetStart(), t.GetEnd()))
                     and any(big.HitTest(q) for q in (t.GetStart(), t.GetEnd())) for t in board.GetTracks())
            msg.append(f"pin {strap} strap {'ok' if ok else 'MISSING'}")
            fail |= not ok
        if area:
            got = 0.0
            for z in board.Zones():
                if short(z.GetNetname()) == net and z.IsOnLayer(pcbnew.B_Cu) and not z.GetIsRuleArea():
                    poly = z.GetFilledPolysList(pcbnew.B_Cu)
                    if poly.Contains(big.GetPosition()):
                        got += poly.Area() / 1e12
            msg.append(f"{net} island on B.Cu {got:.1f} mm2 (min {area})")
            fail |= got < area
            gnd = [p for p in pads if short(p.GetNetname()) == "GND"]
            if gnd and net != "GND":
                msg.append("pad on GND")
                fail = True
        bad += fail
        print(f"thermal {ref}.{pad} {net}: " + ", ".join(msg) + ("  FAIL" if fail else ""))
    return bad


def check_clamp(board, fp, name):
    bad = 0
    clamped = CLAMPED.get(name, {})
    vc = {net: rating(fp[tvs], "vc") for net, tvs in clamped.items()}
    for net, tvs in clamped.items():
        if vc[net] is None:
            print(f"clamp {net}: {tvs} has no 'vc' in parts.py  FAIL")
            bad += 1
            continue
        refs = sorted({f.GetReference() for f in board.GetFootprints() for p in f.Pads()
                       if short(p.GetNetname()) == net}, key=lambda r: (r[0], int("".join(c for c in r if c.isdigit()) or 0)))
        for ref in refs:
            f = fp[ref]
            if ref == tvs:
                continue
            if ref in EXEMPT:
                print(f"clamp {net} {ref:4} {f.GetValue():12} exempt: {EXEMPT[ref]}")
                continue
            others = {short(p.GetNetname()) for p in f.Pads()} - {net, ""}
            if ref.startswith("J"):
                print(f"clamp {net} {ref:4} {f.GetValue():12} connector (cable side)")
                continue
            if ref[0] in "CDR":
                vr = rating(f, "vr")
                lim = None if vr is None else vr * (CAP_DERATE if ref[0] == "C" else 1.0)
                what = f"rated {vr} V" + (f" x {CAP_DERATE}" if ref[0] == "C" else "")
            else:
                lim = ABS_MAX.get(ref)
                what = f"abs max {lim} V"
            fail = lim is None or vc[net] > lim
            bad += fail
            print(f"clamp {net} {ref:4} {f.GetValue():12} Vc {vc[net]:5.1f} V vs {what if lim else 'NO RATING'}"
                  + (f" (to {'/'.join(sorted(others))})" if others and ref[0] in "CDR" else "") + ("  FAIL" if fail else ""))
    if name == "main-board" and "VIN_F" in vc:
        u, rt, rm, rb, pinmax, inout = EFUSE
        top, mid, bot = (ohms(fp[r].GetValue()) for r in (rt, rm, rb))
        v = vc["VIN_F"]
        ov, uv = v * bot / (top + mid + bot), v * (mid + bot) / (top + mid + bot)
        rev = v + VIN_MAX                 # negative input pulse clamped by bidirectional D2, +12V held up by C1
        for label, x, lim in (("OV pin", ov, pinmax), ("UV pin", uv, pinmax), ("IN-OUT reverse", rev, inout)):
            fail = x > lim
            bad += fail
            print(f"clamp {u} {label} at Vc {v} V: {x:.2f} V (max {lim})" + ("  FAIL" if fail else ""))
    return bad


def check_usb(board, fp, name):
    if name != "main-board":
        return 0
    bad = 0
    nets = (USB_VBUS,) + USB_DOWNSTREAM
    cap = {n: 0.0 for n in nets}
    for f in board.GetFootprints():
        ref = f.GetReference()
        pads = [short(p.GetNetname()) for p in f.Pads()]
        if USB_VBUS in pads and not (ref[0] in "CR" or ref in USB_ALLOWED):
            bad += 1
            print(f"usb attach: {ref} {f.GetValue()} on {USB_VBUS} bypasses the soft start  FAIL")
        c = farads(f.GetValue()) if ref.startswith("C") else None
        if c is None or len(set(pads)) < 2:
            continue
        for n in set(pads):             # any capacitor across a rail and another net loads that rail
            if n in cap:
                cap[n] += c * 1e6
    direct = cap[USB_VBUS]
    q = direct * 5.0
    sw, ctpin, vinpin = SOFT_START[name]
    ct = None
    if sw in fp:
        caps = {f.GetReference(): [p.GetNetname() for p in f.Pads()] for f in board.GetFootprints()
                if f.GetReference().startswith("C")}
        ref, msg = ct_cap(caps, fp[sw].FindPadByNumber(ctpin).GetNetname(), fp[sw].FindPadByNumber(vinpin).GetNetname())
        if msg:
            bad += 1
            print(f"usb attach: {sw} CT: {msg}  FAIL")
        else:
            ct = farads(fp[ref].GetValue())
    down = sum(cap[n] for n in USB_DOWNSTREAM)
    print("usb attach: " + ", ".join(f"{n} {cap[n]:.1f} uF" for n in nets))
    fail = direct > USB_CAP_LIMIT
    bad += fail
    print(f"usb attach: direct on {USB_VBUS} {direct:.1f} uF (limit {USB_CAP_LIMIT})" + ("  FAIL" if fail else ""))
    fail = q > USB_CHARGE_LIMIT
    bad += fail
    print(f"usb attach: direct charge on cold attach {q:.1f} uC (limit {USB_CHARGE_LIMIT:.0f} uC)" + ("  FAIL" if fail else ""))
    if not ct:
        return bad
    sr = SRON / (ct * 1e12) * SR_TOL             # mV/us = V/ms
    i_ma = down * sr                             # uF x V/ms = mA
    t_ms = 5.0 / (SRON / (ct * 1e12))
    fail = i_ma > USB_RAMP_LIMIT
    bad += fail
    print(f"usb attach: {sw} CT {ct * 1e9:.1f} nF: 5 V in {t_ms:.1f} ms nominal; {down:.1f} uF behind it at "
          f"<= {i_ma:.1f} mA (slew x {SR_TOL}, limit {USB_RAMP_LIMIT:.0f} mA)" + ("  FAIL" if fail else ""))
    return bad


def check_netclasses(board, name):
    """every net-class pattern in the project file names at least one net (rev 0.2 had 'VBUS' and
    'USB_D*' for /MCU/VBUS and /MCU/USB_D*: the class silently did not apply)"""
    import fnmatch
    import json
    pro = json.load(open(os.path.join(PCBDIR, name, name + ".kicad_pro")))
    nets = [str(n) for n in board.GetNetsByName().keys()]
    bad = 0
    for pat in pro["net_settings"].get("netclass_patterns") or []:
        m = [n for n in nets if fnmatch.fnmatchcase(n, pat["pattern"])]
        fail = not m
        bad += fail
        print(f"netclass {pat['netclass']:12} {pat['pattern']:18} {len(m)} nets" + ("  FAIL (matches nothing)" if fail else ""))
    return bad


def tomm(v):
    return (pcbnew.ToMM(v.x), pcbnew.ToMM(v.y))


def copper_path(board, net, a, b, tol=0.05):
    """shortest track/via path length (mm) between points a and b on one net, or None if not joined by
    tracks (pads joined only through a plane count as None: the plane path is not a loop length)"""
    nodes, adj = {}, {}

    def key(p):
        return (round(p[0] / tol), round(p[1] / tol))

    def edge(p, q, w):
        kp, kq = key(p), key(q)
        nodes[kp], nodes[kq] = p, q
        adj.setdefault(kp, []).append((kq, w))
        adj.setdefault(kq, []).append((kp, w))

    for t in board.GetTracks():
        if t.GetNetname() != net:
            continue
        if t.GetClass() == "PCB_VIA":
            p = tomm(t.GetPosition())
            nodes[key(p)] = p
        else:
            p, q = tomm(t.GetStart()), tomm(t.GetEnd())
            edge(p, q, math.dist(p, q))

    def near(pt, r):
        return [k for k, p in nodes.items() if math.dist(p, pt) <= r]

    # pads: connect every node inside the pad area to the pad centre
    src, dst = near(a[0], a[1]), near(b[0], b[1])
    if not src or not dst:
        return None
    dist = {k: math.dist(nodes[k], a[0]) for k in src}
    pq = [(d, k) for k, d in dist.items()]
    heapq.heapify(pq)
    dset = set(dst)
    while pq:
        d, k = heapq.heappop(pq)
        if d > dist.get(k, 1e9):
            continue
        if k in dset:
            return d + math.dist(nodes[k], b[0])
        for k2, w in adj.get(k, []):
            if d + w < dist.get(k2, 1e9):
                dist[k2] = d + w
                heapq.heappush(pq, (d + w, k2))
    return None


def check_capnets(board, name):
    if name not in CAP_NETS:
        return 0
    caps = {f.GetReference(): [p.GetNetname() for p in f.Pads()] for f in board.GetFootprints()
            if f.GetReference().startswith("C")}
    errs = cap_net_errors(caps, CAP_NETS[name])
    for e in errs:
        print(f"cap nets: {e}  FAIL")
    print(f"cap nets: {len(caps)} capacitors, {len(errs)} on unexpected nets")
    return len(errs)


def main(name="main-board"):
    board = pcbnew.LoadBoard(os.path.join(PCBDIR, name, name + ".kicad_pcb"))
    fp = {f.GetReference(): f for f in board.GetFootprints()}
    routed = any(t.GetClass() == "PCB_TRACK" for t in board.GetTracks())
    bad = 0
    print(f"{'part':6} {'value':10} {'pin':8} {'net':16} {'d mm':>6} {'path mm':>8}")
    second = [(r, (ic, pin)) for r, ic, pin in SECOND.get(name, [])]
    for ref, (ic, pin, *_) in list(DECOUPLE[name].items()) + list(NEAR.get(name, {}).items()) + second:
        ipad = next(p for p in fp[ic].Pads() if p.GetNumber() == pin)
        net = ipad.GetNetname()
        cpad = min((p for p in fp[ref].Pads() if p.GetNetname() == net),
                   key=lambda p: math.dist(tomm(p.GetPosition()), tomm(ipad.GetPosition())))
        d = math.dist(tomm(cpad.GetPosition()), tomm(ipad.GetPosition()))
        cls = "small" if small(fp[ref]) else ("shunt" if ref.startswith("D") else "bulk")
        path = None
        if routed and net not in ("GND", "+3V3"):        # plane nets: the via fan-out is the connection
            r = lambda p: max(pcbnew.ToMM(p.GetBoundingBox().GetWidth()), pcbnew.ToMM(p.GetBoundingBox().GetHeight())) / 2
            path = copper_path(board, net, (tomm(cpad.GetPosition()), r(cpad)), (tomm(ipad.GetPosition()), r(ipad)))
        fail = d > LIMIT[cls] or (path is not None and path > PATH_LIMIT[cls])
        bad += fail
        ps = f"{path:8.1f}" if path is not None else f"{'-':>8}"
        print(f"{ref:6} {fp[ref].GetValue():10} {ic + '.' + pin:8} {net[-16:]:16} {d:6.1f} {ps}" + ("  FAIL" if fail else ""))
    if name == "main-board":
        c1 = tomm(next(p for p in fp["C1"].Pads() if p.GetNetname() == "+12V").GetPosition())
        for pin in ("22", "28"):
            d = math.dist(c1, tomm(next(p for p in fp["U6"].Pads() if p.GetNumber() == pin).GetPosition()))
            fail = d > BULK_LIMIT
            bad += fail
            print(f"bulk C1 -> U6.{pin}: {d:.1f} mm (limit {BULK_LIMIT})" + ("  FAIL" if fail else ""))
        for a in ("J1", "U8", "U6"):
            for b in ("J10", "U7"):
                d = math.dist(tomm(fp[a].GetPosition()), tomm(fp[b].GetPosition()))
                fail = d < SEP_LIMIT
                bad += fail
                print(f"motor loop {a} -- {b}: {d:.1f} mm (min {SEP_LIMIT})" + ("  FAIL" if fail else ""))
    bad += check_thermal(board, fp, name)
    bad += check_clamp(board, fp, name)
    bad += check_usb(board, fp, name)
    bad += check_netclasses(board, name)
    bad += check_capnets(board, name)
    print("check_layout:", "FAIL" if bad else "ok", f"({bad} failures)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
