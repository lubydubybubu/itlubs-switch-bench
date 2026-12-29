#include "zaxis.h"
#include "board.h"

static int64_t iabs64(int64_t v) { return v < 0 ? -v : v; }

void zaxis_init(zaxis_t *z, int32_t enc_nm, int32_t acc_nmps2)
{
    *z = (zaxis_t){0};
    z->acc_pmps2 = (int64_t)acc_nmps2 * 1000;
    z->vmax_pmps = 1000000000;  /* 1 mm/s until a move sets it */
    zaxis_sync(z, enc_nm);
}

void zaxis_sync(zaxis_t *z, int32_t enc_nm)
{
    z->pos_pm = z->target_pm = z->step_pm = (int64_t)enc_nm * 1000;
    z->v_pmps = 0;
    z->corr_pm = 0;
    z->follow_nm = 0;
    z->moving = false;
}

void zaxis_move(zaxis_t *z, int32_t target_nm, int32_t v_nmps)
{
    if (v_nmps <= 0) return;
    z->target_pm = (int64_t)target_nm * 1000;
    z->vmax_pmps = (int64_t)v_nmps * 1000;
    z->moving = true;
}

void zaxis_stop(zaxis_t *z)
{
    /* new target = where a deceleration at acc ends */
    int64_t vn = z->v_pmps / 1000, an = z->acc_pmps2 / 1000;     /* nm/s, nm/s^2 */
    int64_t d = an > 0 ? vn * vn * 1000 / (2 * an) : 0;          /* pm */
    int64_t v = z->v_pmps;
    z->target_pm = z->pos_pm + (v >= 0 ? d : -d);
}

void zaxis_halt(zaxis_t *z)
{
    z->target_pm = z->pos_pm;
    z->v_pmps = 0;
    z->moving = false;
}

int zaxis_tick(zaxis_t *z)
{
    const int64_t dt_us = ZAXIS_TICK_US;
    if (!z->enabled) return 0;
    if (z->moving) {
        int64_t rem = z->target_pm - z->pos_pm;
        int64_t v = z->v_pmps;
        int64_t dv = z->acc_pmps2 * dt_us / 1000000;   /* pm/s per tick */
        /* stopping distance from the speed this tick would reach if it accelerated (look-ahead,
         * so a tick of acceleration never puts the stop beyond the target), plus one tick of
         * travel; pm, computed in nm units to stay in range */
        int64_t vla = iabs64(v) + dv;
        int64_t vn = vla / 1000, an = z->acc_pmps2 / 1000;
        int64_t d_stop = (an > 0 ? vn * vn * 1000 / (2 * an) : 0) + vla * dt_us / 1000000;
        int dir = rem > 0 ? 1 : rem < 0 ? -1 : 0;
        if (iabs64(v) <= dv && iabs64(rem) <= d_stop) {
            /* within one tick's braking distance at crawl speed: done */
            z->pos_pm = z->target_pm;
            z->v_pmps = 0;
            z->moving = false;
            goto steps;
        }
        int64_t want;
        if (dir == 0 || (v != 0 && ((v > 0) != (dir > 0))) || iabs64(rem) <= d_stop)
            want = 0;                                  /* brake (overshoot or arriving) */
        else
            want = dir * z->vmax_pmps;
        if (v < want) v = v + dv > want ? want : v + dv;
        else if (v > want) v = v - dv < want ? want : v - dv;
        int64_t step = v * dt_us / 1000000;
        /* arrive: a tick that would reach or cross the target lands on it (no overshoot); at
         * braking speed that ends the move, faster it keeps braking from the target */
        if (dir != 0 && (step > 0) == (dir > 0) && iabs64(step) >= iabs64(rem)) {
            z->pos_pm = z->target_pm;
            if (iabs64(v) <= 4 * dv) {
                v = 0;
                z->moving = false;
            }
        } else {
            z->pos_pm += step;
        }
        z->v_pmps = v;
    }
steps:;
    int64_t want_steps = z->pos_pm + z->corr_pm - z->step_pm;
    if (want_steps >= Z_PM_PER_USTEP / 2) {
        z->step_pm += Z_PM_PER_USTEP;
        z->steps++;
        return 1;
    }
    if (want_steps <= -Z_PM_PER_USTEP / 2) {
        z->step_pm -= Z_PM_PER_USTEP;
        z->steps--;
        return -1;
    }
    return 0;
}

bool zaxis_encoder(zaxis_t *z, int32_t enc_nm)
{
    int64_t e_pm = z->pos_pm - (int64_t)enc_nm * 1000;
    z->follow_nm = (int32_t)(e_pm / 1000);
    /* integral trim, time constant 8 ms at 1 kHz; the steps chase profile + trim */
    z->corr_pm += e_pm / 8;
    if (z->corr_pm > (int64_t)ZAXIS_CORR_MAX_NM * 1000) z->corr_pm = (int64_t)ZAXIS_CORR_MAX_NM * 1000;
    if (z->corr_pm < -(int64_t)ZAXIS_CORR_MAX_NM * 1000) z->corr_pm = -(int64_t)ZAXIS_CORR_MAX_NM * 1000;
    return iabs64(e_pm) <= (int64_t)ZAXIS_FOLLOW_MAX_NM * 1000;
}
