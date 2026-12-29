#!/usr/bin/env python3
"""Hall switch magnet model for the switch bench, phase 2 (DESIGN.md 4).

Target: Gateron KS-20 based magnetic switches on the KS-20 keyboard footprint. The stem magnet
is an axially magnetised NdFeB cylinder whose strength and height are FITTED to the public
KS-20 spec values (initial / total-travel flux at the keyboard sensor position), because the
real magnet size, grade and position inside the switch are not published.

Sensors on the swappable card (DESIGN 6.2, pcb/sensor-card):
  U1  SOT-23 linear Hall (MagnTek MT9102ET default; MT9101ET for strong magnets), card TOP side,
      at the switch centre = where KS-20 keyboard PCBs put it. Main sensor: results are given in
      its raw 12 bit ADC counts and mV (what a keyboard reads) and in mT via the nominal
      sensitivity.
  U2  optional TMAG5273 3-axis Hall (SOT-23-6, I2C), card BOTTOM side, coaxial under U1:
      absolute mT and Bx/By (magnetic wobble, no camera).

Outputs (results/): Bz vs travel at U1 and U2, start/bottom field, delta per 0.1 mm, U1 ADC
codes/counts with supply-ratiometric sensitivity, polarity, rail clipping and the datasheet
linear range (saturation check at bottom-out incl. spec tolerance corners), TMAG5273 range
check (A1/A2) and a per-axis noise budget (placeholders), Bx/By wobble sensitivity at U2,
socket height tolerance for a 1 % field comparison, allowed stray-field residual.

All magnet dimensions and die heights are ASSUMPTIONS (see ASSUMPTIONS); the bench measures the
real values. Sensor sensitivities are nominal catalogue values to be confirmed per datasheet.

usage: python3 magnet_sim.py            # writes results/ (md, json, png)
       python3 magnet_sim.py --check    # CI: model self-checks + sanity bounds, no plots
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import magpylib as magpy

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")

# ---------------------------------------------------------------- assumptions
# KS-20 public spec values (Gateron KS-20T product drawing, 2024): total travel 3.5 +-0.2 mm,
# N pole facing down, flux at the sensor: initial 120 +-15 Gs, total travel 700 +-80 Gs
# (Gateron states its flux numbers for a 1.2 mm PCB). Verify on a real switch (DESIGN 10).
KS20 = {
    "travel_mm": 3.5,
    "B_rest_mT": 12.0, "B_rest_tol_mT": 1.5,
    "B_bottom_mT": 70.0, "B_bottom_tol_mT": 8.0,
}
ASSUMPTIONS = {
    "magnet": "NdFeB cylinder, axially magnetised, N pole down (field at the sensor points -Z)",
    "diameter_mm": 4.0,            # assumed shape; strength and gap are fitted to the KS-20 spec
    "height_mm": 2.0,
    "card_mm": 1.2,                # sensor card thickness = Gateron's flux test PCB
    "die_above_pcb_mm": 0.55,      # Hall element height in a SOT-23 / SOT-23-6 body (both parts)
    "pivot_above_magnet_mm": 6.0,  # stem rock pivot above the magnet centre (housing guide)
    "adc_bits": 12,                # keyboard-class ADC: 12 bit, Vref = Vcc = 3.3 V (also the G474)
    "adc_vref_V": 3.3,
    "vcc_V": 3.3,
    "press_speed_mm_s": 0.5,
    "static_avg_s": 0.2,           # static wobble point averaging time
    "target_rel_pct": 1.0,         # batch comparison target for the field values
}
A = ASSUMPTIONS
# sensor die Z relative to U1's die (U1 on the card top, U2 on the card bottom, coaxial)
Z_U1 = 0.0
Z_U2 = -(A["die_above_pcb_mm"] + A["card_mm"] + A["die_above_pcb_mm"])
# alternative: U1 mounted on the card BOTTOM (if a real KS-20 keyboard turns out to do that)
Z_U1_BOTTOM_ALT = -(A["die_above_pcb_mm"] + A["card_mm"] + A["die_above_pcb_mm"])

# SOT-23 linear Hall sensors, catalogue values at Vcc 3.3 V (MagnTek MT910x family, LCSC listings
# and public datasheet summaries; confirm per datasheet): (name, LCSC, mV/mT at 3.3 V, linear range
# +-mT at 3.3 V, zero-field output as fraction of Vcc, output swing margin to the rails V).
# Sensitivity is ratiometric to Vcc. Polarity: a N pole on the marked (top) face drives the output
# DOWN from Vcc/2 (usual convention: S pole -> up). Verify with the first switch.
LINEAR_HALL = [
    ("MT9102ET (default)", "C5447698", 16.0, 85.0, 0.5, 0.2),
    ("MT9101ET (strong magnets)", "C2977713", 10.0, 135.0, 0.5, 0.2),
    ("MT9103ET (too sensitive for KS-20)", "C5447699", 21.5, 63.0, 0.5, 0.2),
]
DEFAULT_LINEAR = LINEAR_HALL[0][0]
POLARITY = -1          # output change sign for the KS-20 N-pole-down magnet over a top-side sensor

# TMAG5273 ranges (catalogue): A1 +-40 / +-80 mT, A2 +-133 / +-266 mT, 16 bit result registers.
# Noise: A1 +-40 uses TI's typical 125 uT rms (XY, 1x averaging, low-power mode); the other ranges
# are PLACEHOLDERS.  Conversion time: ~25 us per axis at 1x plus ~25 us sequence overhead (XYZ at
# 1x = 100 us), doubling per averaging step.  Verify against the datasheet before ordering.
TMAG_RANGES = {  # name: (+-range mT, sigma per conversion at 1x averaging, mT rms)
    "A1 +-40": (40.0, 0.125),
    "A1 +-80": (80.0, 0.15),
    "A2 +-133": (133.0, 0.25),
    "A2 +-266": (266.0, 0.40),
}
TMAG_T_AXIS_1X_MS = 0.025    # per axis at 1x averaging; doubles per averaging step (1, 2, 4, 8, 16, 32)
TMAG_T_OVERHEAD_MS = 0.025   # per conversion sequence (wake / settle), so XYZ at 1x = 0.100 ms
TMAG_AVG = (1, 2, 4, 8, 16, 32)
# MAG_CH_EN sequences the part supports (register codes 1h..Bh); it converts in this order and has
# no Z-first XYZ ("ZXY") mode.  Anything else is rejected by --check.
TMAG_SEQUENCES = ("X", "Y", "XY", "Z", "ZX", "YZ", "XYZ", "XYX", "YXY", "YZY", "XZX")
# I2C at 1 MHz (Fm+): register-pointer write (address + register, ~20 clocks incl. start/restart)
# then address + 8 data bytes (81 clocks) = ~0.10 ms per result set
I2C_READ_MS = 0.10
TMAG_CONFIGS = [  # (label, range, sequence, averaging, sample rate Hz, mode)
    # pressing: Z alone (the travel signal; no axis skew), 4x
    ("press, full travel (A1)", "A1 +-40", "Z", 4, 1000, "moving"),
    ("press, stronger magnet (A1)", "A1 +-80", "Z", 4, 1000, "moving"),
    # static wobble point: XYZ, 8x, one loaded window and two unloaded windows (before / after)
    ("wobble static point (A1)", "A1 +-40", "XYZ", 8, 250, "static"),
]

MM = 1e-3
STRAY_M = 0.05  # A*m^2, assumed stray dipole moment of a small motor (measure on the rig)


def magnet(D, H, Br):
    return magpy.magnet.Cylinder(polarization=(0, 0, -Br), dimension=(D * MM, H * MM))


def field_at(mag, centre_mm, sensors_mm, tilt_deg=0.0, pivot_mm=None):
    """B (mT) at sensor points for a magnet whose centre is at centre_mm, optionally tilted
    about the y axis around pivot_mm (default: magnet centre)."""
    m = mag.copy()
    m.position = np.array(centre_mm) * MM
    if tilt_deg:
        piv = np.array(pivot_mm if pivot_mm is not None else centre_mm) * MM
        m.rotate_from_angax(tilt_deg, "y", anchor=piv)
    return np.atleast_2d(magpy.getB(m, np.atleast_2d(np.asarray(sensors_mm, float)) * MM)) * 1e3


def bz_axis_analytic(Br, D, H, z_mm):
    """On-axis |Bz| of a cylinder, z measured from the near face (mT)."""
    R = D / 2
    return Br / 2 * ((z_mm + H) / math.hypot(R, z_mm + H) - z_mm / math.hypot(R, z_mm)) * 1e3


def fit_magnet(D, H, travel, b_rest, b_bottom):
    """Gap (magnet bottom face -> U1 die at bottom-out) and Br such that the on-axis field matches
    the spec at rest and at bottom-out (ratio fixes the gap, the absolute value fixes Br)."""
    lo, hi = 0.05, 8.0
    target = b_bottom / b_rest
    for _ in range(80):
        g = (lo + hi) / 2
        r = bz_axis_analytic(1.0, D, H, g) / bz_axis_analytic(1.0, D, H, g + travel)
        lo, hi = (g, hi) if r > target else (lo, g)
    g = (lo + hi) / 2
    return g, b_bottom / bz_axis_analytic(1.0, D, H, g)


def curve(mag, H, gap, travel, z_sensor, lateral=(0.0, 0.0)):
    """Field (mT, 3 components) at a sensor die z_sensor (relative to U1) along the travel."""
    pos = np.round(np.arange(0.0, travel + 1e-9, 0.1), 3)
    zc = Z_U1 + gap + (travel - pos) + H / 2
    s = [[lateral[0], lateral[1], z_sensor]]
    return pos, np.array([field_at(mag, (0, 0, z), s)[0] for z in zc])


def linear_codes(bz, sens_mV, rng, zero, margin):
    """U1 output voltage and 12 bit codes (ratiometric, polarity, rail clipping, linear range)."""
    vcc = A["vcc_V"]
    lsb = A["adc_vref_V"] / 2 ** A["adc_bits"]
    v0 = zero * vcc
    s = sens_mV / 1000.0
    v_ideal = v0 + POLARITY * s * np.abs(bz)           # POLARITY -1: output falls as |B| grows
    v = np.clip(v_ideal, margin, vcc - margin)
    clipped = (v_ideal <= margin) | (v_ideal >= vcc - margin)
    over_range = np.abs(bz) > rng
    return v, np.round(v / lsb), clipped, over_range, lsb


def tmag_seq_timing(axes, avg):
    """(sequence time ms, per-axis conversion midpoint before the end-of-conversion INT, us)"""
    t_axis = TMAG_T_AXIS_1X_MS * avg
    t_seq = TMAG_T_OVERHEAD_MS + t_axis * len(axes)
    mids = {a: -(len(axes) - k - 0.5) * t_axis * 1000 for k, a in enumerate(axes)}
    return t_seq, mids


def tmag_budget(dbz_rest, dbz_bottom, b_max_full, speed):
    rows = []
    for label, rng, axes, avg, rate, mode in TMAG_CONFIGS:
        R, s1 = TMAG_RANGES[rng]
        lsb = 2 * R / 65536
        t_seq, mids = tmag_seq_timing(axes, avg)
        t_set = t_seq + I2C_READ_MS
        sig = s1 / math.sqrt(avg)
        row = {"config": label, "range": rng, "axes": axes, "avg": avg, "rate_Hz": rate,
               "supported": axes in TMAG_SEQUENCES and avg in TMAG_AVG,
               "lsb_uT": lsb * 1e3, "t_seq_ms": t_seq, "t_set_ms": t_set, "fits_rate": t_set <= 1000 / rate,
               "axis_mid_before_int_us": mids, "sigma_sample_uT": sig * 1e3}
        if mode == "moving":
            n_win = rate * 0.1 / speed
            sig_diff = math.sqrt(2) * sig / math.sqrt(n_win)
            b_need = b_max_full
            row.update({"samples_per_0p1mm": n_win, "sigma_diff_uT": sig_diff * 1e3,
                        "rel_rest_pct": sig_diff / dbz_rest * 100, "rel_bottom_pct": sig_diff / dbz_bottom * 100,
                        "axis_skew_um": (max(mids.values()) - min(mids.values())) / 1000 * speed, "b_need_mT": b_need,
                        "headroom_pct": (R - b_need) / R * 100})
        else:
            n = rate * A["static_avg_s"]
            s_win = sig / math.sqrt(n)
            # wobble = loaded window - mean of the two unloaded windows (same length): sqrt(1 + 1/2)
            row.update({"samples": n, "sigma_static_uT": s_win * 1e3,
                        "sigma_wobble_uT": s_win * math.sqrt(1.5) * 1e3, "windows_s": A["static_avg_s"]})
        rows.append(row)
    return rows


def fmt(x, n=3):
    return f"{x:.{n}f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    fails = []
    D, H, T = A["diameter_mm"], A["height_mm"], KS20["travel_mm"]

    # self-check: magpylib on-axis vs analytic (magnitude)
    mag_t = magnet(D, H, 1.3)
    for z in (0.5, 1.0, 2.0, 4.0, 8.0):
        num = -field_at(mag_t, (0, 0, z + H / 2), [[0, 0, 0]])[0, 2]
        ana = bz_axis_analytic(1.3, D, H, z)
        if abs(num - ana) / ana > 1e-3:
            fails.append(f"axis check z={z}: magpylib {num:.4f} vs analytic {ana:.4f} mT")

    gap, Br = fit_magnet(D, H, T, KS20["B_rest_mT"], KS20["B_bottom_mT"])
    mag = magnet(D, H, Br)
    # corners of the spec tolerance: strength (Br) and position (gap) moved to hit the corners
    corners = {"nominal": (Br, gap)}
    for name, br_, bb_ in (("weak (rest -tol, bottom -tol)", KS20["B_rest_mT"] - KS20["B_rest_tol_mT"], KS20["B_bottom_mT"] - KS20["B_bottom_tol_mT"]),
                           ("strong (rest +tol, bottom +tol)", KS20["B_rest_mT"] + KS20["B_rest_tol_mT"], KS20["B_bottom_mT"] + KS20["B_bottom_tol_mT"]),
                           ("close (rest -tol, bottom +tol)", KS20["B_rest_mT"] - KS20["B_rest_tol_mT"], KS20["B_bottom_mT"] + KS20["B_bottom_tol_mT"]),
                           ("far (rest +tol, bottom -tol)", KS20["B_rest_mT"] + KS20["B_rest_tol_mT"], KS20["B_bottom_mT"] - KS20["B_bottom_tol_mT"])):
        g_, b_ = fit_magnet(D, H, T, br_, bb_)
        corners[name] = (b_, g_)

    res = {"assumptions": A, "ks20_spec": KS20, "fit": {"gap_bottom_mm": gap, "Br_T": Br}, "corners": {},
           "z_u2_mm": Z_U2}
    curves = {}
    for name, (br_, g_) in corners.items():
        m = magnet(D, H, br_)
        pos, b1 = curve(m, H, g_, T, Z_U1)
        _, b2 = curve(m, H, g_, T, Z_U2)
        _, b1alt = curve(m, H, g_, T, Z_U1_BOTTOM_ALT)
        curves[name] = (pos, b1, b2)
        bz1, bz2 = -b1[:, 2], -b2[:, 2]
        res["corners"][name] = {"Br_T": br_, "gap_bottom_mm": g_,
                                "U1_rest_mT": bz1[0], "U1_bottom_mT": bz1[-1],
                                "U2_rest_mT": bz2[0], "U2_bottom_mT": bz2[-1],
                                "U1_bottom_side_alt_rest_mT": -b1alt[0, 2], "U1_bottom_side_alt_bottom_mT": -b1alt[-1, 2]}
    pos, b1, b2 = curves["nominal"]
    bz1, bz2 = -b1[:, 2], -b2[:, 2]
    d1, d2 = np.diff(bz1), np.diff(bz2)
    res["U1"] = {"Bz_mT": bz1.tolist(), "dBz_per_0p1mm_mT": d1.tolist()}
    res["U2"] = {"Bz_mT": bz2.tolist(), "dBz_per_0p1mm_mT": d2.tolist()}

    # U1 linear sensors: codes / mV / mT, saturation over all corners
    lin = []
    for name, lcsc, sens, rng, zero, margin in LINEAR_HALL:
        v, code, clip, over, lsb = linear_codes(bz1, sens, rng, zero, margin)
        dcode = np.abs(np.diff(code))
        worst = {}
        for cn, (cp, c1, _) in curves.items():
            vv, cc, cl, ov, _ = linear_codes(-c1[:, 2], sens, rng, zero, margin)
            worst[cn] = {"bottom_V": float(vv[-1]), "bottom_code": float(cc[-1]),
                         "clipped": bool(cl.any()), "over_linear_range": bool(ov.any()),
                         "first_over_range_mm": float(cp[np.argmax(ov)]) if ov.any() else None}
        lin.append({"sensor": name, "lcsc": lcsc, "mV_per_mT": sens, "range_mT": rng,
                    "zero_V": zero * A["vcc_V"], "zero_code": zero * A["vcc_V"] / lsb,
                    "rest_V": float(v[0]), "rest_code": float(code[0]), "bottom_V": float(v[-1]), "bottom_code": float(code[-1]),
                    "stroke_counts": float(abs(code[-1] - code[0])),
                    "counts_per_0p1mm_rest": float(dcode[0]), "counts_per_0p1mm_bottom": float(dcode[-1]),
                    "mV_per_0p1mm_rest": float(abs(v[1] - v[0]) * 1e3), "mV_per_0p1mm_bottom": float(abs(v[-1] - v[-2]) * 1e3),
                    "clipped_nominal": bool(clip.any()), "over_range_nominal": bool(over.any()),
                    "corners": worst, "codes": code.tolist()})
    res["linear"] = lin
    lsb_mV = A["adc_vref_V"] / 2 ** A["adc_bits"] * 1e3

    # TMAG5273 range + budget at U2
    b2_max = max(float(np.max(np.abs(c[2]))) for c in curves.values())
    tm = tmag_budget(d2[0], d2[-1], b2_max, A["press_speed_mm_s"])
    res["tmag"] = tm
    res["tmag_b_max_mT"] = b2_max

    # magnetic wobble at U2 (rest pose, the stem unpressed): Bx for lateral offset and tilt
    zc_rest = Z_U1 + gap + T + H / 2
    s2 = [[0, 0, Z_U2]]
    wob = {}
    for dx in (0.02, 0.05, 0.1, 0.2):
        wob[f"dx{dx:.2f}"] = float(field_at(mag, (dx, 0, zc_rest), s2)[0, 0])
    for t in (0.5, 1.0, 2.0):
        wob[f"tilt{t:.1f}_centre"] = float(field_at(mag, (0, 0, zc_rest), s2, t)[0, 0])
        wob[f"tilt{t:.1f}_pivot"] = float(field_at(mag, (0, 0, zc_rest), s2, t, (0, 0, zc_rest + A["pivot_above_magnet_mm"]))[0, 0])
    h = 0.01
    S_x = (field_at(mag, (h, 0, zc_rest), s2)[0, 0] - field_at(mag, (-h, 0, zc_rest), s2)[0, 0]) / (2 * h)
    wob["S_x_mT_per_mm"] = float(S_x)
    st0 = [r for r in tm if "sigma_static_uT" in r][0]
    sig_static = st0["sigma_static_uT"]
    # the reported wobble is loaded - mean(unloaded before, after): its noise sets the resolution
    wob["lateral_resolution_um"] = st0["sigma_wobble_uT"] / 1000 / abs(S_x) * 1000
    wob["dBz_U2_dx0.05_uT"] = float((field_at(mag, (0.05, 0, zc_rest), s2)[0, 2] - field_at(mag, (0, 0, zc_rest), s2)[0, 2]) * 1000)
    res["wobble_U2"] = wob

    # socket height and stray field (U1, the keyboard sensor)
    def rel10(zc):
        b0 = field_at(mag, (0, 0, zc), [[0, 0, Z_U1]])[0, 2]
        bu = field_at(mag, (0, 0, zc + 0.01), [[0, 0, Z_U1]])[0, 2]
        return (bu - b0) / b0 * 100
    rel_rest, rel_bot = rel10(zc_rest), rel10(Z_U1 + gap + H / 2)
    h_tol = 10 * A["target_rel_pct"] / abs(rel_bot)
    stray_allow = d1[0] * 1000 * A["target_rel_pct"] / 100
    res.update({"height_rel_per_10um_rest_pct": rel_rest, "height_rel_per_10um_bottom_pct": rel_bot,
                "height_tolerance_um_for_target": h_tol, "stray_residual_allowed_uT": stray_allow})

    # ---------------------------------------------------------- sanity bounds for CI
    if abs(bz1[0] - KS20["B_rest_mT"]) > 0.05 or abs(bz1[-1] - KS20["B_bottom_mT"]) > 0.1:
        fails.append(f"fit does not reproduce the KS-20 spec: {bz1[0]:.2f} / {bz1[-1]:.2f} mT")
    if not (0.9 < Br < 1.45):
        fails.append(f"fitted Br {Br:.3f} T is not a plausible NdFeB grade for the assumed D{D}x{H} magnet")
    if not (1.0 < gap < 5.0):
        fails.append(f"fitted bottom gap {gap:.2f} mm implausible")
    if not np.all(d1 > 0) or not np.all(d2 > 0):
        fails.append("Bz not monotonic with travel")
    mt = lin[0]
    if mt["clipped_nominal"] or mt["over_range_nominal"]:
        fails.append("default U1 sensor saturates at the nominal KS-20 bottom-out")
    if any(c["clipped"] or c["over_linear_range"] for c in mt["corners"].values()):
        fails.append("default U1 sensor saturates within the KS-20 spec tolerance")
    if not lin[2]["corners"]["strong (rest +tol, bottom +tol)"]["over_linear_range"]:
        fails.append("expected the MT9103ET to exceed its linear range at a strong KS-20 bottom-out (check the table)")
    if mt["counts_per_0p1mm_rest"] < 2:
        fails.append("U1 rest resolution below 2 counts per 0.1 mm")
    full = [r for r in tm if r["config"].startswith("press, full travel")][0]
    if full["headroom_pct"] < 10:
        fails.append(f"TMAG5273 A1 +-40 mT headroom {full['headroom_pct']:.0f} % at U2 (need >= 10 %)")
    for r in tm:
        if not r["supported"]:
            fails.append(f"TMAG config {r['config']}: sequence {r['axes']} / {r['avg']}x is not a TMAG5273 mode")
        if not r["fits_rate"]:
            fails.append(f"TMAG config {r['config']}: {r['t_set_ms']:.2f} ms exceeds the sample period")
    if abs(tmag_seq_timing("XYZ", 1)[0] - 0.100) > 1e-9:
        fails.append("TMAG timing model: XYZ at 1x should take 0.100 ms")
    if not (5 < h_tol < 20):
        fails.append(f"height tolerance {h_tol:.1f} um outside 5-20")
    if abs(wob["dx0.05"]) < 3 * sig_static / 1000:
        fails.append("U2 Bx for a 0.05 mm offset is below 3 sigma of the static noise")

    # ------------------------------------------------------------- report
    L = []
    L.append("# 자석축 스위치 자석 시뮬레이션 결과 (2단계, KS-20)\n")
    L.append(f"`magnet_sim.py`가 생성. magpylib {magpy.__version__}. 자석 치수와 다이 높이는 **가정값**, 세기와 간격은 KS-20 공개 사양에 **맞춘 값**입니다(DESIGN.md 4장).\n")
    L.append("## 가정과 맞춤\n")
    L.append(f"- KS-20 공개 사양(Gateron 제품 도면): 이동 {T} mm, N극 아래, 시작 {KS20['B_rest_mT']} ± {KS20['B_rest_tol_mT']} mT, "
             f"바닥 {KS20['B_bottom_mT']} ± {KS20['B_bottom_tol_mT']} mT(1.2 mm PCB 기준). 키보드 센서 자리(U1 다이)의 값으로 봅니다.")
    for k, val in A.items():
        L.append(f"- `{k}` = {val}")
    L.append(f"- 맞춘 값(⌀{D} × {H} mm 가정): **Br {Br:.3f} T, 바닥에서 자석 아랫면 → U1 다이 {gap:.2f} mm**(쉼 {gap + T:.2f} mm).")
    L.append(f"- 다이 위치: U1 = 카드 윗면 + {A['die_above_pcb_mm']} mm, U2(TMAG5273, 카드 밑면) = U1 아래 {abs(Z_U2):.2f} mm, 같은 축.\n")
    L.append("## 사양 허용 범위의 모서리 (세기와 간격을 모서리 값에 다시 맞춤)\n")
    L.append("| 모서리 | Br (T) | 바닥 간격 (mm) | U1 쉼 (mT) | U1 바닥 (mT) | U2 쉼 (mT) | U2 바닥 (mT) | (참고) U1을 카드 밑면에 둘 때 쉼 / 바닥 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for n, r in res["corners"].items():
        L.append(f"| {n} | {r['Br_T']:.3f} | {r['gap_bottom_mm']:.2f} | {r['U1_rest_mT']:.1f} | {r['U1_bottom_mT']:.1f} | "
                 f"{r['U2_rest_mT']:.2f} | {r['U2_bottom_mT']:.1f} | {r['U1_bottom_side_alt_rest_mT']:.2f} / {r['U1_bottom_side_alt_bottom_mT']:.1f} |")
    L.append("\nclose/far 모서리는 쉼과 바닥이 반대 방향 끝인 경우라 같은 ⌀4 × 2 자석으로 맞추면 Br이 물리적이지 않은 값(0.7, 2.0 T)이 됩니다. "
             "자석 등급이 아니라 **사양 안에서 가능한 곡선 모양의 범위**를 보려는 모서리입니다.")
    L.append("\n## 위치별 Bz와 0.1 mm당 변화 (기본)\n")
    L.append("| 이동 (mm) | U1 Bz (mT) | U1 ΔBz/0.1 mm | U2 Bz (mT) | U2 ΔBz/0.1 mm | U1 코드 (MT9102ET) |")
    L.append("|---|---|---|---|---|---|")
    for i in range(0, len(pos), 5):
        dd1 = fmt(d1[i]) if i < len(d1) else "-"
        dd2 = fmt(d2[i]) if i < len(d2) else "-"
        L.append(f"| {pos[i]:.1f} | {fmt(bz1[i], 2)} | {dd1} | {fmt(bz2[i], 2)} | {dd2} | {mt['codes'][i]:.0f} |")
    if (len(pos) - 1) % 5:
        L.append(f"| {pos[-1]:.1f} | {fmt(bz1[-1], 2)} | - | {fmt(bz2[-1], 2)} | - | {mt['codes'][-1]:.0f} |")
    L.append(f"\n## U1 선형 홀 센서: 키보드가 읽는 값 (Vcc {A['vcc_V']} V, 12비트 {A['adc_vref_V']} V ADC, 1 LSB = {lsb_mV:.3f} mV)\n")
    L.append("감도는 공급 전압에 비례(비율식), 영점 Vcc/2, 출력 한계 레일 − 0.2 V(가정), N극이 윗면에 오면 출력이 **내려감**(가정, 첫 스위치에서 확인). "
             "'선형 범위 밖'은 카탈로그 선형 범위를 넘는 자기장(출력이 레일에 닿기 전이라도 비선형)입니다.\n")
    L.append("| 센서 | LCSC | mV/mT | 선형 범위 mT | 쉼 코드 (V) | 바닥 코드 (V) | 스트로크 카운트 | 쉼 카운트/0.1 mm (mV) | 바닥 카운트/0.1 mm (mV) | 사양 모서리에서 포화 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for c in lin:
        bad = [n.split(" ")[0] for n, w in c["corners"].items() if w["clipped"] or w["over_linear_range"]]
        L.append(f"| {c['sensor']} | {c['lcsc']} | {c['mV_per_mT']} | ±{c['range_mT']:.0f} | {c['rest_code']:.0f} ({c['rest_V']:.3f}) | "
                 f"{c['bottom_code']:.0f} ({c['bottom_V']:.3f}) | {c['stroke_counts']:.0f} | {c['counts_per_0p1mm_rest']:.0f} ({c['mV_per_0p1mm_rest']:.1f}) | "
                 f"{c['counts_per_0p1mm_bottom']:.0f} ({c['mV_per_0p1mm_bottom']:.1f}) | {', '.join(bad) if bad else '없음'} |")
    L.append(f"\n- 기본 MT9102ET: 가장 센 모서리 바닥 {mt['corners']['strong (rest +tol, bottom +tol)']['bottom_V']:.3f} V "
             f"(코드 {mt['corners']['strong (rest +tol, bottom +tol)']['bottom_code']:.0f}), 선형 범위 ±{mt['range_mT']:.0f} mT 안. "
             "더 센 자석(다른 KS-20 변형, 1 mm 얇은 판)이면 MT9101ET(같은 SOT-23 자리)로 바꿉니다.")
    L.append("- mT 값은 `코드 → V → (V − 영점)/감도`로 공칭 감도를 써서 냅니다. 카드 교정(높이 계단 지그, U2 TMAG5273의 절대 mT)이 감도를 카드별로 바꿉니다.")
    L.append("\n## U2 TMAG5273 범위, 순서, 시간, 잡음 예산\n")
    L.append(f"U2 최대 |B| = {b2_max:.1f} mT(모든 사양 모서리). 결과 레지스터 16비트(LSB = 2·범위/65536). 잡음은 A1 ±40에 TI 대표값 125 µT(1×, XY, 저전력), 다른 범위는 자리 표시 값. "
             f"변환 시간 = 순서 오버헤드 {TMAG_T_OVERHEAD_MS * 1000:.0f} µs + 축당 {TMAG_T_AXIS_1X_MS * 1000:.0f} µs × 평균(XYZ 1× = 100 µs), "
             f"I²C 읽기(1 MHz, 레지스터 지정 + 주소와 8바이트) {I2C_READ_MS} ms. 데이터시트로 확정할 값입니다. "
             "누름은 **Z만**(축 사이 시각 차 없음), 정지점은 **XYZ**입니다. `--check`가 지원하지 않는 순서와 평균을 거부합니다.\n")
    L.append("| 설정 | 범위 | 순서 | 평균 | Hz | LSB µT | 한 세트 ms | 샘플 잡음 µT | 범위 여유 | ΔBz/0.1 mm σ µT | 쉼 대비 | 바닥 대비 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in tm:
        if "sigma_diff_uT" in r:
            L.append(f"| {r['config']} | {r['range']} | {r['axes']} | {r['avg']} | {r['rate_Hz']} | {r['lsb_uT']:.1f} | {r['t_set_ms']:.2f} | "
                     f"{r['sigma_sample_uT']:.0f} | {r['headroom_pct']:.0f} % | {r['sigma_diff_uT']:.1f} | {r['rel_rest_pct']:.1f} % | {r['rel_bottom_pct']:.2f} % |")
    st = [r for r in tm if "sigma_static_uT" in r][0]
    L.append(f"\n- 정지점({st['range']}, {st['axes']}, 평균 {st['avg']}, {st['rate_Hz']} Hz × {A['static_avg_s']} s = {st['samples']:.0f} 세트): 창 하나의 Bx/By σ ≈ {st['sigma_static_uT']:.2f} µT. "
             f"흔들림 = 하중 창 − 무하중 창 두 개(앞, 뒤, 같은 길이)의 평균이므로 σ × √1.5 ≈ **{st['sigma_wobble_uT']:.2f} µT**.")
    L.append("- 축 시각: TMAG5273은 MAG_CH_EN 순서대로 한 축씩 변환합니다(지원 순서 " + ", ".join(TMAG_SEQUENCES) + "; Z를 먼저 하는 XYZ는 없음). "
             "변환 끝 INT 하강을 TIM2로 찍고, 축 k의 변환 가운데 시각 = INT − (n − k − 0.5) × 축 변환 시간으로 그 시각의 위치를 씁니다: " +
             "; ".join(f"{r['axes']} {r['avg']}× → " + ", ".join(f"{a} {t:.0f} µs" for a, t in r['axis_mid_before_int_us'].items()) for r in tm) + ".")
    L.append("\n## 자기 흔들림 (U2 Bx/By, 쉼 자세; 카메라 없음)\n")
    L.append("| 자석 움직임 | U2 Bx (µT) |")
    L.append("|---|---|")
    for dx in ("0.02", "0.05", "0.10", "0.20"):
        L.append(f"| 옆밀림 {dx} mm | {wob['dx' + dx] * 1000:.1f} |")
    for t in ("0.5", "1.0", "2.0"):
        L.append(f"| 기울기 {t}° (자석 중심 기준) | {wob['tilt' + t + '_centre'] * 1000:.1f} |")
        L.append(f"| 기울기 {t}° (자석 위 {A['pivot_above_magnet_mm']} mm 축) | {wob['tilt' + t + '_pivot'] * 1000:.1f} |")
    L.append(f"\n- S_x = {S_x:.3f} mT/mm → 흔들림 잡음 {st['sigma_wobble_uT']:.2f} µT에서 옆밀림 분해능 약 **{wob['lateral_resolution_um']:.1f} µm**(자석 중심 기준, 기울기와 섞임).")
    L.append(f"- 옆밀림 0.05 mm의 U2 Bz 변화 {wob['dBz_U2_dx0.05_uT']:.2f} µT: 흔들림은 Bz(키보드 값)에 거의 안 보이고 Bx/By에만 보입니다.")
    L.append("- 자석 신호 하나로는 옆밀림과 기울기를 가를 수 없으므로, 페이지는 **자기 흔들림을 µT(Bx/By)와 'S_x로 환산한 자석 등가 옆밀림 µm'**으로만 냅니다. "
             "스템 윗면의 물리적 µm 흔들림은 광학 또는 접촉식 변위 센서가 있어야 합니다(DESIGN 5.4).")
    L.append("\n## 비교 오차 목표에서 나온 허용값 (U1)\n")
    L.append(f"- 높이: 10 µm당 쉼 {rel_rest:.2f} %, 바닥 {rel_bot:.2f} %. 바닥 자성 {A['target_rel_pct']:.0f} % 비교에는 높이만으로 **{h_tol:.1f} µm** 이내.")
    L.append(f"- 주변 자성: 첫 0.1 mm ΔBz {d1[0] * 1000:.0f} µT의 {A['target_rel_pct']:.0f} % → 차동 잔차 **{stray_allow:.1f} µT** 이내.")
    L.append("\n## 주변 자성 부품의 영향 (점 쌍극자, 가정 모멘트)\n")
    L.append(f"작은 모터의 누설을 쌍극자 m = {STRAY_M} A·m²로 가정(실측으로 바꿀 값). 축 위 최악 2m 기준.\n")
    L.append("| 거리 (mm) | 센서에서 B (µT) | U1 첫 0.1 mm ΔBz 대비 |")
    L.append("|---|---|---|")
    res["stray_dipole_uT"] = {}
    for r_mm in (50, 80, 100, 150):
        b_uT = 1e-7 * 2 * STRAY_M / (r_mm * 1e-3) ** 3 * 1e6
        res["stray_dipole_uT"][r_mm] = b_uT
        L.append(f"| {r_mm} | {b_uT:.1f} | {b_uT / (d1[0] * 1000) * 100:.1f} % |")
    L.append("\n## 그림\n\n- `b_vs_travel.png`: U1, U2의 Bz-이동(사양 모서리 포함)\n- `u1_codes.png`: U1 ADC 코드-이동(센서별, 포화 표시)\n- `dbz_per_0p1mm.png`: 0.1 mm당 ΔBz\n- `wobble_bx.png`: U2 Bx-옆밀림/기울기\n")
    md = "\n".join(L) + "\n"

    if fails:
        print("FAIL:\n  " + "\n  ".join(fails))
        sys.exit(1)
    if args.check:
        print(md)
        print("OK")
        return
    os.makedirs(OUT, exist_ok=True)
    for f in ("summary.md",):
        with open(os.path.join(OUT, f), "w") as fh:
            fh.write(md)

    def conv(o):
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.bool_):
            return bool(o)
        raise TypeError(type(o))
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(res, f, indent=1, default=conv)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 4.2))
    for n, (p, c1, c2) in curves.items():
        lw = 2 if n == "nominal" else 0.9
        ax.plot(p, -c1[:, 2], lw=lw, color="C0", alpha=1 if n == "nominal" else .5, label="U1 (top, keyboard)" if n == "nominal" else None)
        ax.plot(p, -c2[:, 2], lw=lw, color="C1", alpha=1 if n == "nominal" else .5, label="U2 TMAG5273 (bottom)" if n == "nominal" else None)
    ax.set_xlabel("travel (mm, 0 = rest)"); ax.set_ylabel("|Bz| at the die (mT)")
    ax.set_title("KS-20 fit: Bz vs travel (thin = spec tolerance corners)"); ax.grid(alpha=.3); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "b_vs_travel.png"), dpi=130)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    for c in lin:
        ax.plot(pos, c["codes"], label=f"{c['sensor']} ({c['mV_per_mT']} mV/mT)")
    ax.axhline(0.2 / (lsb_mV / 1000), color="k", ls=":", lw=0.8, label="output limit (rail - 0.2 V)")
    ax.set_xlabel("travel (mm)"); ax.set_ylabel("12 bit ADC code (3.3 V)")
    ax.set_title("U1 raw ADC code vs travel (nominal KS-20)"); ax.grid(alpha=.3); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "u1_codes.png"), dpi=130)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.plot(pos[:-1] + 0.05, d1, label="U1"); ax.plot(pos[:-1] + 0.05, d2, label="U2")
    ax.set_yscale("log"); ax.set_xlabel("travel (mm)"); ax.set_ylabel("dBz per 0.1 mm (mT)")
    ax.set_title("magnetic resolution per 0.1 mm"); ax.grid(alpha=.3, which="both"); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "dbz_per_0p1mm.png"), dpi=130)
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.8))
    for dx in (0.05, 0.1, 0.2):
        bx = [field_at(mag, (dx, 0, Z_U1 + gap + (T - p) + H / 2), s2)[0, 0] * 1000 for p in pos]
        axs[0].plot(pos, bx, label=f"offset {dx} mm")
    for t in (0.5, 1, 2):
        bx = [field_at(mag, (0, 0, Z_U1 + gap + (T - p) + H / 2), s2, t)[0, 0] * 1000 for p in pos]
        axs[1].plot(pos, bx, label=f"tilt {t} deg (magnet centre)")
    for a_, tt in zip(axs, ("lateral offset", "tilt")):
        a_.set_xlabel("travel (mm)"); a_.set_ylabel("U2 Bx (uT)"); a_.set_title(tt); a_.grid(alpha=.3); a_.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "wobble_bx.png"), dpi=130)
    print(md)


if __name__ == "__main__":
    main()
