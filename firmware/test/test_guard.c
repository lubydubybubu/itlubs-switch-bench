/* guard.c (ISR-side step inhibit) and cbus.c (bounded card-bus work) on a simulated timeline: the TIM7
 * interrupt fires every 1000 us, also in the middle of main-loop I2C transfers, whose duration is
 * simulated (a stuck bus: every transfer runs to its deadline and a recovery). */
#include <string.h>
#include "sim.h"
#include "guard.h"
#include "cbus.h"
#include "i2c_sim.h"

static guard_t g;
static uint64_t now_us, next_isr_us;
static uint64_t pa9_low_at_us;          /* 0 = VBUS present */
static uint64_t detach_stop_us, late_stop_us;
static int stuck;                       /* SDA held low */

static void isr(void)
{
    bool level = !(pa9_low_at_us && now_us >= pa9_low_at_us);
    uint8_t before = g.inhibit;
    guard_isr_tick(&g, level);
    if ((g.inhibit & GUARD_DETACH) && !(before & GUARD_DETACH) && !detach_stop_us) detach_stop_us = now_us;
    if ((g.inhibit & GUARD_LATE) && !(before & GUARD_LATE) && !late_stop_us) late_stop_us = now_us;
}

/* CPU time passes in the main loop; the interrupt preempts it on schedule */
static void advance(uint64_t us)
{
    uint64_t end = now_us + us;
    while (next_isr_us <= end) {
        now_us = next_isr_us;
        isr();
        next_isr_us += 1000;
    }
    now_us = end;
}

static sim_bus_t sb;
static uint64_t bus_us;                 /* bus time spent in the current main-loop tick */
static i2c_result_t raw_xfer(void *ctx, uint8_t addr, const uint8_t *w, size_t nw, uint8_t *r, size_t nr)
{
    (void)ctx;
    uint64_t t;
    i2c_result_t res;
    if (stuck) {
        t = i2c_budget_us(nw, nr) + I2C_RECOVER_US;   /* deadline, abort, 9 clocks + STOP */
        res = I2C_TIMEOUT;
    } else {
        res = sim_xfer(&sb, addr, w, nw, r, nr) ? I2C_OK : I2C_NACK;
        t = 10 + 23 * (1 + nw + (nr ? 1 + nr : 0));
    }
    bus_us += t;
    advance(t);
    return res;
}

static cbus_t cb;
static uint64_t max_tick_bus_us;

static void reset(void)
{
    memset(&g, 0, sizeof g);
    memset(&sb, 0, sizeof sb);
    now_us = 0;
    next_isr_us = 1000;
    pa9_low_at_us = detach_stop_us = late_stop_us = 0;
    stuck = 0;
    max_tick_bus_us = 0;
    sim_add(&sb, U2_I2C_ADDR, 1);
    sim_add(&sb, CARD_EEPROM_ADDR, 2);
    cbus_init(&cb, (i2c_raw_t){raw_xfer, NULL}, U2_I2C_ADDR, CARD_EEPROM_ADDR);
    /* attach: VBUS high long enough, main loop serving */
    for (int i = 0; i < 10; i++) { advance(1000); guard_served(&g); guard_release(&g, false); }
    detach_stop_us = late_stop_us = 0;                  /* boot: detached until VBUS shows */
    g.events = 0;
}

/* one main-loop iteration per tick, like main.c: sample + app (~200 us), then one cbus_tick */
static cbus_out_t main_tick(bool armed, tmag_mode_t want, bool int_pending)
{
    static uint32_t done;
    cbus_out_t o;
    while (done == g.tick) advance(10);                 /* wait for the next tick */
    if (g.tick - done > 1) done = g.tick - 1;           /* behind: newest tick only (main.c) */
    done++;
    advance(200);
    bus_us = 0;
    cbus_tick(&cb, g.tick, armed, want, int_pending, &o);
    if (bus_us > max_tick_bus_us) max_tick_bus_us = bus_us;
    guard_served(&g);
    return o;
}

int main(void)
{
    /* the stated per-tick bound leaves the main loop well inside the guard's lateness limit */
    CHECK(CBUS_TICK_MAX_US + 300 < GUARD_LATE_MS * 1000u);

    /* ---- healthy bus: U2 found by a READ job, configured, results every tick while armed ---- */
    reset();
    cbus_start_job(&cb, CBUS_JOB_READ, NULL);
    cbus_out_t o;
    int ticks = 0;
    do { o = main_tick(false, TMAG_REST, false); ticks++; } while (!o.job_done && ticks < 20);
    CHECK(o.job_done && o.job_st == CARD_BLANK && tmag_ok(&cb.tmag));
    int got = 0;
    for (int i = 0; i < 50; i++) got += main_tick(true, TMAG_PRESS, true).u2_new;
    CHECK(cb.tmag.mode == TMAG_PRESS && got >= 48);
    /* a write job runs one transfer per tick: probe, 5 x (page + ACK polls), read back */
    card_info_t c = {0};
    strcpy(c.sn, "SB000042");
    strcpy(c.u1, "MT9102ET");
    c.u2_gain_ppm = 1000000;
    cbus_start_job(&cb, CBUS_JOB_WRITE, &c);
    ticks = 0;
    do { o = main_tick(false, TMAG_REST, false); ticks++; } while (!o.job_done && ticks < 200);
    CHECK(o.job_done && o.job_st == CARD_OK && !strcmp(o.job_info.sn, "SB000042"));
    CHECK(ticks >= 1 + 5 * 2 + 1);
    /* the job never advances while armed */
    cbus_start_job(&cb, CBUS_JOB_READ, NULL);
    int xf = sb.xfers;
    for (int i = 0; i < 20; i++) main_tick(true, TMAG_REST, false);
    CHECK(sb.xfers == xf && cbus_job_busy(&cb));
    cb.job_kind = CBUS_JOB_NONE;
    CHECK(late_stop_us == 0 && detach_stop_us == 0);
    CHECK(max_tick_bus_us <= CBUS_TICK_MAX_US);

    /* ---- stuck bus (SDA held low) while pressing, then the cable is pulled ---- */
    reset();
    cbus_start_job(&cb, CBUS_JOB_READ, NULL);
    do { o = main_tick(false, TMAG_PRESS, false); } while (!o.job_done);
    CHECK(tmag_ok(&cb.tmag));
    stuck = 1;
    pa9_low_at_us = now_us + 30300;                     /* unplug 30.3 ms later, mid-transfer most likely */
    max_tick_bus_us = 0;
    for (int i = 0; i < 300; i++) main_tick(true, TMAG_PRESS, true);
    CHECK(detach_stop_us != 0);
    CHECK(detach_stop_us - pa9_low_at_us <= GUARD_DETACH_BOUND_US);
    CHECK(late_stop_us == 0);                           /* supervision kept its rate */
    CHECK(max_tick_bus_us <= CBUS_TICK_MAX_US);
    CHECK(cb.health.down && cb.health.quarantines >= 1);
    CHECK(!tmag_ok(&cb.tmag));                          /* results not trusted any more */
    CHECK(g.events & GUARD_EV_DISCONNECT);
    /* once quarantined, a tick costs no bus time */
    max_tick_bus_us = 0;
    for (int i = 0; i < 50; i++) main_tick(true, TMAG_PRESS, true);
    CHECK(max_tick_bus_us == 0);
    /* the inhibit stays until the app is disarmed and VBUS is back */
    guard_release(&g, true);
    CHECK(g.inhibit & GUARD_DETACH);
    guard_release(&g, false);
    CHECK(g.inhibit & GUARD_DETACH);
    pa9_low_at_us = 0;
    for (int i = 0; i < 10; i++) main_tick(false, TMAG_PRESS, false);
    guard_release(&g, false);
    CHECK(g.inhibit == 0 && (g.events & GUARD_EV_CONNECT));

    /* ---- stuck bus during a card write while idle: bounded, ends as "bus" ---- */
    reset();
    cbus_start_job(&cb, CBUS_JOB_WRITE, &c);
    main_tick(false, TMAG_REST, false);                 /* probe ok */
    stuck = 1;
    max_tick_bus_us = 0;
    ticks = 0;
    do { o = main_tick(false, TMAG_REST, false); ticks++; } while (!o.job_done && ticks < 100);
    CHECK(o.job_done && o.job_st == CARD_BUS);
    CHECK(max_tick_bus_us <= CBUS_TICK_MAX_US && late_stop_us == 0);

    /* ---- a main loop that hangs outright (not a bounded transfer): the ISR still stops the steps ---- */
    reset();
    pa9_low_at_us = now_us + 1500;
    uint64_t hang = now_us;
    advance(20000);                                     /* no guard_served for 20 ms */
    CHECK(late_stop_us && late_stop_us - hang <= (GUARD_LATE_MS + 1) * 1000u);
    CHECK(detach_stop_us && detach_stop_us - pa9_low_at_us <= GUARD_DETACH_BOUND_US);
    CHECK(!guard_steps_ok(&g));

    /* ---- lateness alone (VBUS present), and its release ---- */
    reset();
    advance((GUARD_LATE_MS) * 1000);
    CHECK(guard_steps_ok(&g));                          /* GUARD_LATE_MS behind is still on time */
    advance(1000);
    CHECK(g.inhibit == GUARD_LATE);
    guard_served(&g);
    guard_release(&g, true);                            /* armed: the app must fault first */
    CHECK(g.inhibit == GUARD_LATE);
    guard_release(&g, false);
    CHECK(guard_steps_ok(&g));

    /* ---- i2c_health: NACKs are not bus faults; quarantine ends with one trial ---- */
    i2c_health_t h = {0};
    for (int i = 0; i < 10; i++) i2c_health_report(&h, 0, I2C_NACK);
    CHECK(i2c_health_allow(&h, 0));
    for (int i = 0; i < I2C_QUARANTINE_FAILS; i++) i2c_health_report(&h, 5, I2C_TIMEOUT);
    CHECK(!i2c_health_allow(&h, 5 + I2C_QUARANTINE_MS - 1));
    CHECK(i2c_health_allow(&h, 5 + I2C_QUARANTINE_MS));
    i2c_health_report(&h, 600, I2C_TIMEOUT);           /* trial failed: straight back */
    CHECK(!i2c_health_allow(&h, 601));
    DONE();
}
