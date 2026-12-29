#include <string.h>
#include "cbus.h"

static bool gated_xfer(void *ctx, uint8_t addr, const uint8_t *w, size_t nw, uint8_t *r, size_t nr)
{
    cbus_t *c = ctx;
    if (!i2c_health_allow(&c->health, c->now_ms)) return false;
    i2c_result_t res = c->raw.xfer(c->raw.ctx, addr, w, nw, r, nr);
    i2c_health_report(&c->health, c->now_ms, res);
    return res == I2C_OK;
}

void cbus_init(cbus_t *c, i2c_raw_t raw, uint8_t u2_addr, uint8_t card_addr)
{
    memset(c, 0, sizeof *c);
    c->raw = raw;
    c->bus = (i2c_bus_t){gated_xfer, c};
    c->u2_addr = u2_addr;
    c->card_addr = card_addr;
    c->tmag.bus = c->bus;
    c->tmag.addr = u2_addr;
}

void cbus_start_job(cbus_t *c, cbus_job_kind_t kind, const card_info_t *w)
{
    c->job_kind = kind;
    c->job_u2_probe = kind == CBUS_JOB_READ;
    card_job_start(&c->job, kind == CBUS_JOB_WRITE ? w : NULL, CBUS_POLLS);
}

static void u2_result(cbus_t *c, bool ok)
{
    c->u2_failed = !ok;
    if (!ok) c->u2_fail_ms = c->now_ms;
}

void cbus_tick(cbus_t *c, uint32_t now_ms, bool armed, tmag_mode_t want, bool int_pending, cbus_out_t *o)
{
    memset(o, 0, sizeof *o);
    c->now_ms = now_ms;
    tmag_t *t = &c->tmag;
    /* 1. U2 configuration (found, but not in the wanted mode), rate-limited after a failure.  Before the
     *    result read: an INT stream (8 kSPS in press mode) must not starve a mode change, and a result
     *    in the wrong mode is of no use */
    if (t->present && (!t->configured || t->mode != want) &&
        (!c->u2_failed || now_ms - c->u2_fail_ms >= CBUS_U2_RETRY_MS)) {
        u2_result(c, tmag_set_mode(t, want));
        return;
    }
    /* 2. U2 result */
    if (int_pending && tmag_ok(t)) {
        o->u2_new = tmag_read(t, &o->u2);
        return;
    }
    /* 3. card job, only while nothing is armed (app.c also refuses motion while a job runs) */
    if (c->job_kind == CBUS_JOB_NONE || armed) return;
    if (c->job_u2_probe) {
        c->job_u2_probe = false;
        u2_result(c, tmag_init(t, &c->bus, c->u2_addr, want));
        return;
    }
    if (card_job_step(&c->job, &c->bus, c->card_addr)) {
        o->job_done = true;
        o->job_kind = c->job_kind;
        o->job_st = c->job.st == CARD_ABSENT && c->health.down ? CARD_BUS : c->job.st;   /* stuck, not absent */
        o->job_info = c->job.out;
        c->job_kind = CBUS_JOB_NONE;
    }
}
