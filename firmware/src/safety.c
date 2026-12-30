#include "safety.h"
#include "board.h"

void safety_defaults(safety_cfg_t *c)
{
    c->overload_mgf = 250000;
    c->drdy_timeout_us = 5000;
    c->enc_mismatch_nm = 4000;
    c->z_min_nm = -24000000;    /* 25 mm stage, 1 mm margin; homed frame: 0 at the upper limit */
    c->z_max_nm = 500000;
    c->unhomed_down_nm = 2000000;
    c->stub_zone_nm = 500000;
    c->stub_vmax_nmps = 1000000;
    c->heartbeat_ms = 1000;
}

fault_t safety_check(const safety_cfg_t *c, const safety_in_t *in)
{
    if (in->estop_open) return FAULT_ESTOP;
    if (in->lim_dn) return FAULT_LIMIT_DN;
    if (in->lim_up && !in->homing) return FAULT_LIMIT_UP;
    if (in->lc_present) {
        if (in->lc_age_us > c->drdy_timeout_us || in->lc_rail) return FAULT_LOADCELL;
        if (in->force_mgf > c->overload_mgf) return FAULT_OVERLOAD;
        if (in->force_cap_mgf > 0 && in->force_mgf > in->force_cap_mgf) return FAULT_OVERLOAD;
    }
    if (in->enc_warn || in->enc_mismatch_nm > c->enc_mismatch_nm) return FAULT_ENCODER;
    if (in->homed) {
        if (in->z_nm < c->z_min_nm || in->z_nm > c->z_max_nm) return FAULT_SOFTLIMIT;
    } else if (in->z_nm < in->z_start_nm - c->unhomed_down_nm) {
        return FAULT_UNHOMED;
    }
    if (!in->following_ok) return FAULT_FOLLOWING;
    if (in->stub_known && in->z_nm < in->stub_z_nm + c->stub_zone_nm) {
        int32_t v = in->v_nmps < 0 ? -in->v_nmps : in->v_nmps;
        if (v > c->stub_vmax_nmps) return FAULT_SPEED;
    }
    if (in->moving) {
        if (in->move_limit_ms && in->move_age_ms > in->move_limit_ms) return FAULT_TIMEOUT;
        if (in->usb_detached) return FAULT_VBUS;
        if (in->overdue) return FAULT_OVERDUE;
        if (in->hb_age_ms > c->heartbeat_ms) return FAULT_HEARTBEAT;
    }
    return FAULT_NONE;
}

const char *fault_name(fault_t f)
{
    static const char *const n[FAULT_COUNT] = {"NONE", "ESTOP", "LIMIT_UP", "LIMIT_DN", "OVERLOAD", "LOADCELL",
                                                "ENCODER", "SOFTLIMIT", "UNHOMED", "SPEED", "FOLLOWING",
                                                "TIMEOUT", "HEARTBEAT", "VBUS", "OVERDUE"};
    return (unsigned)f < FAULT_COUNT ? n[f] : "?";
}

int32_t enc_mismatch(int32_t ab_nm, int32_t ssi_nm)
{
    int32_t m = ab_nm % ENC_POLE_NM;
    if (m < 0) m += ENC_POLE_NM;
    int32_t d = m - ssi_nm;
    if (d < 0) d = -d;
    if (d > ENC_POLE_NM / 2) d = ENC_POLE_NM - d;
    return d;
}
