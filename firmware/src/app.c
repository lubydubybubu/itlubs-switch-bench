#include "app.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>

#define ACC_NMPS2        20000000   /* 20 mm/s^2 */
#define HOME_FAST_NMPS   2000000
#define HOME_SLOW_NMPS   100000
#define HOME_BACKOFF_NM  500000
#define HOME_CLEAR_NM    300000
#define ZERO_LIFT_UP_NM  5000000    /* lift before taring: clears any switch (travel 3.5 mm + bottom) */
#define ZERO_SETTLE_MS   100
#define ZERO_TARE_WIN_MGF 20000     /* a re-tare may move the zero by this much at most */
#define ZERO_NMPS        200000
#define ZERO_CONTACT_MGF 3000
#define ZERO_LIFT_NM     500000
#define PRESS_DEPTH_NM   5000000    /* below the stub: KS-20 travel is 3.5 mm */
#define PRESS_VMAX_UMS   1000
#define PRESS_FSTOP_GF   150
#define PRESS_FSTOP_MAX_GF 240
#define RAISE_NMPS       2000000
#define RETREAT_NM       1000000
/* force curve (FORCE, DESIGN 3.6.1): slow enough that the ADS1220 (1000 SPS, ~3 conversions of
 * filter delay) lags the travel by < 1 um, and that the stop at F_limit overshoots < 1 um (~4 gf on
 * a hard bottom at 0.1 mm/s, well inside FORCE_CAP_MARGIN) */
#define FORCE_V_UMS      100        /* default 0.1 mm/s */
#define FORCE_VMIN_UMS   10
#define FORCE_VMAX_UMS   200
#define FORCE_LIMIT_GF   100
#define FORCE_LIMIT_MIN_GF 20
#define FORCE_LIMIT_MAX_GF 200      /* + FORCE_CAP_MARGIN stays below the 250 gf overload */
#define FORCE_STEP_UM    10
#define FORCE_STEP_MIN_UM 2         /* about one A/B count (1.95 um) */
#define FORCE_STEP_MAX_UM 100
#define FORCE_DF_MGF     2000       /* also a sample per 2 gf: the vertical contact and bottom-out parts */
#define FORCE_CAP_MARGIN_MGF 20000  /* above F_limit + 20 gf the run faults OVERLOAD (latched, retreat) */
#define LC_NGF_DEFAULT   466000     /* nominal: 500 g at 1 mV/V, ratiometric (REFP0 = excitation), gain 128 -> 1.07 M codes; LCAL sets the calibrated value */

static void outf(app_t *a, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
static void outf(app_t *a, const char *fmt, ...)
{
    char b[256];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(b, sizeof b, fmt, ap);
    va_end(ap);
    if (a->out(a->out_ctx, b) < 0) a->drops++;
}

const char *state_name(state_t s)
{
    static const char *const n[] = {"IDLE", "HOMING", "ZEROING", "PRESSING", "MOVING", "FORCE", "FAULT"};
    return (unsigned)s <= ST_FAULT ? n[s] : "?";
}

static int32_t z_now(const app_t *a) { return a->homed ? a->last.enc_nm - a->home_enc_nm : a->last.enc_nm; }
static int32_t to_enc(const app_t *a, int32_t z) { return a->homed ? z + a->home_enc_nm : z; }
static bool contact_state(const app_t *a) { return a->st == ST_ZEROING || a->st == ST_PRESSING || a->st == ST_FORCE; }

/* ---------------------------------------------------------------- arming
 * The driver is enabled and steps are emitted only between arm() and disarm(). arm() re-bases the
 * profile, the issued steps and the closed-loop trim on the encoder, so nothing accumulated while
 * disarmed (drift, a hand-moved carriage) turns into correction steps. */
static void arm(app_t *a)
{
    zaxis_sync(&a->z, a->last.enc_nm);
    a->z.enabled = true;
    a->armed = true;
}

static void disarm(app_t *a)
{
    zaxis_halt(&a->z);
    zaxis_sync(&a->z, a->last.enc_nm);
    a->z.enabled = false;
    a->armed = false;
    a->retreat = false;
}

static void finish(app_t *a)
{
    if (!a->latched) a->ovl_cap_mgf = 0;   /* a run's lower overload threshold ends with it, never with a latch */
    disarm(a);
    a->st = ST_IDLE;
    a->phase = 0;
}

/* Move in the bench frame with a time limit of 1.5 x the nominal duration + 2 s. */
static void move_to(app_t *a, int32_t z_target, int32_t v_nmps)
{
    int32_t d = z_target - z_now(a);
    if (d < 0) d = -d;
    a->move_t0_ms = a->now_ms;
    a->move_limit_ms = (uint32_t)((int64_t)d * 1500 / v_nmps) + 2000;
    zaxis_move(&a->z, to_enc(a, z_target), v_nmps);
}

bool app_driver_on(const app_t *a) { return a->armed; }

void app_init(app_t *a, const sensors_t *s, int (*out)(void *, const char *), void *ctx)
{
    memset(a, 0, sizeof *a);
    a->out = out;
    a->out_ctx = ctx;
    a->last = *s;
    safety_defaults(&a->cfg);
    zaxis_init(&a->z, s->enc_nm, ACC_NMPS2);   /* disabled: no steps, driver off */
    a->start_enc_nm = s->enc_nm;
    a->lc_ngf_per_code = LC_NGF_DEFAULT;
    a->st = ST_IDLE;
}

static bool lc_healthy(const app_t *a)
{
    const sensors_t *s = &a->last;
    return s->lc_present && !s->lc_err && s->lc_age_us <= a->cfg.drdy_timeout_us && s->lc_raw < 0x7FFFFF &&
           s->lc_raw > -0x800000;
}

static void press_end(app_t *a, const char *err)
{
    unsigned long lost = (unsigned long)(a->drops - a->press_drops0);
    unsigned long missed = (unsigned long)(a->last.lc_missed - a->press_missed0);
    if (err) outf(a, "ERR PRESS %s n=%ld lost=%lu missed=%lu", err, (long)a->press_done, lost, missed);
    else outf(a, "DONE PRESS n=%ld lost=%lu missed=%lu", (long)a->press_done, lost, missed);
}

static void force_end(app_t *a, const char *err)
{
    unsigned long lost = (unsigned long)(a->drops - a->press_drops0);
    unsigned long missed = (unsigned long)(a->last.lc_missed - a->press_missed0);
    if (err) outf(a, "ERR FORCE %s n=%lu lost=%lu missed=%lu", err, (unsigned long)a->fc_n, lost, missed);
    else outf(a, "DONE FORCE n=%lu lost=%lu missed=%lu", (unsigned long)a->fc_n, lost, missed);
}

/* travel from the ZERO contact (+ down), nm */
static int32_t fc_travel(const app_t *a) { return a->stub_z_nm - z_now(a); }

static int32_t floor_div(int32_t x, int32_t d) { return x >= 0 ? x / d : -((-x + d - 1) / d); }

/* One force-curve sample: C <t_us> <dir> <travel_nm> <mgf>, dir 1 = press, -1 = release.  t is the
 * DRDY capture time of the force; the travel is the encoder at this tick (<= 1 ms apart, < 0.2 um
 * at 0.2 mm/s). */
static void fc_emit(app_t *a, int dir)
{
    int32_t x = fc_travel(a);
    outf(a, "C %lu %d %ld %ld", (unsigned long)a->last.lc_t_us, dir, (long)x, (long)a->force_mgf);
    a->fc_n++;
    a->fc_last_x_nm = x;
    a->fc_last_mgf = a->force_mgf;
    a->fc_any = true;
}

/* Sampling rule: the first fresh force in a direction, then each time the travel enters the next
 * cell of the fixed step grid in the direction of motion, or the force moved FORCE_DF_MGF since the
 * last sample (the steep contact and bottom-out parts, where the travel hardly changes). */
static void fc_sample(app_t *a, int dir)
{
    if (!a->last.lc_new || a->last.lc_err) return;
    if (!a->fc_any) { fc_emit(a, dir); return; }
    int32_t cell = floor_div(fc_travel(a), a->fc_step_nm);
    int32_t last = floor_div(a->fc_last_x_nm, a->fc_step_nm);
    int32_t df = a->force_mgf - a->fc_last_mgf;
    if (df < 0) df = -df;
    if ((dir > 0 ? cell > last : cell < last) || df >= FORCE_DF_MGF) fc_emit(a, dir);
}

/* Every fault goes through here: it is latched (only CLEAR removes it), and it invalidates the
 * touch-off.  An encoder fault also drops the homed frame. */
static void latch(app_t *a, fault_t f)
{
    if (f == FAULT_OVERLOAD && !(a->latched & (1u << FAULT_OVERLOAD))) {
        a->ovl_ref_valid = true;            /* the references the trip was measured against */
        a->ovl_ngf_per_code = a->lc_ngf_per_code;
        a->ovl_tare = a->lc_tare;
        a->ovl_tare0 = a->lc_tare0_set ? a->lc_tare0 : a->lc_tare;
    }
    a->latched |= 1u << f;
    if (a->fault == FAULT_NONE) a->fault = f;
    a->zero_valid = false;
    if (f == FAULT_ENCODER) {
        a->homed = false;
        a->stub_known = false;
    }
}

static safety_in_t safety_input(const app_t *a);
static bool card_cancel(app_t *a, const char *why);
static fault_t retreat_blocked(const app_t *a)
{
    safety_in_t in = safety_input(a);
    in.lc_present = false;
    in.following_ok = true;
    in.homing = false;
    in.moving = true;
    in.move_age_ms = 0;
    return safety_check(&a->cfg, &in);
}

static void enter_fault(app_t *a, fault_t f)
{
    bool contact = contact_state(a);
    latch(a, f);
    a->st = ST_FAULT;
    a->press_left = 0;
    a->hold_left_ms = 0;
    disarm(a);
    outf(a, "FAULT %s z=%ld f=%ld", fault_name(f), (long)z_now(a), (long)a->force_mgf);
    if ((f == FAULT_LOADCELL || f == FAULT_OVERLOAD) && contact) {
        /* the tip may be on the switch with the force unknown or too high: back off 1 mm
         * (DESIGN 3.6), with every other interlock still active (fault_tick) */
        arm(a);
        a->retreat = true;
        a->move_t0_ms = a->now_ms;
        a->move_limit_ms = 3000;
        /* the retreat's own interlocks (fault_tick) are checked before the first step: an overload with
         * the host gone (detach), late supervision or an open e-stop must not move even one tick */
        fault_t g = retreat_blocked(a);
        if (g != FAULT_NONE) {
            disarm(a);
            latch(a, g);
            outf(a, "RETREAT_ABORT %s z=%ld", fault_name(g), (long)z_now(a));
            return;
        }
        zaxis_move(&a->z, a->last.enc_nm + RETREAT_NM, 1000000);
    }
}

static safety_in_t safety_input(const app_t *a)
{
    const sensors_t *s = &a->last;
    safety_in_t in = {0};
    in.estop_open = s->estop_open;
    in.lim_up = s->lim_up;
    in.lim_dn = s->lim_dn;
    in.homing = a->st == ST_HOMING;
    in.moving = a->armed;
    in.homed = a->homed;
    in.z_nm = z_now(a);
    in.z_start_nm = a->start_enc_nm;
    in.v_nmps = zaxis_v_nmps(&a->z);
    in.stub_known = a->stub_known && a->homed;
    in.stub_z_nm = a->stub_z_nm;
    /* staleness / rail rules apply while the tip may touch the switch; the overload limit applies
     * at all times (armed or not) once an unloaded reference exists and the data are fresh */
    in.lc_present = s->lc_present && ((a->armed && contact_state(a)) || (lc_healthy(a) && a->lc_tare0_set));
    in.force_mgf = a->lc_tare0_set && a->force0_mgf > a->force_mgf ? a->force0_mgf : a->force_mgf;
    in.force_cap_mgf = a->ovl_cap_mgf;
    in.lc_age_us = s->lc_age_us;
    in.lc_rail = s->lc_err || s->lc_raw >= 0x7FFFFF || s->lc_raw <= -0x800000;
    in.enc_warn = s->enc_warn;
    if (s->ssi_valid && a->ssi_ref_valid)
        in.enc_mismatch_nm = enc_mismatch(s->enc_nm - a->ssi_ref_ab + a->ssi_ref_ssi, s->ssi_nm);
    in.following_ok = !a->armed || (a->z.follow_nm <= ZAXIS_FOLLOW_MAX_NM && a->z.follow_nm >= -ZAXIS_FOLLOW_MAX_NM);
    in.move_age_ms = a->now_ms - a->move_t0_ms;
    in.move_limit_ms = a->move_limit_ms;
    in.hb_age_ms = a->now_ms - a->hb_ms;
    in.usb_detached = s->usb_detached;
    in.overdue = s->overdue;
    return in;
}

/* The condition behind a latched fault, evaluated now and independent of arming. Faults that
 * only exist during motion (following, timeout, heartbeat, speed) have none. */
static bool still_present(const app_t *a, fault_t f)
{
    const sensors_t *s = &a->last;
    switch (f) {
    case FAULT_ESTOP: return s->estop_open;
    case FAULT_LIMIT_UP: return s->lim_up;
    case FAULT_LIMIT_DN: return s->lim_dn;
    case FAULT_LOADCELL: return !lc_healthy(a);
    case FAULT_OVERLOAD: {
        if (!lc_healthy(a)) return true;            /* cannot show it is unloaded */
        int32_t fm = a->force_mgf;
        if (a->lc_tare0_set && a->force0_mgf > fm) fm = a->force0_mgf;
        if (a->ovl_ref_valid) {
            /* latched: the raw code against the gain and tares of the trip, whatever was set since */
            int64_t r = a->last.lc_raw;
            int64_t f1 = (r - a->ovl_tare) * a->ovl_ngf_per_code / 1000000;
            int64_t f2 = (r - a->ovl_tare0) * a->ovl_ngf_per_code / 1000000;
            int64_t m = f1 > f2 ? f1 : f2;
            if (m > fm) fm = m > INT32_MAX ? INT32_MAX : (int32_t)m;
        }
        /* the threshold that tripped (a FORCE cap stays latched with the fault), not just 250 gf */
        int32_t lim = a->cfg.overload_mgf;
        if (a->ovl_cap_mgf > 0 && a->ovl_cap_mgf < lim) lim = a->ovl_cap_mgf;
        return fm > lim;
    }
    case FAULT_ENCODER:
        return s->enc_warn ||
               (s->ssi_valid && a->ssi_ref_valid &&
                enc_mismatch(s->enc_nm - a->ssi_ref_ab + a->ssi_ref_ssi, s->ssi_nm) > a->cfg.enc_mismatch_nm);
    default: return false;
    }
}

/* The one authorization predicate for every command that moves (or needs the bench idle):
 * idle, nothing latched, nothing armed, plus what the command needs. */
enum { NEED_HOMED = 1, NEED_ZERO = 2, NEED_LC = 4 };
static bool authorize(app_t *a, const cmd_t *c, unsigned need)
{
    if (a->latched || a->st == ST_FAULT) { outf(a, "ERR %s fault=%s", c->name, fault_name(a->fault)); return false; }
    if (a->st != ST_IDLE || a->armed) { outf(a, "ERR %s busy st=%s", c->name, state_name(a->st)); return false; }
    if (a->card_req != CARD_REQ_NONE || a->card_busy) { outf(a, "ERR %s busy card", c->name); return false; }
    if ((need & NEED_HOMED) && !a->homed) { outf(a, "ERR %s not_homed", c->name); return false; }
    if ((need & NEED_ZERO) && !(a->zero_valid && a->homed)) { outf(a, "ERR %s not_zeroed", c->name); return false; }
    if ((need & NEED_LC) && !lc_healthy(a)) { outf(a, "ERR %s loadcell", c->name); return false; }
    return true;
}

void app_line(app_t *a, const char *line)
{
    cmd_t c = proto_parse(line);
    a->hb_ms = a->now_ms;               /* any line keeps the host alive */
    switch (c.id) {
    case CMD_NONE:
    case CMD_HB:
        return;
    case CMD_BAD:
        outf(a, "ERR %s bad_args", c.name[0] ? c.name : "?");
        return;
    case CMD_HELLO:
        outf(a, "HELLO switch-bench fw=%s proto=%d", FW_VERSION, PROTO_VERSION);
        return;
    case CMD_STATUS:
        outf(a, "STATUS st=%s z=%ld homed=%d fault=%s f=%ld hall=%u stub=%ld u2=%d lc=%d armed=%d lost=%lu missed=%lu "
                "zero=%d latched=%lx ssi=%d enc_warn=%d card=%s u2_err=%lu",
             state_name(a->st), (long)z_now(a), a->homed, fault_name(a->fault), (long)a->force_mgf, a->last.hall,
             a->zero_valid ? (long)a->stub_z_nm : 0L, a->last.u2_present, a->last.lc_present, a->armed,
             (unsigned long)a->drops, (unsigned long)a->last.lc_missed, a->zero_valid, (unsigned long)a->latched,
             a->last.ssi_valid, a->last.enc_warn, a->card.valid ? a->card.sn : card_status_name(a->card_status),
             (unsigned long)a->last.u2_errors);
        return;
    case CMD_CARD:
        /* re-read (cards are swapped): answered by app_card_result.  Never while anything is armed
         * (a retreat included): the card bus is not touched beyond the U2 sample read during motion */
        if (a->card_req != CARD_REQ_NONE || a->card_busy) { outf(a, "ERR CARD busy card"); return; }
        if (a->armed) { outf(a, "ERR CARD busy st=%s", state_name(a->st)); return; }
        a->card_req = CARD_REQ_READ;
        return;
    case CMD_CARDSET: {
        /* program a card: serial, U1 code (1 MT9102ET, 2 MT9101ET), U2 fitted, U1 uV/mT, U1 zero code,
         * U2 gain ppm, die height um.  authorize(): idle, nothing latched or armed, no card job; the
         * pending write then reserves the bench until it finishes (app_card_take / app_card_result). */
        if (!authorize(a, &c, 0)) return;
        static const char *const u1[] = {"", "MT9102ET", "MT9101ET"};
        if (c.arg[0] < 0 || c.arg[0] > 999999) { outf(a, "ERR CARDSET serial"); return; }
        if (c.arg[1] < 1 || c.arg[1] > 2) { outf(a, "ERR CARDSET u1"); return; }
        if (c.arg[2] < 0 || c.arg[2] > 1) { outf(a, "ERR CARDSET u2"); return; }
        if (c.arg[3] < 1 || c.arg[3] > 65535 || c.arg[4] < 0 || c.arg[4] > 4095) { outf(a, "ERR CARDSET u1_cal"); return; }
        if (c.arg[5] < 500000 || c.arg[5] > 2000000) { outf(a, "ERR CARDSET u2_gain"); return; }
        if (c.arg[6] < 0 || c.arg[6] > 5000) { outf(a, "ERR CARDSET die"); return; }
        card_info_t *n = &a->card_new;
        memset(n, 0, sizeof *n);
        snprintf(n->sn, sizeof n->sn, "SB%06ld", (long)c.arg[0]);
        snprintf(n->u1, sizeof n->u1, "%s", u1[c.arg[1]]);
        n->u2 = c.arg[2];
        n->u1_sens_uv_mt = (uint16_t)c.arg[3];
        n->u1_zero = (uint16_t)c.arg[4];
        n->u2_gain_ppm = c.arg[5];
        n->die_um = (uint16_t)c.arg[6];
        a->card_req = CARD_REQ_WRITE;
        return;
    }
    case CMD_STREAM:
        a->stream = c.arg[0] != 0;
        outf(a, "OK STREAM %d", a->stream);
        return;
    case CMD_LCAL:
        /* changes the force reference: like ZERO, only idle with nothing latched, armed or queued
         * (a recalibration must never hide a latched overload or move a running FORCE's limit) */
        if (!authorize(a, &c, 0)) return;
        if (c.arg[0] < 1 || c.arg[0] > 10000000) { outf(a, "ERR LCAL range"); return; }
        a->lc_ngf_per_code = c.arg[0];
        outf(a, "OK LCAL %ld", (long)c.arg[0]);
        return;
    case CMD_STOP:
        a->hold_left_ms = 0;
        if (a->st == ST_PRESSING) {
            a->press_left = 0;
            press_end(a, "stopped");
        }
        a->press_left = 0;
        if (a->st == ST_FORCE) force_end(a, "stopped");
        if (a->st == ST_FAULT) {
            /* STOP stops motion (a retreat ends here); it never clears a fault: that is CLEAR */
            disarm(a);
            outf(a, "OK STOP fault=%s", fault_name(a->fault));
            return;
        } else if (a->st == ST_ZEROING) {
            finish(a);                  /* zero_valid was cleared when this ZERO started */
        } else if (a->z.moving) {
            zaxis_stop(&a->z);          /* controlled deceleration; disarmed when stopped */
            a->st = ST_MOVING;
        } else {
            finish(a);
        }
        outf(a, "OK STOP");
        return;
    case CMD_CLEAR: {
        if (a->st != ST_FAULT) { outf(a, "OK CLEAR"); return; }
        if (a->armed) { outf(a, "ERR CLEAR retreat"); return; }   /* STOP first, or let it finish */
        /* every latched condition must be gone; so must any standing e-stop, limit, encoder or
         * (with a healthy cell) overload condition that appeared meanwhile */
        for (int f = 1; f < FAULT_COUNT; f++) {
            bool held = (a->latched & (1u << f)) != 0;
            bool check = held || (f != FAULT_LOADCELL && (f != FAULT_OVERLOAD || lc_healthy(a)));
            if (check && still_present(a, (fault_t)f)) {
                outf(a, "ERR CLEAR %s", fault_name((fault_t)f));
                return;
            }
        }
        if (a->latched & ((1u << FAULT_UNHOMED) | (1u << FAULT_SOFTLIMIT))) {
            /* position rules: the operator acknowledged; re-base the unhomed window here and
             * require a new HOME for the homed frame */
            a->homed = false;
            a->stub_known = false;
            a->start_enc_nm = a->last.enc_nm;
        }
        a->latched = 0;
        a->ovl_cap_mgf = 0;
        a->ovl_ref_valid = false;             /* cleared with the fault it belonged to: idle is back to 250 gf */
        a->fault = FAULT_NONE;
        a->st = ST_IDLE;
        outf(a, "OK CLEAR");
        return;
    }
    case CMD_HOME:
        if (!authorize(a, &c, 0)) return;
        a->homed = false;
        a->zero_valid = false;
        a->stub_known = false;
        a->st = ST_HOMING;
        a->phase = 0;
        a->start_enc_nm = a->last.enc_nm;
        arm(a);
        a->move_t0_ms = a->now_ms;
        a->move_limit_ms = 30000;
        zaxis_move(&a->z, a->last.enc_nm + 30000000, HOME_FAST_NMPS);
        outf(a, "OK HOME");
        return;
    case CMD_ZERO: {
        if (!authorize(a, &c, 0)) return;
        a->zero_valid = false;          /* any accepted ZERO attempt invalidates the old touch-off */
        if (!authorize(a, &c, NEED_HOMED | NEED_LC)) return;
        a->st = ST_ZEROING;
        a->phase = 0;
        arm(a);
        /* lift clear of any switch first: the tare must be taken unloaded */
        int32_t up = z_now(a) + ZERO_LIFT_UP_NM;
        if (up > -HOME_CLEAR_NM) up = -HOME_CLEAR_NM;
        if (up < z_now(a)) up = z_now(a);
        move_to(a, up, 1000000);
        outf(a, "OK ZERO");
        return;
    }
    case CMD_PRESS: {
        if (!authorize(a, &c, NEED_HOMED | NEED_ZERO | NEED_LC)) return;
        /* limits in wire units before any scaling (no overflow) */
        int32_t v_um = c.arg[0];
        int32_t fs_gf = c.nargs > 1 ? c.arg[1] : PRESS_FSTOP_GF;
        int32_t n = c.nargs > 2 ? c.arg[2] : 1;
        if (v_um < 1 || v_um > PRESS_VMAX_UMS) { outf(a, "ERR PRESS speed"); return; }
        if (fs_gf < 10 || fs_gf > PRESS_FSTOP_MAX_GF) { outf(a, "ERR PRESS fstop"); return; }
        if (n < 1 || n > 100) { outf(a, "ERR PRESS count"); return; }
        if (z_now(a) < a->stub_z_nm + 300000) { outf(a, "ERR PRESS start_too_low"); return; }
        a->press_v = v_um * 1000;
        a->press_fstop_mgf = fs_gf * 1000;
        a->press_left = a->press_n = n;
        a->press_done = 0;
        a->press_failed = false;
        a->press_top_nm = z_now(a);
        a->st = ST_PRESSING;
        a->phase = 0;
        arm(a);
        outf(a, "OK PRESS v=%ld fstop=%ld n=%ld", (long)a->press_v, (long)a->press_fstop_mgf, (long)n);
        a->press_drops0 = a->drops;
        a->press_missed0 = a->last.lc_missed;
        move_to(a, a->stub_z_nm - PRESS_DEPTH_NM, a->press_v);
        return;
    }
    case CMD_FORCE: {
        /* the same authorization as PRESS: homed, a valid touch-off (the travel origin and the tare),
         * a healthy load cell, idle with nothing latched */
        if (!authorize(a, &c, NEED_HOMED | NEED_ZERO | NEED_LC)) return;
        int32_t v_um = c.nargs > 0 ? c.arg[0] : FORCE_V_UMS;
        int32_t lim_gf = c.nargs > 1 ? c.arg[1] : FORCE_LIMIT_GF;
        int32_t step_um = c.nargs > 2 ? c.arg[2] : FORCE_STEP_UM;
        if (v_um < FORCE_VMIN_UMS || v_um > FORCE_VMAX_UMS) { outf(a, "ERR FORCE speed"); return; }
        if (lim_gf < FORCE_LIMIT_MIN_GF || lim_gf > FORCE_LIMIT_MAX_GF) { outf(a, "ERR FORCE flimit"); return; }
        if (step_um < FORCE_STEP_MIN_UM || step_um > FORCE_STEP_MAX_UM) { outf(a, "ERR FORCE step"); return; }
        if (z_now(a) < a->stub_z_nm + 300000) { outf(a, "ERR FORCE start_too_low"); return; }
        a->fc_v = v_um * 1000;
        a->fc_limit_mgf = lim_gf * 1000;
        a->ovl_cap_mgf = a->fc_limit_mgf + FORCE_CAP_MARGIN_MGF;
        a->fc_step_nm = step_um * 1000;
        a->fc_top_nm = z_now(a);
        a->fc_any = false;
        a->fc_failed = false;
        a->fc_n = 0;
        a->st = ST_FORCE;
        a->phase = 0;
        arm(a);
        outf(a, "OK FORCE v=%ld flimit=%ld step=%ld cap=%ld", (long)a->fc_v, (long)a->fc_limit_mgf, (long)a->fc_step_nm,
             (long)(a->fc_limit_mgf + FORCE_CAP_MARGIN_MGF));
        a->press_drops0 = a->drops;
        a->press_missed0 = a->last.lc_missed;
        move_to(a, a->stub_z_nm - PRESS_DEPTH_NM, a->fc_v);
        return;
    }
    case CMD_RAISE: {
        if (!authorize(a, &c, 0)) return;
        if (c.arg[0] <= 0 || c.arg[0] > 20000) { outf(a, "ERR RAISE range"); return; }
        int32_t t = z_now(a) + c.arg[0] * 1000;
        if (a->homed && t > 0) t = 0;   /* not into the upper limit */
        a->st = ST_MOVING;
        arm(a);
        /* the stub zone allows 1 mm/s; start slow when inside it (or close) */
        move_to(a, t, a->stub_known && z_now(a) < a->stub_z_nm + 600000 ? 900000 : RAISE_NMPS);
        outf(a, "OK RAISE");
        return;
    }
    case CMD_HOLD:
        if (!authorize(a, &c, 0)) return;
        if (!a->last.u2_present) { outf(a, "ERR HOLD no_u2"); return; }
        if (c.arg[0] < 50 || c.arg[0] > 5000) { outf(a, "ERR HOLD range"); return; }
        a->hold_left_ms = (uint32_t)c.arg[0];
        a->hold_sum[0] = a->hold_sum[1] = a->hold_sum[2] = 0;
        a->hold_n = 0;
        outf(a, "OK HOLD");
        return;
    }
}

static void step_states(app_t *a)
{
    const sensors_t *s = &a->last;
    switch (a->st) {
    case ST_HOMING:
        if (a->phase == 0 || a->phase == 2) {
            if (s->lim_up) {
                zaxis_halt(&a->z);
                zaxis_sync(&a->z, s->enc_nm);
                if (a->phase == 0) {
                    a->phase = 1;
                    a->move_t0_ms = a->now_ms;
                    a->move_limit_ms = 3000;
                    zaxis_move(&a->z, s->enc_nm - HOME_BACKOFF_NM, 1000000);
                } else {
                    a->home_enc_nm = s->enc_nm;
                    a->homed = true;
                    a->phase = 3;
                    move_to(a, -HOME_CLEAR_NM, 1000000);
                }
            } else if (!a->z.moving) {
                enter_fault(a, FAULT_TIMEOUT);    /* travelled without reaching the switch */
            }
        } else if (!a->z.moving) {
            if (a->phase == 1) {
                if (s->lim_up) { enter_fault(a, FAULT_LIMIT_UP); return; }   /* switch stuck */
                a->phase = 2;
                a->move_t0_ms = a->now_ms;
                a->move_limit_ms = 15000;
                zaxis_move(&a->z, s->enc_nm + 2 * HOME_BACKOFF_NM, HOME_SLOW_NMPS);
            } else {
                finish(a);
                outf(a, "DONE HOME");
            }
        }
        break;
    case ST_ZEROING:
        if (a->phase == 0) {                       /* lifting clear */
            if (!a->z.moving) {
                a->phase = 1;
                a->settle_ms = 0;
                a->move_t0_ms = a->now_ms;
                a->move_limit_ms = ZERO_SETTLE_MS + 2000;
            }
        } else if (a->phase == 1) {                /* settle, then tare unloaded */
            if (++a->settle_ms < ZERO_SETTLE_MS) break;
            if (a->lc_tare0_set) {
                int64_t shift = ((int64_t)s->lc_raw - a->lc_tare0) * a->lc_ngf_per_code / 1000000;
                if (shift > ZERO_TARE_WIN_MGF || shift < -ZERO_TARE_WIN_MGF) {
                    finish(a);
                    outf(a, "ERR ZERO tare_shift f=%ld", (long)shift);
                    break;
                }
            } else {
                a->lc_tare0 = s->lc_raw;
                a->lc_tare0_set = true;
            }
            a->lc_tare = s->lc_raw;
            a->force_mgf = 0;
            a->phase = 2;
            int32_t lo = z_now(a) - 20000000;
            if (lo < a->cfg.z_min_nm + 100000) lo = a->cfg.z_min_nm + 100000;
            move_to(a, lo, ZERO_NMPS);
        } else if (a->phase == 2) {                /* searching for contact */
            if (a->force_mgf > ZERO_CONTACT_MGF) {
                zaxis_halt(&a->z);
                zaxis_sync(&a->z, s->enc_nm);
                a->stub_z_nm = z_now(a);
                a->phase = 3;
                move_to(a, a->stub_z_nm + ZERO_LIFT_NM, 500000);
            } else if (!a->z.moving) {
                finish(a);
                outf(a, "ERR ZERO no_contact");
            }
        } else if (!a->z.moving) {
            a->stub_known = true;
            a->zero_valid = true;       /* the only place it is set */
            finish(a);
            outf(a, "DONE ZERO stub=%ld", (long)a->stub_z_nm);
        }
        break;
    case ST_PRESSING:
        if (a->phase == 0) {
            if (a->force_mgf >= a->press_fstop_mgf) {
                /* stop now: at <= 1 mm/s that is < 1 um of travel per ms, well inside the
                 * stepper's start/stop speed; decelerating would push on into the bottom */
                zaxis_halt(&a->z);
                zaxis_sync(&a->z, s->enc_nm);
                a->phase = 1;
            } else if (!a->z.moving) {
                a->press_failed = true;            /* reported once, at the end */
                a->press_left = 0;
                a->phase = 2;
                move_to(a, a->press_top_nm, a->press_v);
            }
        } else if (a->phase == 1) {
            if (!a->z.moving) {
                a->phase = 2;
                move_to(a, a->press_top_nm, a->press_v);
            }
        } else if (!a->z.moving) {
            if (!a->press_failed) a->press_done++;
            if (a->press_left > 0 && --a->press_left > 0) {
                a->phase = 0;
                move_to(a, a->stub_z_nm - PRESS_DEPTH_NM, a->press_v);
            } else {
                bool failed = a->press_failed;
                finish(a);
                press_end(a, failed ? "no_fstop" : NULL);
            }
        }
        break;
    case ST_FORCE:
        if (a->phase == 0) {                       /* press */
            fc_sample(a, 1);
            if (a->force_mgf >= a->fc_limit_mgf) {
                /* stop now, as PRESS: at <= 0.2 mm/s that is < 0.2 um per ms */
                zaxis_halt(&a->z);
                zaxis_sync(&a->z, s->enc_nm);
                if (s->lc_new && a->fc_last_mgf != a->force_mgf) fc_emit(a, 1);   /* the turning point */
                a->phase = 1;
            } else if (!a->z.moving) {
                a->fc_failed = true;               /* F_limit not reached 5 mm below the contact */
                a->phase = 1;
            }
        } else if (a->phase == 1) {
            if (!a->z.moving) {
                a->phase = 2;
                a->fc_any = false;                 /* the release starts with a sample at the bottom */
                move_to(a, a->fc_top_nm, a->fc_v);
            }
        } else {                                   /* release to the start height */
            fc_sample(a, -1);
            if (!a->z.moving) {
                bool failed = a->fc_failed;
                finish(a);
                force_end(a, failed ? "no_limit" : NULL);
            }
        }
        break;
    case ST_MOVING:
        if (!a->z.moving) finish(a);
        break;
    default:
        break;
    }
}

/* FAULT: only a load-cell / overload retreat moves, with every interlock but the load cell still enforced */
static void fault_tick(app_t *a)
{
    if (!a->retreat) return;
    bool follow = zaxis_encoder(&a->z, a->last.enc_nm);
    safety_in_t in = safety_input(a);
    in.lc_present = false;
    in.following_ok = follow;
    in.homing = false;
    fault_t f = safety_check(&a->cfg, &in);
    if (f != FAULT_NONE) {
        disarm(a);
        latch(a, f);
        outf(a, "RETREAT_ABORT %s z=%ld", fault_name(f), (long)z_now(a));
    } else if (!a->z.moving) {
        disarm(a);
        outf(a, "RETREAT_DONE z=%ld", (long)z_now(a));
    }
}

void app_tick_1ms(app_t *a, const sensors_t *s)
{
    a->now_ms++;
    a->last = *s;
    if (s->lc_present && !s->lc_err) {
        a->force_mgf = (int32_t)(((int64_t)s->lc_raw - a->lc_tare) * a->lc_ngf_per_code / 1000000);
        a->force0_mgf = (int32_t)(((int64_t)s->lc_raw - a->lc_tare0) * a->lc_ngf_per_code / 1000000);
    }
    if (!lc_healthy(a)) a->zero_valid = false;   /* DRDY silence, SPI error or rail, even idle */
    if (s->ssi_valid && !a->ssi_ref_valid) {
        a->ssi_ref_valid = true;
        a->ssi_ref_ab = s->enc_nm;
        a->ssi_ref_ssi = s->ssi_nm;
    }

    if (a->st == ST_FAULT) {
        fault_tick(a);
    } else {
        if (a->armed) zaxis_encoder(&a->z, s->enc_nm);   /* no trim accumulates while disarmed */
        safety_in_t in = safety_input(a);
        fault_t f = safety_check(&a->cfg, &in);
        if (f != FAULT_NONE) enter_fault(a, f);
        else step_states(a);
    }

    /* a queued card request not yet taken is dropped by a fault or a detach (app_card_take also checks) */
    if (a->card_req != CARD_REQ_NONE && !a->card_busy) {
        if (s->usb_detached) card_cancel(a, "detached");
        else if (a->card_req == CARD_REQ_WRITE && a->latched) card_cancel(a, "fault");
    }

    if (a->hold_left_ms) {
        if (s->u2_new && s->u2_xyz) {
            a->hold_sum[0] += s->bx_nt;
            a->hold_sum[1] += s->by_nt;
            a->hold_sum[2] += s->bz_nt;
            a->hold_n++;
        }
        if (--a->hold_left_ms == 0) {
            int64_t n = a->hold_n ? a->hold_n : 1;
            outf(a, "HOLD n=%lu bx=%ld by=%ld bz=%ld", (unsigned long)a->hold_n, (long)(a->hold_sum[0] / n),
                 (long)(a->hold_sum[1] / n), (long)(a->hold_sum[2] / n));
        }
    }

    if (a->stream || contact_state(a)) {
        outf(a, "S %lu %ld %u", (unsigned long)s->t_us, (long)z_now(a), s->hall);
        if (s->lc_new) outf(a, "F %lu %ld %ld", (unsigned long)s->lc_t_us, (long)s->lc_raw, (long)a->force_mgf);
        if (s->u2_new && s->u2_xyz)
            outf(a, "M %lu %ld %ld %ld", (unsigned long)s->u2_t_us, (long)s->bx_nt, (long)s->by_nt, (long)s->bz_nt);
        else if (s->u2_new)
            outf(a, "B %lu %ld", (unsigned long)s->u2_t_us, (long)s->bz_nt);
    }
}

tmag_mode_t app_u2_mode(const app_t *a)
{
    return contact_state(a) ? TMAG_PRESS : TMAG_REST;
}

static void card_line(app_t *a)
{
    const card_info_t *c = &a->card;
    if (c->valid)
        outf(a, "CARD sn=%s u1=%s u2=%d u2_found=%d sens=%u zero=%u gain=%ld die=%u", c->sn, c->u1, c->u2,
             a->last.u2_found, c->u1_sens_uv_mt, c->u1_zero, (long)c->u2_gain_ppm, c->die_um);
    else
        outf(a, "CARD none status=%s u2_found=%d", card_status_name(a->card_status), a->last.u2_found);
}

static bool card_cancel(app_t *a, const char *why)
{
    card_req_t r = a->card_req;
    if (r == CARD_REQ_NONE) return false;
    a->card_req = CARD_REQ_NONE;
    outf(a, "ERR %s cancelled %s", r == CARD_REQ_WRITE ? "CARDSET" : "CARD", why);
    return true;
}

card_req_t app_card_take(app_t *a)
{
    if (a->card_req == CARD_REQ_NONE || a->card_busy) return CARD_REQ_NONE;
    if (a->armed) { card_cancel(a, "armed"); return CARD_REQ_NONE; }
    if (a->last.usb_detached) { card_cancel(a, "detached"); return CARD_REQ_NONE; }
    if (a->card_req == CARD_REQ_WRITE && a->latched) {
        card_cancel(a, "fault");
        return CARD_REQ_NONE;
    }
    card_req_t r = a->card_req;
    a->card_req = CARD_REQ_NONE;
    a->card_busy = true;
    return r;
}

void app_card_result(app_t *a, card_req_t req, card_status_t st, const card_info_t *info)
{
    a->card_req = CARD_REQ_NONE;
    a->card_busy = false;
    if (req == CARD_REQ_WRITE) {
        if (st != CARD_OK) {
            outf(a, "ERR CARDSET %s", card_status_name(st));
            return;
        }
        outf(a, "OK CARDSET");
    }
    a->card_status = st;
    if (st == CARD_OK && info) {
        a->card = *info;
        a->card.valid = true;
    } else {
        memset(&a->card, 0, sizeof a->card);
    }
    card_line(a);
}
