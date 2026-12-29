#!/usr/bin/env python3
"""Hall-effect switch magnet model for the switch bench design study (DESIGN.md 4).

Models the stem magnet of a typical magnetic (Hall) keyboard switch as an axially
magnetised NdFeB cylinder and predicts, at a sensor placed under the switch centre
like on a keyboard PCB:
  - Bz vs travel (start/bottom field), dBz per 0.1 mm across the travel
  - what that is in ADC counts for 1D linear Hall sensors read by a 12-bit ADC
  - Bx sensitivity to lateral magnet offset (0.05-0.2 mm) and to tilt (1-3 deg)
  - field sensitivity to socket height/lateral error (needed socket repeatability)
  - tilt/translation inversion with the rotation term: x_top = x_mag + L*theta and
    Bx = S_x*x_mag + S_theta*theta, solved jointly, measurement covariance propagated
    (camera + Bx noise + per-axis calibration error); the bias of ignoring S_theta;
    the same covariance for a second 3-axis sensor 1.6 mm lower (PCB bottom)
  - a TMAG5170-class noise budget per axis, range and averaging for the moving press
    (Z, then X, Y converted one after another) and for static wobble points
  - 1D sensor ADC counts with supply-ratiometric sensitivity, zero-field output,
    polarity and output/ADC saturation (saturated positions get no count)
  - socket height tolerance for a 1 % field comparison, allowed stray-field residual

All magnet dimensions, grade and gaps are ASSUMPTIONS (see ASSUMPTIONS below);
the bench measures the real values. Sensor sensitivities are class-nominal
values to be confirmed in each datasheet.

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
ASSUMPTIONS = {
    "magnet": "NdFeB cylinder, axially magnetised, N up (Bz > 0 at the sensor)",
    "Br_T": 1.32,              # N45-class remanence
    "diameter_mm": 3.0,
    "height_mm": 2.0,
    "travel_mm": 4.0,          # total travel (stroke)
    "gap_bottom_mm": 2.0,      # magnet bottom face -> Hall die at bottom-out
    "pivot_above_magnet_mm": 6.0,  # stem rock pivot above the magnet centre (housing guide)
    "pcb_mm": 1.6,             # second sensor on PCB bottom: 1.6 mm lower
    "adc_bits": 12,
    "adc_vref_V": 3.3,
    "sensor_noise_mT_rms": 0.05,   # legacy single number, kept for the old resolution line only
    "L_top_above_magnet_centre_mm": 12.25,   # stub top above magnet centre (CAD: 14.80 - 2.55)
    "camera_sigma_um": 1.0,        # top-target centroid, static, averaged (assumed, verify on rig)
    "cal_rel_sigma": 0.03,         # per-axis sensitivity calibration (S_x, S_theta), 1 sigma
    "press_speed_mm_s": 0.5,
    "static_avg_s": 0.2,           # static wobble point averaging time
    "target_rel_pct": 1.0,         # batch comparison target for the field values
}
# TMAG5170-class noise placeholders (mT rms per sample, 1x averaging), per range. NOT datasheet
# values: deliberately conservative guesses to be replaced by datasheet/measured numbers before
# ordering. Effective 12 bit output assumed for the LSB (2*range/4096).
TMAG_RANGES = {  # name: (+-range mT, sigma_1x mT rms)
    "A1 +-25": (25.0, 0.08),
    "A1 +-100": (100.0, 0.15),
    "A2 +-300": (300.0, 0.40),
}
TMAG_T_AXIS_1X_MS = 0.1   # assumed conversion time per axis at 1x; doubles per averaging step
TMAG_CONFIGS = [  # (label, range, axes in conversion order, averaging, sample rate Hz, mode)
    ("press, rest half", "A1 +-25", "ZXY", 2, 1000, "moving"),
    ("press, full travel", "A1 +-100", "ZXY", 2, 1000, "moving"),
    ("press, full travel (strong magnet)", "A2 +-300", "ZXY", 2, 1000, "moving"),
    ("wobble static point", "A1 +-25", "XYZ", 8, 250, "static"),
]
# 1D linear Hall classes, nominal sensitivity at 3.3 V (confirm per datasheet / variant)
# (name, mV/mT at V_spec, V_spec, ratiometric, zero-field output as fraction of Vcc (or V if
# absolute), bipolar, output swing margin to the rails V). Class-nominal assumptions, confirm
# per datasheet/variant; the bench runs them at Vcc = 3.3 V into a 12 bit 3.3 V ADC.
LINEAR_HALL = [
    ("SS49E-class (bipolar, 5 V spec)", 14.0, 5.0, True, 0.5, True, 0.2),
    ("DRV5056-class 25 mV/mT (unipolar)", 25.0, 3.3, True, 0.6 / 3.3, False, 0.2),
    ("DRV5056-class 50 mV/mT (unipolar)", 50.0, 3.3, True, 0.6 / 3.3, False, 0.2),
]
VCC = 3.3
VARIANTS = [  # (label, D, H, Br, gap_bottom)
    ("nominal D3x2 N45 gap2.0", 3.0, 2.0, 1.32, 2.0),
    ("close  D3x2 N45 gap1.0", 3.0, 2.0, 1.32, 1.0),
    ("far    D3x2 N45 gap3.0", 3.0, 2.0, 1.32, 3.0),
    ("big    D4x2 N45 gap2.0", 4.0, 2.0, 1.32, 2.0),
    ("tall   D3x3 N45 gap2.0", 3.0, 3.0, 1.32, 2.0),
    ("weak   D3x2 N35 gap2.0", 3.0, 2.0, 1.20, 2.0),
]

MM = 1e-3
STRAY_M = 0.05  # A*m^2, assumed stray dipole moment of a small motor (measure on the rig)


def magnet(D, H, Br):
    return magpy.magnet.Cylinder(polarization=(0, 0, Br), dimension=(D * MM, H * MM))


def field_at(mag, centre_mm, sensors_mm, tilt_deg=0.0, pivot_mm=None):
    """B (mT) at sensor points for a magnet whose centre is at centre_mm,
    optionally tilted about the y axis around pivot_mm (default: magnet centre)."""
    m = mag.copy()
    m.position = np.array(centre_mm) * MM
    if tilt_deg:
        piv = np.array(pivot_mm if pivot_mm is not None else centre_mm) * MM
        m.rotate_from_angax(tilt_deg, "y", anchor=piv)
    return np.atleast_2d(magpy.getB(m, np.atleast_2d(np.asarray(sensors_mm, float)) * MM)) * 1e3


def bz_axis_analytic(Br, D, H, z_mm):
    """On-axis Bz of a cylinder, z measured from the near face (mT)."""
    R = D / 2
    return Br / 2 * ((z_mm + H) / math.hypot(R, z_mm + H) - z_mm / math.hypot(R, z_mm)) * 1e3


def analyse(D, H, Br, gap_bottom, travel, pivot, pcb):
    mag = magnet(D, H, Br)
    pos = np.round(np.arange(0.0, travel + 1e-9, 0.1), 3)          # travel 0 = rest
    zc = gap_bottom + (travel - pos) + H / 2                        # magnet centre height
    s0 = np.array([[0, 0, 0]])
    bz = np.array([field_at(mag, (0, 0, z), s0)[0, 2] for z in zc])
    dbz = np.diff(bz)                                               # per 0.1 mm step
    # lateral offset and tilt (rest and bottom)
    lat = {}
    for name, z in (("rest", zc[0]), ("bottom", zc[-1])):
        r = {}
        for dx in (0.05, 0.1, 0.2):
            b = field_at(mag, (dx, 0, z), s0)[0]
            r[f"dx{dx:.2f}"] = {"Bx": b[0], "dBz": b[2] - field_at(mag, (0, 0, z), s0)[0, 2]}
        for t in (1.0, 2.0, 3.0):
            b_c = field_at(mag, (0, 0, z), s0, t)[0]
            b_p = field_at(mag, (0, 0, z), s0, t, (0, 0, z + pivot))[0]
            r[f"tilt{t:.0f}"] = {"Bx_about_centre": b_c[0], "Bx_about_pivot": b_p[0],
                                 "lateral_at_magnet_mm": pivot * math.sin(math.radians(t))}
        # socket repeatability: dBz per 0.01 mm height, Bz change for 0.05 mm lateral
        b_up = field_at(mag, (0, 0, z + 0.01), s0)[0, 2]
        b0 = field_at(mag, (0, 0, z), s0)[0, 2]
        r["dBz_per_10um_height"] = b_up - b0
        r["dBz_rel_per_10um_height_pct"] = (b_up - b0) / b0 * 100
        # two-sensor separation (top die + PCB-bottom die)
        s2 = np.array([[0, 0, 0], [0, 0, -pcb]])
        gx_t = field_at(mag, (0.1, 0, z), s2)[:, 0] / 0.1          # mT per mm translation
        gx_r = field_at(mag, (0, 0, z), s2, 1.0)[:, 0]               # mT per deg about centre
        A = np.array([gx_t, gx_r]).T
        r["two_sensor_cond_mm_deg"] = float(np.linalg.cond(A))      # unit dependent, info only
        r["two_sensor_J"] = A.tolist()
        r["Bx_per_mm"] = gx_t[0]
        r["Bx_per_deg_centre"] = gx_r[0]
        lat[name] = r
    return pos, bz, dbz, lat


def tilt_inversion(mag, z_centre, L, sig_top_mm, sig_b_mT, cal_rel, pcb):
    """Joint inversion of the observed top displacement and the magnet-side Bx.

    Unknowns: magnet-centre lateral offset x_mag (mm) and stem rotation theta (rad) about the
    magnet centre. Observations: x_top = x_mag + L*theta (camera), Bx = S_x*x_mag + S_t*theta.
    S_x and S_t must be calibrated independently (card-only XY and tilt jig, DESIGN 5.4); the
    simulation gives their expected values. Returns sensitivities, the naive bias, and the
    propagated 1 sigma of x_mag and theta (measurement noise + calibration error)."""
    s0 = [[0, 0, 0]]
    h = 0.01
    S_x = (field_at(mag, (h, 0, z_centre), s0)[0, 0] - field_at(mag, (-h, 0, z_centre), s0)[0, 0]) / (2 * h)
    a = 0.2
    S_t = (field_at(mag, (0, 0, z_centre), s0, a)[0, 0] - field_at(mag, (0, 0, z_centre), s0, -a)[0, 0]) / (2 * math.radians(a))
    J = np.array([[1.0, L], [S_x, S_t]])
    Ji = np.linalg.inv(J)
    cov_meas = Ji @ np.diag([sig_top_mm ** 2, sig_b_mT ** 2]) @ Ji.T
    # calibration error: for a representative motion (x_mag, theta) a relative error e in S
    # appears as an extra Bx error e*S*q; propagate both axes independently
    out = {"S_x_mT_per_mm": S_x, "S_theta_mT_per_rad": S_t, "S_theta_mT_per_deg": S_t * math.pi / 180,
           "sigma_xmag_um_meas": math.sqrt(cov_meas[0, 0]) * 1e3,
           "sigma_theta_deg_meas": math.degrees(math.sqrt(cov_meas[1, 1]))}
    # naive inversion (rotation term ignored): x_mag_hat = Bx/S_x, theta_hat = (x_top - x_mag_hat)/L
    th = math.radians(1.0)
    bx = S_t * th
    x_hat = bx / S_x
    out["naive_apparent_shift_um_per_deg"] = x_hat * 1e3
    out["naive_theta_error_deg_per_deg"] = math.degrees(-x_hat / L)
    # representative wobble: theta 0.5 deg and x_mag 0.02 mm
    q = np.array([0.02, math.radians(0.5)])
    bx_err = math.hypot(cal_rel * S_x * q[0], cal_rel * S_t * q[1])
    cov_cal = Ji @ np.diag([0.0, bx_err ** 2]) @ Ji.T
    cov = cov_meas + cov_cal
    out["sigma_xmag_um_total"] = math.sqrt(cov[0, 0]) * 1e3
    out["sigma_theta_deg_total"] = math.degrees(math.sqrt(cov[1, 1]))
    # synthetic truth check: magnet translated + rotated about its centre, nonlinear field
    xt, tt = 0.02, 0.5
    m = mag.copy()
    m.position = np.array((xt, 0, z_centre)) * MM
    m.rotate_from_angax(tt, "y", anchor=m.position)
    bx_true = np.atleast_2d(magpy.getB(m, np.array([[0, 0, 0]]) * MM))[0] * 1e3
    x_top = xt + L * math.sin(math.radians(tt))
    sol = Ji @ np.array([x_top, bx_true[0]])
    out["synthetic"] = {"x_mag_true_mm": xt, "theta_true_deg": tt,
                        "x_mag_solved_mm": float(sol[0]), "theta_solved_deg": math.degrees(sol[1])}
    # two-sensor scheme (top die + PCB bottom), same Bx noise per die, covariance in physical units
    s2 = np.array([[0, 0, 0], [0, 0, -pcb]])
    gx = (field_at(mag, (h, 0, z_centre), s2)[:, 0] - field_at(mag, (-h, 0, z_centre), s2)[:, 0]) / (2 * h)
    gr = (field_at(mag, (0, 0, z_centre), s2, a)[:, 0] - field_at(mag, (0, 0, z_centre), s2, -a)[:, 0]) / (2 * math.radians(a))
    J2i = np.linalg.inv(np.array([gx, gr]).T)
    c2 = J2i @ np.diag([sig_b_mT ** 2] * 2) @ J2i.T
    out["two_sensor_sigma_xmag_um"] = math.sqrt(c2[0, 0]) * 1e3
    out["two_sensor_sigma_theta_deg"] = math.degrees(math.sqrt(c2[1, 1]))
    return out


def tmag_budget(dbz_rest, dbz_bottom, speed):
    """Per-configuration noise budget for the 3-axis sensor (placeholders, see TMAG_RANGES)."""
    rows = []
    for label, rng, axes, avg, rate, mode in TMAG_CONFIGS:
        R, s1 = TMAG_RANGES[rng]
        lsb = 2 * R / 4096
        t_axis = TMAG_T_AXIS_1X_MS * avg
        t_set = t_axis * len(axes)
        sig = s1 / math.sqrt(avg)
        sq = lsb / math.sqrt(12)
        dither = sig >= lsb / 2
        if mode == "moving":
            n_win = rate * 0.1 / speed                 # samples per 0.1 mm window
            sig_mean = (math.hypot(sig, sq) / math.sqrt(n_win)) if dither else math.hypot(sig / math.sqrt(n_win), sq)
            sig_diff = math.sqrt(2) * sig_mean
            # axes converted one after another: Z first, X/Y later in the set
            skew_um = t_axis * (len(axes) - 1) * speed     # ms * mm/s = um
            rows.append({"config": label, "range": rng, "axes": axes, "avg": avg, "rate_Hz": rate,
                         "lsb_uT": lsb * 1e3, "t_set_ms": t_set, "fits_rate": t_set <= 1000 / rate,
                         "sigma_sample_uT": sig * 1e3, "samples_per_0p1mm": n_win,
                         "sigma_diff_uT": sig_diff * 1e3, "rel_rest_pct": sig_diff / dbz_rest * 100,
                         "rel_bottom_pct": sig_diff / dbz_bottom * 100, "axis_skew_um": skew_um,
                         "first_step_codes": dbz_rest / lsb})
        else:
            n = rate * ASSUMPTIONS["static_avg_s"]
            sig_mean = (math.hypot(sig, sq) / math.sqrt(n)) if dither else math.hypot(sig / math.sqrt(n), sq)
            rows.append({"config": label, "range": rng, "axes": axes, "avg": avg, "rate_Hz": rate,
                         "lsb_uT": lsb * 1e3, "t_set_ms": t_set, "fits_rate": t_set <= 1000 / rate,
                         "sigma_sample_uT": sig * 1e3, "samples": n, "sigma_static_uT": sig_mean * 1e3})
    return rows


def linear_hall_counts(pos, bz):
    """ADC counts per 0.1 mm for 1D sensors with supply-ratiometric sensitivity, zero-field
    output, polarity and output saturation. Positions where the output is clipped get no count."""
    lsb_V = ASSUMPTIONS["adc_vref_V"] / 2 ** ASSUMPTIONS["adc_bits"]
    rows = []
    for name, s, vspec, ratio, zero, bipolar, margin in LINEAR_HALL:
        s_v = s * (VCC / vspec if ratio else 1.0) / 1000          # V/mT at VCC
        v0 = zero * VCC
        vmax = min(VCC - margin, ASSUMPTIONS["adc_vref_V"])
        b_sat = (vmax - v0) / s_v                                 # field where the output clips
        vout = v0 + s_v * bz
        sat = vout >= vmax
        cnt = np.diff(np.minimum(vout, vmax)) / lsb_V
        valid = ~(sat[:-1] | sat[1:])
        rows.append({"sensor": name, "mV_per_mT_at_3V3": s_v * 1000, "zero_V": v0, "clip_V": vmax,
                     "clip_mT": b_sat, "bipolar": bipolar,
                     "counts_per_0p1mm_rest": float(cnt[0]),
                     "counts_per_0p1mm_bottom": float(cnt[-1]) if valid[-1] else None,
                     "counts_per_0p1mm_last_valid": float(cnt[valid][-1]) if valid.any() else None,
                     "clip_from_travel_mm": float(pos[np.argmax(sat)]) if sat.any() else None,
                     "zero_code": v0 / lsb_V})
    return rows


def fmt(x, n=3):
    return f"{x:.{n}f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    A = ASSUMPTIONS
    fails = []

    # self-check: magpylib on-axis vs analytic
    mag = magnet(A["diameter_mm"], A["height_mm"], A["Br_T"])
    for z in (0.5, 1.0, 2.0, 4.0, 8.0):
        num = field_at(mag, (0, 0, z + A["height_mm"] / 2), [[0, 0, 0]])[0, 2]
        ana = bz_axis_analytic(A["Br_T"], A["diameter_mm"], A["height_mm"], z)
        if abs(num - ana) / ana > 1e-3:
            fails.append(f"axis check z={z}: magpylib {num:.4f} vs analytic {ana:.4f} mT")

    res = {"assumptions": A, "variants": {}}
    curves = {}
    for label, D, H, Br, gap in VARIANTS:
        pos, bz, dbz, lat = analyse(D, H, Br, gap, A["travel_mm"], A["pivot_above_magnet_mm"], A["pcb_mm"])
        curves[label] = (pos, bz, dbz)
        res["variants"][label] = {
            "D_mm": D, "H_mm": H, "Br_T": Br, "gap_bottom_mm": gap,
            "B_rest_mT": bz[0], "B_bottom_mT": bz[-1],
            "dBz_per_0p1mm_first_mT": dbz[0], "dBz_per_0p1mm_last_mT": dbz[-1],
            "dBz_per_0p1mm_min_mT": float(dbz.min()), "dBz_per_0p1mm_max_mT": float(dbz.max()),
            "lateral": lat,
        }

    nom = VARIANTS[0][0]
    pos, bz, dbz = curves[nom]
    v = res["variants"][nom]
    lsb_mV = A["adc_vref_V"] / (2 ** A["adc_bits"]) * 1e3
    counts = linear_hall_counts(pos, bz)
    res["linear_hall_counts_nominal"] = counts
    res["adc_lsb_mV"] = lsb_mV
    D0, H0, Br0, gap0 = VARIANTS[0][1:]
    mag0 = magnet(D0, H0, Br0)
    zc_rest = gap0 + A["travel_mm"] + H0 / 2
    inv = {}
    tm = tmag_budget(dbz[0], dbz[-1], A["press_speed_mm_s"])
    sig_static_mT = [r for r in tm if "sigma_static_uT" in r][0]["sigma_static_uT"] / 1000
    for name, zc in (("rest", zc_rest), ("bottom", gap0 + H0 / 2)):
        inv[name] = tilt_inversion(mag0, zc, A["L_top_above_magnet_centre_mm"], A["camera_sigma_um"] / 1000,
                                   sig_static_mT, A["cal_rel_sigma"], A["pcb_mm"])
    res["tilt_inversion"] = inv
    res["tmag_budget"] = tm
    rel10_bot = v["lateral"]["bottom"]["dBz_rel_per_10um_height_pct"]
    rel10_rest = v["lateral"]["rest"]["dBz_rel_per_10um_height_pct"]
    h_tol_um = 10 * A["target_rel_pct"] / abs(rel10_bot)
    stray_allow_uT = dbz[0] * 1000 * A["target_rel_pct"] / 100
    res["height_tolerance_um_for_target"] = h_tol_um
    res["stray_residual_allowed_uT"] = stray_allow_uT

    # sanity bounds for CI (catch model or unit regressions, not physics truth)
    if not (3 < v["B_rest_mT"] < 20):
        fails.append(f"nominal rest field {v['B_rest_mT']:.2f} mT outside 3-20")
    if not (60 < v["B_bottom_mT"] < 130):
        fails.append(f"nominal bottom field {v['B_bottom_mT']:.2f} mT outside 60-130")
    if not np.all(dbz > 0):
        fails.append("Bz not monotonic with travel")
    noise = A["sensor_noise_mT_rms"]
    lr = v["lateral"]["rest"]
    if lr["Bx_per_mm"] * 0.05 < 3 * noise * 0.1:
        fails.append("rest Bx sensitivity unexpectedly low")
    ir = inv["rest"]
    if not (25 < abs(ir["naive_apparent_shift_um_per_deg"]) < 60):
        fails.append(f"naive rotation bias {ir['naive_apparent_shift_um_per_deg']:.1f} um/deg outside 25-60")
    syn = ir["synthetic"]
    if abs(syn["x_mag_solved_mm"] - syn["x_mag_true_mm"]) > 0.003 or abs(syn["theta_solved_deg"] - syn["theta_true_deg"]) > 0.02:
        fails.append(f"joint inversion does not recover the synthetic motion: {syn}")
    if not all(math.isfinite(ir[k]) and ir[k] > 0 for k in ("sigma_xmag_um_total", "sigma_theta_deg_total")):
        fails.append("inversion covariance not finite")
    if ir["two_sensor_sigma_theta_deg"] < 5 * ir["sigma_theta_deg_meas"]:
        fails.append("two-sensor scheme unexpectedly as good as camera + Bx")
    if not (10 < h_tol_um < 14):
        fails.append(f"height tolerance for {A['target_rel_pct']} % = {h_tol_um:.1f} um outside 10-14")
    for c in counts:
        if c["counts_per_0p1mm_rest"] <= 0:
            fails.append(f"{c['sensor']}: no counts at rest")
    if not any(c["clip_from_travel_mm"] is not None for c in counts):
        fails.append("expected at least one 1D sensor to clip at bottom-out")
    for r in tm:
        if not r["fits_rate"]:
            fails.append(f"TMAG config {r['config']} conversion set {r['t_set_ms']:.2f} ms exceeds the sample period")

    # ------------------------------------------------------------- report
    L = []
    L.append("# 자석축 스위치 자석 시뮬레이션 결과 (magpylib)\n")
    L.append(f"`magnet_sim.py`가 생성. magpylib {magpy.__version__}. 모든 치수는 **가정값**입니다(DESIGN.md 4장).\n")
    L.append("## 가정\n")
    for k, val in A.items():
        L.append(f"- `{k}` = {val}")
    L.append("\n## 변형별 요약 (센서 = 스위치 중심 바로 아래, 위치 0 = 쉼, 4.0 = 바닥)\n")
    L.append("| 변형 | 시작 자성 Bz (mT) | 바닥 자성 Bz (mT) | ΔBz/0.1 mm 처음 | ΔBz/0.1 mm 끝 | 쉼 Bx/0.1 mm 옆밀림 | 바닥 Bx/0.1 mm | 쉼 Bx/1° (중심) | 쉼 높이 10 µm당 Bz |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for label, r in res["variants"].items():
        L.append(f"| {label} | {fmt(r['B_rest_mT'],2)} | {fmt(r['B_bottom_mT'],1)} | {fmt(r['dBz_per_0p1mm_first_mT'])} | "
                 f"{fmt(r['dBz_per_0p1mm_last_mT'],2)} | {fmt(r['lateral']['rest']['dx0.10']['Bx'])} | "
                 f"{fmt(r['lateral']['bottom']['dx0.10']['Bx'],2)} | {fmt(r['lateral']['rest']['Bx_per_deg_centre'])} | "
                 f"{fmt(r['lateral']['rest']['dBz_rel_per_10um_height_pct'],2)} % |")
    L.append("\n## 기본 변형의 ΔBz/0.1 mm (위치별)\n")
    L.append("| 위치 (mm) | Bz (mT) | 다음 0.1 mm의 ΔBz (mT) |")
    L.append("|---|---|---|")
    for i in range(0, len(pos), 5):
        d = fmt(dbz[i]) if i < len(dbz) else "-"
        L.append(f"| {pos[i]:.1f} | {fmt(bz[i],2)} | {d} |")
    L.append(f"\n## 1D 선형 홀 센서의 ADC 카운트 (기본 변형, Vcc {VCC} V, 12비트 3.3 V ADC, 1 LSB = {lsb_mV:.3f} mV)\n")
    L.append("감도는 공급 전압에 비례(비율식)한다고 보고 3.3 V로 환산했습니다. 영점 출력, 출력 상한(레일 − 0.2 V), 극성은 등급 공칭 **가정값**입니다. "
             "출력이 상한에 걸리는 위치부터는 카운트를 내지 않습니다(이론값이 아니라 0). 단극 센서는 한 극에만 반응하므로 자석 극성이 반대면 출력이 영점에 머뭅니다.\n")
    L.append("| 센서 (가정) | 3.3 V 감도 mV/mT | 영점 V (코드) | 클립 mT | 쉼 근처 카운트/0.1 mm | 바닥 근처 카운트/0.1 mm | 클립 시작 이동 |")
    L.append("|---|---|---|---|---|---|---|")
    for c in counts:
        bot = f"{c['counts_per_0p1mm_bottom']:.1f}" if c["counts_per_0p1mm_bottom"] is not None else \
            f"포화 (마지막 유효 {c['counts_per_0p1mm_last_valid']:.1f})"
        clip = f"{c['clip_from_travel_mm']:.1f} mm" if c["clip_from_travel_mm"] is not None else "없음"
        L.append(f"| {c['sensor']} | {c['mV_per_mT_at_3V3']:.1f} | {c['zero_V']:.2f} ({c['zero_code']:.0f}) | {c['clip_mT']:.0f} | "
                 f"{c['counts_per_0p1mm_rest']:.1f} | {bot} | {clip} |")
    L.append("\n## 흔들림 감도 (기본 변형)\n")
    L.append("| 조건 | 쉼 Bx (mT) | 바닥 Bx (mT) |")
    L.append("|---|---|---|")
    lb = v["lateral"]["bottom"]
    for dx in ("0.05", "0.10", "0.20"):
        L.append(f"| 옆밀림 {dx} mm | {fmt(lr['dx'+dx]['Bx'])} | {fmt(lb['dx'+dx]['Bx'])} |")
    for t in ("1", "2", "3"):
        L.append(f"| 기울기 {t}° (자석 중심 기준) | {fmt(lr['tilt'+t]['Bx_about_centre'])} | {fmt(lb['tilt'+t]['Bx_about_centre'])} |")
    for t in ("1", "2", "3"):
        L.append(f"| 기울기 {t}° (자석 위 {A['pivot_above_magnet_mm']} mm 축, 자석 옆밀림 {lr['tilt'+t]['lateral_at_magnet_mm']:.3f} mm) | "
                 f"{fmt(lr['tilt'+t]['Bx_about_pivot'])} | {fmt(lb['tilt'+t]['Bx_about_pivot'])} |")
    L.append(f"\n- 쉼에서 Bx 감도 {lr['Bx_per_mm']:.2f} mT/mm, 센서 잡음 {noise} mT rms(가정)이면 옆밀림 분해능 약 "
             f"{noise / lr['Bx_per_mm'] * 1000:.0f} µm rms(1회), 16회 평균 약 {noise / lr['Bx_per_mm'] * 1000 / 4:.0f} µm "
             "(옛 단일 가정값; 아래 TMAG 예산과 기울기 역산이 우선합니다).")
    L.append(f"- 옆밀림 0.05 mm의 dBz(2차 효과): 쉼 {lr['dx0.05']['dBz']*1000:.2f} µT, 바닥 {lb['dx0.05']['dBz']*1000:.2f} µT. "
             "Bz 곡선은 옆 흔들림에 거의 둔감합니다.")
    L.append(f"- 소켓 높이 10 µm 오차의 Bz 변화: 쉼 {lr['dBz_rel_per_10um_height_pct']:.2f} %, 바닥 {lb['dBz_rel_per_10um_height_pct']:.2f} %.")
    L.append("\n## 기울기 역산 (회전 항 포함, 공분산 전파)\n")
    L.append(f"관측: 윗면 x_top = x_mag + L·θ (카메라, σ {A['camera_sigma_um']} µm 가정), 자석 쪽 Bx = S_x·x_mag + S_θ·θ (정지점 σ는 아래 TMAG 예산). "
             f"L = {A['L_top_above_magnet_centre_mm']} mm(자석 중심 → 스텁 윗면, CAD). 회전은 자석 중심 기준, x_mag는 자석 중심의 옆 위치입니다. "
             f"교정 오차는 S_x, S_θ 각각 {A['cal_rel_sigma']*100:.0f} %(1σ, 독립 교정)이고 대표 흔들림 x_mag 0.02 mm, θ 0.5°에서 더했습니다.\n")
    L.append("| 양 | 쉼 | 바닥 |")
    L.append("|---|---|---|")
    ib = inv["bottom"]
    rows = [("S_x (mT/mm)", "S_x_mT_per_mm", 3), ("S_θ (mT/°)", "S_theta_mT_per_deg", 4),
            ("회전 항을 빼면 1° 회전이 보이는 가짜 이동 (µm)", "naive_apparent_shift_um_per_deg", 1),
            ("그때 θ 오차 (°/1°)", "naive_theta_error_deg_per_deg", 3),
            ("σ x_mag, 측정 잡음만 (µm)", "sigma_xmag_um_meas", 1), ("σ θ, 측정 잡음만 (°)", "sigma_theta_deg_meas", 4),
            ("σ x_mag, 교정 포함 (µm)", "sigma_xmag_um_total", 1), ("σ θ, 교정 포함 (°)", "sigma_theta_deg_total", 4),
            (f"두 센서(PCB 밑면 {A['pcb_mm']} mm) σ x_mag (µm)", "two_sensor_sigma_xmag_um", 1),
            ("두 센서 σ θ (°)", "two_sensor_sigma_theta_deg", 2)]
    for t, k, n in rows:
        L.append(f"| {t} | {ir[k]:.{n}f} | {ib[k]:.{n}f} |")
    sy = ir["synthetic"]
    L.append(f"\n- 합성 검사(쉼, 비선형 장 그대로): 참값 x_mag {sy['x_mag_true_mm']} mm, θ {sy['theta_true_deg']}° → 풀이 "
             f"{sy['x_mag_solved_mm']:.4f} mm, {sy['theta_solved_deg']:.3f}°.")
    L.append("- 두 센서 방식의 σ는 같은 정지점 Bx 잡음으로 계산한 물리 단위 값입니다(조건수는 mm/° 단위 선택에 따라 바뀌므로 쓰지 않음).")
    L.append("\n## TMAG5170급 3축 센서 잡음 예산 (자리 표시 값)\n")
    L.append(f"샘플당 잡음과 축당 변환 시간({TMAG_T_AXIS_1X_MS} ms × 평균 횟수)은 **데이터시트 값이 아닌 보수적 가정**이고, 주문 전 데이터시트와 실측으로 바꿉니다. "
             "LSB는 유효 12비트(2·범위/4096). XYZ는 **한 축씩 차례로** 변환하므로 축 사이 시각 차를 위치로 보간합니다. "
             "잡음이 LSB/2보다 작으면 양자화가 평균으로 줄지 않는다고 보고 그대로 더했습니다.\n")
    L.append(f"| 설정 | 범위 | 순서 | 평균 | 샘플 Hz | LSB µT | 한 세트 ms | 샘플 잡음 µT | 0.1 mm 창 샘플 | ΔBz/0.1 mm σ µT | 쉼 대비 | 바닥 대비 | 첫 0.1 mm 코드 | 축 시각차 위치 µm |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in tm:
        if "sigma_diff_uT" in r:
            L.append(f"| {r['config']} | {r['range']} | {r['axes']} | {r['avg']} | {r['rate_Hz']} | {r['lsb_uT']:.1f} | {r['t_set_ms']:.2f} | "
                     f"{r['sigma_sample_uT']:.0f} | {r['samples_per_0p1mm']:.0f} | {r['sigma_diff_uT']:.1f} | {r['rel_rest_pct']:.1f} % | "
                     f"{r['rel_bottom_pct']:.2f} % | {r['first_step_codes']:.1f} | {r['axis_skew_um']:.2f} |")
    for r in tm:
        if "sigma_static_uT" in r:
            L.append(f"\n- 정지점({r['config']}, {r['range']}, 평균 {r['avg']}, {r['rate_Hz']} Hz × {ASSUMPTIONS['static_avg_s']} s = {r['samples']:.0f} 샘플): "
                     f"Bx/By σ ≈ {r['sigma_static_uT']:.1f} µT. 위 기울기 역산의 Bx 잡음으로 씁니다.")
    L.append("\n## 비교 오차 목표에서 나온 허용값\n")
    L.append(f"- 높이: 10 µm당 쉼 {rel10_rest:.2f} %, 바닥 {rel10_bot:.2f} %. 바닥 자성 {A['target_rel_pct']:.0f} % 비교에는 높이만으로 **{h_tol_um:.1f} µm** 이내가 필요합니다.")
    L.append(f"- 주변 자성: 첫 0.1 mm 구간 ΔBz {dbz[0]*1000:.0f} µT의 {A['target_rel_pct']:.0f} % → 모터/띠 유무, 위상별 **차동 잔차 {stray_allow_uT:.1f} µT** 이내.")
    L.append("\n## 주변 자성 부품의 영향 (점 쌍극자, 가정 모멘트)\n")
    L.append(f"작은 스테퍼/DC 모터의 누설을 쌍극자 m = {STRAY_M} A·m²로 가정(실측으로 바꿀 값). 축 위 최악 2m 기준.\n")
    L.append("| 거리 (mm) | 센서에서 B (µT) | 쉼 근처 0.1 mm의 ΔBz 대비 |")
    L.append("|---|---|---|")
    for r_mm in (50, 80, 100, 150):
        b_uT = 1e-7 * 2 * STRAY_M / (r_mm * 1e-3) ** 3 * 1e6
        L.append(f"| {r_mm} | {b_uT:.1f} | {b_uT / (dbz[0] * 1000) * 100:.1f} % |")
    res["stray_dipole_uT"] = {r: 1e-7 * 2 * STRAY_M / (r * 1e-3) ** 3 * 1e6 for r in (50, 80, 100, 150)}
    L.append("\n## 그림\n\n- `b_vs_travel.png`: Bz-이동 곡선(변형별)\n- `dbz_per_0p1mm.png`: 0.1 mm당 ΔBz\n- `wobble_bx.png`: 옆밀림/기울기에 대한 Bx\n")
    md = "\n".join(L) + "\n"

    if fails:
        print("FAIL:\n  " + "\n  ".join(fails))
        sys.exit(1)
    if args.check:
        print(md)
        print("OK")
        return
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "summary.md"), "w") as f:
        f.write(md)
    def conv(o):
        if isinstance(o, (np.floating,)):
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
    for label, (p, b, _) in curves.items():
        ax.plot(p, b, label=label, lw=2 if label == nom else 1.2)
    ax.set_xlabel("travel (mm, 0 = rest)"); ax.set_ylabel("Bz at sensor (mT)")
    ax.set_title("Bz vs travel (assumed magnets)"); ax.grid(alpha=.3); ax.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "b_vs_travel.png"), dpi=130)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    for label, (p, _, d) in curves.items():
        ax.plot(p[:-1] + 0.05, d, label=label, lw=2 if label == nom else 1.2)
    ax.set_yscale("log"); ax.set_xlabel("travel (mm)"); ax.set_ylabel("dBz per 0.1 mm (mT)")
    ax.set_title("magnetic resolution per 0.1 mm"); ax.grid(alpha=.3, which="both"); ax.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "dbz_per_0p1mm.png"), dpi=130)
    # wobble: Bx vs offset and tilt across travel (nominal)
    D, H, Br, gap = VARIANTS[0][1:]
    m = magnet(D, H, Br)
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.8))
    for dx in (0.05, 0.1, 0.2):
        bx = [field_at(m, (dx, 0, gap + (A["travel_mm"] - p) + H / 2), [[0, 0, 0]])[0, 0] for p in pos]
        axs[0].plot(pos, bx, label=f"offset {dx} mm")
    for t in (1, 2, 3):
        bx = [field_at(m, (0, 0, gap + (A["travel_mm"] - p) + H / 2), [[0, 0, 0]], t)[0, 0] for p in pos]
        axs[1].plot(pos, bx, label=f"tilt {t} deg (about magnet centre)")
    for a, tt in zip(axs, ("lateral offset", "tilt")):
        a.set_xlabel("travel (mm)"); a.set_ylabel("Bx (mT)"); a.set_title(tt); a.grid(alpha=.3); a.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "wobble_bx.png"), dpi=130)
    print(md)


if __name__ == "__main__":
    main()
