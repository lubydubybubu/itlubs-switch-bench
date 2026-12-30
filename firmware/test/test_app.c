#include <string.h>
#include "sim.h"
#include "app.h"

/* ---------------------------------------------------------------- simulated bench */
#define LIM_UP_NM   15000000.0   /* upper limit switch, encoder frame */
#define STUB_NM     -2500000.0   /* stub top = first contact */
#define LC_OFFSET   12345        /* load cell zero code */

/* replies and events are kept; stream lines (S, F, M) are only counted */
static char lines[4096][256];
static int nlines;
static long nstream[3];
static int drop_every;     /* refuse every n-th stream line (a full transport) */
static long ndropped;
/* force-curve samples (C lines) are parsed and kept apart */
#define NC_MAX 8192
static long nc, c_dir[NC_MAX], c_x[NC_MAX], c_f[NC_MAX];
static int out(void *ctx, const char *l)
{
    (void)ctx;
    if (l[0] == 'C' && l[1] == ' ') {
        unsigned long t;
        if (nc < NC_MAX && sscanf(l, "C %lu %ld %ld %ld", &t, &c_dir[nc], &c_x[nc], &c_f[nc]) == 4) nc++;
        else nc = NC_MAX + 1;   /* malformed or too many: fails the checks */
        if (drop_every && nc % drop_every == 0) { ndropped++; return -1; }
        return 0;
    }
    if ((l[0] == 'S' || l[0] == 'F' || l[0] == 'M') && l[1] == ' ') {
        long k = ++nstream[l[0] == 'S' ? 0 : l[0] == 'F' ? 1 : 2];
        if (drop_every && k % drop_every == 0) { ndropped++; return -1; }
        return 0;
    }
    if (getenv("DBG")) fprintf(stderr, "< %s\n", l);
    if (nlines < 4096) snprintf(lines[nlines++], 256, "%s", l);
    return 0;
}
static const char *find(const char *prefix)
{
    for (int i = nlines - 1; i >= 0; i--) if (!strncmp(lines[i], prefix, strlen(prefix))) return lines[i];
    return NULL;
}
static long count(const char *prefix)
{
    if (!strcmp(prefix, "S ")) return nstream[0];
    if (!strcmp(prefix, "F ")) return nstream[1];
    long n = 0;
    for (int i = 0; i < nlines; i++) n += !strncmp(lines[i], prefix, strlen(prefix));
    return n;
}

typedef struct {
    stage_t st;
    sensors_t s;
    uint32_t t_us, ms;
    int hb;            /* send HB every 200 ms */
    int drdy_dead;
    int32_t peak_mgf;
    int estop;
    int u2_period;
    int no_switch;     /* nothing under the tip */
    double extra_mgf;  /* an external load on the cell (a hand, a jammed part) */
    int lc_err;        /* SPI transfer failing */
    int unplugged;     /* USB cable pulled (VBUS_SENSE low) */
    int u2_zonly;      /* U2 results are Z only (press mode) */
    int overdue;       /* guard.c reports late supervision */
    int32_t lc_off;    /* load cell zero code (drifts in the tare-shift case) */
    long steps_off;    /* steps the profile emitted while the driver was off (must stay 0) */
} bench_t;

/* KS-20-like: 30 gf preload at contact, +15 gf/mm over 3.5 mm, then hard bottom (100 gf / 10 um) */
static double force_mgf(double pos)
{
    if (pos >= STUB_NM) return 0;
    double x = STUB_NM - pos;
    if (x <= 3500000) return 30000 + 15 * x / 1000;
    return 30000 + 15 * 3500 + (x - 3500000) * 10;
}

static void sense(bench_t *b)
{
    sensors_t *s = &b->s;
    s->t_us = b->t_us;
    s->enc_nm = stage_enc(&b->st);
    s->ssi_valid = true;
    {
        long m = (long)b->st.pos_nm % ENC_POLE_NM;
        if (m < 0) m += ENC_POLE_NM;
        s->ssi_nm = (int32_t)((m / 488) * 488);
    }
    s->lim_up = b->st.pos_nm >= LIM_UP_NM;
    s->lim_dn = false;
    s->estop_open = b->estop;
    double f = (b->no_switch ? 0 : force_mgf(b->st.pos_nm)) + b->extra_mgf;
    if ((int32_t)f > b->peak_mgf) b->peak_mgf = (int32_t)f;
    s->lc_present = true;
    s->lc_err = b->lc_err;
    if (b->drdy_dead) { s->lc_new = false; s->lc_age_us += 1000; }
    else { s->lc_new = true; s->lc_age_us = 300; s->lc_raw = b->lc_off + (int32_t)(f * 1000000.0 / 466000); s->lc_t_us = b->t_us - 300; }
    s->hall = (uint16_t)(1810 - (b->st.pos_nm < STUB_NM ? (STUB_NM - b->st.pos_nm) / 3040 : 0));
    s->u2_new = b->u2_period && (b->ms % b->u2_period) == 0;
    s->u2_xyz = !b->u2_zonly;
    s->usb_detached = b->unplugged;
    s->u2_present = b->u2_period != 0;
    s->u2_found = s->u2_present;
    s->overdue = b->overdue;
    s->bx_nt = 41000; s->by_nt = -2000; s->bz_nt = 5400000; s->u2_t_us = b->t_us - 100;
}

static void run(app_t *a, bench_t *b, int ms)
{
    for (int i = 0; i < ms; i++) {
        for (int t = 0; t < 1000 / ZAXIS_TICK_US; t++) {
            int st = zaxis_tick(&a->z);
            if (app_driver_on(a)) stage_step(&b->st, st);
            else b->steps_off += st < 0 ? -st : st;
        }
        b->t_us += 1000;
        b->ms++;
        if (b->hb && b->ms % 200 == 0) app_line(a, "HB");
        sense(b);
        app_tick_1ms(a, &b->s);
    }
}
static int run_until(app_t *a, bench_t *b, const char *prefix, int max_ms)
{
    long n0 = count(prefix);
    for (int i = 0; i < max_ms; i++) {
        run(a, b, 1);
        if (count(prefix) > n0) return 1;
    }
    return 0;
}

static void setup(app_t *a, bench_t *b)
{
    memset(b, 0, sizeof *b);
    b->st.gain = 1.0;
    b->hb = 1;
    b->t_us = 1000000;
    b->lc_off = LC_OFFSET;
    sense(b);
    nlines = 0;
    nc = 0;
    nstream[0] = nstream[1] = nstream[2] = 0;
    drop_every = 0;
    ndropped = 0;
    app_init(a, &b->s, out, NULL);
}
static void home_and_zero(app_t *a, bench_t *b)
{
    app_line(a, "HOME");
    CHECK(run_until(a, b, "DONE HOME", 20000));
    app_line(a, "ZERO");
    CHECK(run_until(a, b, "DONE ZERO", 120000));
}

int main(void)
{
    static app_t a;
    static bench_t b;

    /* HELLO, STATUS, bad command */
    setup(&a, &b);
    app_line(&a, "HELLO");
    CHECK(find("HELLO switch-bench fw=" FW_VERSION " proto=1"));
    app_line(&a, "STATUS");
    CHECK(find("STATUS st=IDLE z=0 homed=0 fault=NONE"));
    app_line(&a, "FLY 3");
    CHECK(find("ERR ? bad_args"));
    app_line(&a, "PRESS 500");
    CHECK(find("ERR PRESS not_homed"));
    app_line(&a, "ZERO");
    CHECK(find("ERR ZERO not_homed"));

    /* HOME: fast up to the switch, back off, slow approach, clear by 0.3 mm */
    app_line(&a, "HOME");
    CHECK(find("OK HOME"));
    app_line(&a, "PRESS 500");
    CHECK(find("ERR PRESS busy st=HOMING"));
    CHECK(run_until(&a, &b, "DONE HOME", 20000));
    CHECK(a.homed);
    CHECK_NEAR(a.home_enc_nm, (int32_t)LIM_UP_NM, 2000);
    CHECK_NEAR(b.st.pos_nm - a.home_enc_nm, -300000, 2000);
    CHECK(!b.s.lim_up);
    CHECK(a.st == ST_IDLE);

    /* ZERO: touch-off on the stub at <= 0.2 mm/s, then 0.5 mm above it */
    app_line(&a, "ZERO");
    CHECK(run_until(&a, &b, "DONE ZERO", 120000));
    CHECK_NEAR(a.stub_z_nm, (int32_t)(STUB_NM - LIM_UP_NM), 3000);
    CHECK_NEAR(b.st.pos_nm, STUB_NM + 500000, 3000);
    CHECK(count("S ") > 1000);         /* streamed while zeroing */

    /* PRESS 2 cycles at 0.5 mm/s to 150 gf and back to the top */
    nlines = 0;
    nstream[0] = nstream[1] = nstream[2] = 0;
    b.peak_mgf = 0;
    app_line(&a, "PRESS 500 150 2");
    CHECK(find("OK PRESS v=500000 fstop=150000 n=2"));
    CHECK(run_until(&a, &b, "DONE PRESS", 60000));
    CHECK(find("DONE PRESS n=2 lost=0 missed=0"));
    CHECK(count("DONE PRESS") + count("ERR PRESS") == 1);
    CHECK(!app_driver_on(&a));
    CHECK(b.peak_mgf >= 150000);
    CHECK(b.peak_mgf < 160000);        /* stops within ~1 um past F_stop at the bottom */
    CHECK_NEAR(b.st.pos_nm, STUB_NM + 500000, 3000);
    CHECK(count("S ") > 2 * 2 * 4000 * 0.9);   /* 2 x (4 mm down + up) at 0.5 mm/s */
    CHECK(count("F ") == count("S "));
    CHECK(!find("FAULT"));
    app_line(&a, "PRESS 2000");
    CHECK(find("ERR PRESS speed"));
    app_line(&a, "PRESS 500 300");
    CHECK(find("ERR PRESS fstop"));
    /* wire-unit validation before scaling (UBSan aborts on a signed overflow) */
    app_line(&a, "PRESS 2147483647");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS speed"));
    app_line(&a, "PRESS -2147483647");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS speed"));
    app_line(&a, "PRESS 500 2147483647");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS fstop"));
    app_line(&a, "PRESS 500 -2147483647");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS fstop"));
    app_line(&a, "PRESS 500 150 2147483647");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS count"));
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));

    /* RAISE 10 mm, HOLD averages the U2 samples */
    app_line(&a, "RAISE 10000");
    run(&a, &b, 13000);   /* 0.9 mm/s: it starts inside the stub zone */
    CHECK(a.st == ST_IDLE);
    CHECK_NEAR(b.st.pos_nm, STUB_NM + 10500000, 3000);
    app_line(&a, "HOLD 200");
    CHECK(find("ERR HOLD no_u2"));
    b.u2_period = 4;
    run(&a, &b, 5);
    app_line(&a, "HOLD 200");
    run(&a, &b, 250);
    CHECK(find("HOLD n=50 bx=41000 by=-2000 bz=5400000"));
    app_line(&a, "PRESS 500");
    CHECK(find("ERR PRESS start_too_low") == NULL);   /* far above: allowed */
    app_line(&a, "STOP");
    run(&a, &b, 1000);

    /* e-stop during a press: FAULT, driver off; STOP never clears; CLEAR refused until the loop
     * closes; the touch-off is gone and must be redone */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 1500);
    b.estop = 1;
    run(&a, &b, 2);
    CHECK(find("FAULT ESTOP"));
    CHECK(!app_driver_on(&a));
    double p = b.st.pos_nm;
    run(&a, &b, 500);
    CHECK(b.st.pos_nm == p);
    app_line(&a, "STOP");
    CHECK(find("OK STOP fault=ESTOP"));
    CHECK(a.st == ST_FAULT && a.latched);
    app_line(&a, "RAISE 1000");
    CHECK(find("ERR RAISE fault=ESTOP"));
    app_line(&a, "CLEAR");
    CHECK(find("ERR CLEAR ESTOP"));
    b.estop = 0;
    run(&a, &b, 2);
    app_line(&a, "STOP");                 /* still latched after the loop closes */
    CHECK(a.st == ST_FAULT);
    app_line(&a, "CLEAR");
    CHECK(find("OK CLEAR"));
    CHECK(a.st == ST_IDLE && !a.latched && !a.zero_valid && a.homed);
    app_line(&a, "PRESS 500");
    CHECK(find("ERR PRESS not_zeroed"));
    app_line(&a, "RAISE 1000");
    run(&a, &b, 2000);
    app_line(&a, "ZERO");
    CHECK(run_until(&a, &b, "DONE ZERO", 120000));

    /* DRDY silent > 5 ms while pressing: FAULT LOADCELL, then 1 mm up */
    nlines = 0;
    app_line(&a, "PRESS 500");
    run(&a, &b, 1800);
    p = b.st.pos_nm;
    b.drdy_dead = 1;
    run(&a, &b, 7);
    CHECK(find("FAULT LOADCELL"));
    CHECK(app_driver_on(&a));            /* armed for the back-off only */
    run(&a, &b, 3000);
    CHECK(find("RETREAT_DONE"));
    CHECK(!find("RETREAT_ABORT"));
    CHECK(find("ERR PRESS") == NULL && find("DONE PRESS") == NULL);   /* the FAULT line is the outcome */
    CHECK_NEAR(b.st.pos_nm - p, 1000000, 20000);
    CHECK(!a.z.moving);
    CHECK(!app_driver_on(&a));

    /* overload spike while pressing */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 100);
    {
        sensors_t s = b.s;
        s.lc_raw = LC_OFFSET + (int32_t)(260000.0 * 1000000 / 466000);
        app_tick_1ms(&a, &s);
    }
    CHECK(find("FAULT OVERLOAD"));
    CHECK(app_driver_on(&a) && a.retreat);   /* overload in contact states backs off 1 mm too */
    CHECK(run_until(&a, &b, "RETREAT_DONE", 3000));
    CHECK(!app_driver_on(&a));
    app_line(&a, "CLEAR");                /* unloaded now: clears, but the touch-off is gone */
    CHECK(find("OK CLEAR"));
    CHECK(!a.zero_valid);

    /* heartbeat lost while moving */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "RAISE 10000");
    b.hb = 0;
    CHECK(run_until(&a, &b, "FAULT HEARTBEAT", 1300));
    CHECK(!app_driver_on(&a));

    /* unhomed: more than 2 mm below the power-up position */
    setup(&a, &b);
    b.st.pos_nm -= 2100000;
    run(&a, &b, 2);
    CHECK(find("FAULT UNHOMED"));

    /* stalled motor: following error */
    setup(&a, &b);
    home_and_zero(&a, &b);
    b.st.stalled = 1;
    app_line(&a, "RAISE 5000");
    CHECK(run_until(&a, &b, "FAULT FOLLOWING", 2000));

    /* soft limit: carriage pushed past the upper limit margin (switch failed closed open) */
    setup(&a, &b);
    home_and_zero(&a, &b);
    b.st.pos_nm = a.home_enc_nm + 600000;
    run(&a, &b, 1);
    CHECK(find("FAULT LIMIT_UP") || find("FAULT SOFTLIMIT"));


    /* B1 boot: encoder drift and a stale load cell while idle give no steps, no EN, no fault, no retreat */
    setup(&a, &b);
    b.drdy_dead = 1;
    for (int i = 0; i < 3000; i++) {
        b.st.pos_nm += 20;                /* 60 um of drift (thermal, a hand on the carriage) */
        run(&a, &b, 1);
        CHECK(!app_driver_on(&a));
    }
    CHECK(b.steps_off == 0);
    CHECK(!find("FAULT"));
    CHECK(!find("RETREAT"));
    app_line(&a, "STATUS");
    CHECK(strstr(lines[nlines - 1], " armed=0 "));
    app_line(&a, "ZERO");
    CHECK(find("ERR ZERO not_homed"));
    {   /* arming re-bases on the encoder: HOME starts from where the carriage is, no catch-up jump */
        double p0 = b.st.pos_nm;
        app_line(&a, "HOME");
        run(&a, &b, 20);
        CHECK(b.st.pos_nm >= p0 && b.st.pos_nm - p0 < 50000);
        CHECK(run_until(&a, &b, "DONE HOME", 20000));
        CHECK(!app_driver_on(&a));
        CHECK(a.st == ST_IDLE);
    }
    /* a homed bench with a dead load cell refuses ZERO (and so PRESS) instead of moving */
    app_line(&a, "ZERO");
    CHECK(find("ERR ZERO loadcell"));
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));
    /* RAISE does not need the load cell and does not fault on it */
    app_line(&a, "RAISE 100");
    run(&a, &b, 1000);
    CHECK(find("DONE") == find("DONE HOME") && !find("FAULT"));
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));
    CHECK(b.steps_off == 0);

    /* B3 retreat interlocks.  (a) STOP mid-retreat halts at once and disarms */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 1800);
    b.drdy_dead = 1;
    CHECK(run_until(&a, &b, "FAULT LOADCELL", 20));
    run(&a, &b, 300);
    CHECK(a.retreat && app_driver_on(&a));
    app_line(&a, "STOP");
    CHECK(!app_driver_on(&a) && !a.retreat && !a.z.moving);
    CHECK(find("ERR STOP LOADCELL") == NULL);   /* the load cell is not a fault outside motion */
    CHECK(find("OK STOP"));
    p = b.st.pos_nm;
    run(&a, &b, 500);
    CHECK(b.st.pos_nm == p);
    CHECK(!find("RETREAT_DONE"));

    /* (b) stalled motor mid-retreat: RETREAT_ABORT FOLLOWING, driver off */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 1800);
    b.drdy_dead = 1;
    CHECK(run_until(&a, &b, "FAULT LOADCELL", 20));
    run(&a, &b, 100);
    b.st.stalled = 1;
    CHECK(run_until(&a, &b, "RETREAT_ABORT FOLLOWING", 1000));
    CHECK(!app_driver_on(&a) && !a.retreat);
    CHECK(!find("RETREAT_DONE"));
    app_line(&a, "STOP");                 /* halted already; the fault stays latched */
    CHECK(find("OK STOP fault=LOADCELL"));
    app_line(&a, "CLEAR");                /* DRDY still dead: LOADCELL and FOLLOWING stay */
    CHECK(find("ERR CLEAR LOADCELL"));
    CHECK(a.latched == ((1u << FAULT_LOADCELL) | (1u << FAULT_FOLLOWING)));
    b.drdy_dead = 0;
    b.st.stalled = 0;
    run(&a, &b, 2);
    app_line(&a, "CLEAR");
    CHECK(find("OK CLEAR"));

    /* (c) host lost mid-retreat: RETREAT_ABORT HEARTBEAT */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 1200);
    b.hb = 0;
    run(&a, &b, 600);
    b.drdy_dead = 1;
    CHECK(run_until(&a, &b, "FAULT LOADCELL", 20));
    CHECK(run_until(&a, &b, "RETREAT_ABORT HEARTBEAT", 1000));
    CHECK(!app_driver_on(&a));

    /* (d) e-stop mid-retreat */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 1800);
    b.drdy_dead = 1;
    CHECK(run_until(&a, &b, "FAULT LOADCELL", 20));
    run(&a, &b, 200);
    b.estop = 1;
    CHECK(run_until(&a, &b, "RETREAT_ABORT ESTOP", 5));
    CHECK(!app_driver_on(&a));

    /* B4: STOP under compression, then ZERO lifts before taring and keeps the overload reference */
    setup(&a, &b);
    home_and_zero(&a, &b);
    CHECK(a.lc_tare0_set && a.lc_tare0 == LC_OFFSET);
    app_line(&a, "PRESS 200 200");
    while (a.force_mgf < 80000 && a.st == ST_PRESSING) run(&a, &b, 1);
    app_line(&a, "STOP");
    CHECK(find("ERR PRESS stopped n=0"));
    run(&a, &b, 200);
    CHECK(a.st == ST_IDLE && force_mgf(b.st.pos_nm) > 70000);   /* resting on the switch */
    app_line(&a, "PRESS 500");
    CHECK(find("ERR PRESS start_too_low"));
    app_line(&a, "ZERO");
    CHECK(!a.zero_valid);
    CHECK(run_until(&a, &b, "DONE ZERO", 120000));
    CHECK_NEAR(a.lc_tare, LC_OFFSET, 3);             /* taken unloaded */
    CHECK_NEAR(a.stub_z_nm, (int32_t)(STUB_NM - LIM_UP_NM), 3000);
    /* a tare taken under load cannot hide an overload: the first tare still counts */
    a.lc_tare = LC_OFFSET + (int32_t)(100000.0 * 1000000 / 466000);
    b.peak_mgf = 0;
    app_line(&a, "PRESS 500 200");
    CHECK(run_until(&a, &b, "FAULT OVERLOAD", 30000));
    CHECK(b.peak_mgf < 265000);
    app_line(&a, "STOP");
    CHECK(find("OK STOP"));

    /* B4: the zero moved by more than 20 gf (a tare under load or a drifting cell): refused */
    setup(&a, &b);
    home_and_zero(&a, &b);
    b.lc_off = LC_OFFSET + (int32_t)(30000.0 * 1000000 / 466000);
    app_line(&a, "ZERO");
    CHECK(run_until(&a, &b, "ERR ZERO tare_shift", 120000));
    CHECK(!a.zero_valid && a.st == ST_IDLE && !app_driver_on(&a));
    app_line(&a, "PRESS 500");
    CHECK(find("ERR PRESS not_zeroed"));
    /* a cancelled ZERO leaves PRESS refused too */
    b.lc_off = LC_OFFSET;
    app_line(&a, "ZERO");
    run(&a, &b, 1500);
    app_line(&a, "STOP");
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));
    nlines = 0;
    app_line(&a, "PRESS 500");
    CHECK(find("ERR PRESS not_zeroed"));

    /* F3: one terminal line per PRESS: no switch under the tip -> ERR PRESS no_fstop, no DONE */
    setup(&a, &b);
    home_and_zero(&a, &b);
    b.no_switch = 1;
    nlines = 0;
    app_line(&a, "PRESS 1000 150 3");
    CHECK(run_until(&a, &b, "ERR PRESS no_fstop", 30000));
    run(&a, &b, 2000);
    CHECK(find("ERR PRESS no_fstop n=0 lost=0 missed=0"));
    CHECK(count("DONE PRESS") == 0 && count("ERR PRESS") == 1);
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));
    CHECK_NEAR(b.st.pos_nm, STUB_NM + 500000, 3000);   /* back at the top */
    /* STOP mid-press: ERR PRESS stopped, and nothing after it */
    b.no_switch = 0;
    nlines = 0;
    app_line(&a, "PRESS 500 150 2");
    run(&a, &b, 5000);
    app_line(&a, "STOP");
    run(&a, &b, 3000);
    CHECK(find("ERR PRESS stopped n=0"));
    CHECK(count("DONE PRESS") == 0 && count("ERR PRESS") == 1);

    /* F4: lines the transport refused are counted and reported with the run */
    setup(&a, &b);
    home_and_zero(&a, &b);
    drop_every = 97;
    ndropped = 0;
    app_line(&a, "PRESS 500 150 2");
    CHECK(run_until(&a, &b, "DONE PRESS", 60000));
    {
        char want[64];
        snprintf(want, sizeof want, "DONE PRESS n=2 lost=%ld missed=0", ndropped);
        CHECK(ndropped > 10);
        CHECK(find(want));
    }
    /* DRDYs lost to overcapture are reported too */
    drop_every = 0;
    b.s.lc_missed = 0;
    app_line(&a, "PRESS 500");
    run(&a, &b, 500);
    b.s.lc_missed = 3;     /* sense() keeps the field */
    CHECK(run_until(&a, &b, "DONE PRESS", 60000));
    CHECK(find("DONE PRESS n=1 lost=0 missed=3"));


    /* ---- authorization state (round 2) ---- */
    /* blocker: a failed ZERO after a DRDY glitch must not leave PRESS authorized after recovery */
    setup(&a, &b);
    home_and_zero(&a, &b);
    CHECK(a.zero_valid);
    b.drdy_dead = 1;
    run(&a, &b, 10);
    CHECK(!a.zero_valid);                 /* the glitch alone invalidates the touch-off */
    CHECK(!find("FAULT"));                /* idle: not a fault (B1) */
    app_line(&a, "ZERO");
    CHECK(find("ERR ZERO loadcell"));
    b.drdy_dead = 0;
    run(&a, &b, 2);
    nlines = 0;
    app_line(&a, "PRESS 500");
    CHECK(find("ERR PRESS not_zeroed"));
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));
    run(&a, &b, 1000);
    app_line(&a, "PRESS 500");
    CHECK(count("ERR PRESS not_zeroed") == 2);   /* stays refused until a successful ZERO */
    app_line(&a, "ZERO");
    CHECK(run_until(&a, &b, "DONE ZERO", 120000));
    CHECK(a.zero_valid);
    app_line(&a, "PRESS 500");
    CHECK(find("OK PRESS"));
    CHECK(run_until(&a, &b, "DONE PRESS", 30000));

    /* an SPI error at idle invalidates too */
    b.lc_err = 1;
    run(&a, &b, 1);
    CHECK(!a.zero_valid && !find("FAULT"));
    b.lc_err = 0;
    run(&a, &b, 2);
    app_line(&a, "PRESS 500");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS not_zeroed"));
    /* so do HOME and a fault on an unrelated move */
    app_line(&a, "ZERO");
    CHECK(run_until(&a, &b, "DONE ZERO", 120000));
    app_line(&a, "HOME");
    CHECK(!a.zero_valid);
    CHECK(run_until(&a, &b, "DONE HOME", 20000));
    app_line(&a, "PRESS 500");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS not_zeroed"));
    app_line(&a, "ZERO");
    CHECK(run_until(&a, &b, "DONE ZERO", 120000));
    app_line(&a, "RAISE 5000");
    b.hb = 0;
    CHECK(run_until(&a, &b, "FAULT HEARTBEAT", 1300));
    CHECK(!a.zero_valid && a.latched == 1u << FAULT_HEARTBEAT);
    /* every motion command goes through the one predicate: refused while latched */
    nlines = 0;
    const char *cmds[] = {"HOME", "ZERO", "PRESS 500", "RAISE 100", "HOLD 100"};
    for (int i = 0; i < 5; i++) {
        app_line(&a, cmds[i]);
        CHECK(strstr(lines[nlines - 1], " fault=HEARTBEAT") != NULL);
    }
    CHECK(!app_driver_on(&a) && b.steps_off == 0);
    b.hb = 1;
    app_line(&a, "CLEAR");                /* no standing condition for a heartbeat fault */
    CHECK(!strcmp(lines[nlines - 1], "OK CLEAR"));
    app_line(&a, "CLEAR");                /* nothing latched: a no-op */
    CHECK(!strcmp(lines[nlines - 1], "OK CLEAR"));
    app_line(&a, "PRESS 500");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS not_zeroed"));

    /* fix-now: persistent overload.  Loaded: STOP keeps the fault, CLEAR refuses while the load
     * stays (whether or not anything is armed), and nothing can move. */
    setup(&a, &b);
    home_and_zero(&a, &b);
    b.extra_mgf = 300000;                 /* someone leans on the cell at idle */
    run(&a, &b, 2);
    CHECK(find("FAULT OVERLOAD"));        /* evaluated idle too, not only when armed */
    CHECK(!a.retreat && !app_driver_on(&a));   /* not in contact states: no back-off */
    app_line(&a, "STOP");
    CHECK(find("OK STOP fault=OVERLOAD"));
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "ERR CLEAR OVERLOAD"));
    app_line(&a, "RAISE 1000");
    CHECK(!strcmp(lines[nlines - 1], "ERR RAISE fault=OVERLOAD"));
    run(&a, &b, 500);
    CHECK(count("FAULT OVERLOAD") == 1 && !app_driver_on(&a));
    /* a dead cell cannot prove the load is gone */
    b.extra_mgf = 0;
    b.drdy_dead = 1;
    run(&a, &b, 10);
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "ERR CLEAR OVERLOAD"));
    /* unloaded and healthy: CLEAR succeeds; the touch-off must be redone */
    b.drdy_dead = 0;
    run(&a, &b, 2);
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "OK CLEAR"));
    CHECK(a.st == ST_IDLE && !a.zero_valid);
    app_line(&a, "RAISE 1000");
    run(&a, &b, 2000);
    CHECK(count("FAULT OVERLOAD") == 1);

    /* overload while pressing into a jammed switch: back off 1 mm; if the load persists after the
     * back-off (the jam is on the cell), CLEAR still refuses */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 1000);
    b.extra_mgf = 300000;
    CHECK(run_until(&a, &b, "FAULT OVERLOAD", 5));
    CHECK(run_until(&a, &b, "RETREAT_DONE", 3000));
    app_line(&a, "STOP");
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "ERR CLEAR OVERLOAD"));
    b.extra_mgf = 0;
    run(&a, &b, 2);
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "OK CLEAR"));

    /* CLEAR during a retreat is refused (STOP first) */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 1800);
    b.drdy_dead = 1;
    CHECK(run_until(&a, &b, "FAULT LOADCELL", 20));
    run(&a, &b, 100);
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "ERR CLEAR retreat"));
    CHECK(a.retreat);

    /* unhomed travel: CLEAR re-bases the unhomed window, HOME is still required for PRESS */
    setup(&a, &b);
    b.st.pos_nm -= 2100000;
    run(&a, &b, 2);
    CHECK(find("FAULT UNHOMED"));
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "OK CLEAR"));
    app_line(&a, "RAISE 500");
    run(&a, &b, 1500);
    CHECK(count("FAULT UNHOMED") == 1);
    app_line(&a, "PRESS 500");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS not_homed"));


    /* ---- USB detach (PA9 VBUS_SENSE low) = host gone: like heartbeat loss ---- */
    setup(&a, &b);
    home_and_zero(&a, &b);
    b.unplugged = 1;                      /* idle: nothing happens */
    run(&a, &b, 100);
    CHECK(!find("FAULT") && a.st == ST_IDLE && !app_driver_on(&a));
    b.unplugged = 0;
    run(&a, &b, 10);
    app_line(&a, "PRESS 500");
    run(&a, &b, 800);
    b.unplugged = 1;                      /* cable pulled mid-press; HB lines still "arrive" in the sim */
    CHECK(run_until(&a, &b, "FAULT VBUS", 3));
    CHECK(!app_driver_on(&a) && a.st == ST_FAULT && (a.latched & (1u << FAULT_VBUS)) && !a.zero_valid);
    p = b.st.pos_nm;
    run(&a, &b, 500);
    CHECK(b.st.pos_nm == p);
    b.unplugged = 0;                      /* re-plugged: the fault is still latched, STATUS shows it */
    run(&a, &b, 10);
    CHECK(a.st == ST_FAULT);
    app_line(&a, "STATUS");
    CHECK(strstr(lines[nlines - 1], "fault=VBUS") != NULL);
    app_line(&a, "PRESS 500");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS fault=VBUS"));
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "OK CLEAR"));
    app_line(&a, "PRESS 500");
    CHECK(!strcmp(lines[nlines - 1], "ERR PRESS not_zeroed"));
    /* detach during a load-cell retreat aborts it */
    app_line(&a, "ZERO");
    CHECK(run_until(&a, &b, "DONE ZERO", 120000));
    app_line(&a, "PRESS 500");
    run(&a, &b, 1800);
    b.drdy_dead = 1;
    CHECK(run_until(&a, &b, "FAULT LOADCELL", 20));
    run(&a, &b, 100);
    b.unplugged = 1;
    CHECK(run_until(&a, &b, "RETREAT_ABORT VBUS", 3));
    CHECK(!app_driver_on(&a) && (a.latched & (1u << FAULT_VBUS)));
    b.unplugged = 0;
    b.drdy_dead = 0;

    /* ---- U2 mode follows the state; Z-only results stream as B lines and are not HOLD sets ---- */
    setup(&a, &b);
    home_and_zero(&a, &b);
    CHECK(app_u2_mode(&a) == TMAG_REST);
    b.u2_period = 1;
    b.u2_zonly = 1;
    nlines = 0;
    app_line(&a, "STREAM 1");
    run(&a, &b, 10);
    CHECK(nstream[2] == 0);               /* no M lines from Z-only results */
    app_line(&a, "PRESS 500");
    CHECK(app_u2_mode(&a) == TMAG_PRESS);
    run(&a, &b, 10);
    app_line(&a, "STOP");
    run(&a, &b, 200);
    CHECK(app_u2_mode(&a) == TMAG_REST);
    app_line(&a, "HOLD 100");
    run(&a, &b, 150);
    CHECK(find("HOLD n=0 "));             /* Z-only results are not X/Y/Z sets */
    b.u2_zonly = 0;
    app_line(&a, "HOLD 100");
    run(&a, &b, 150);
    CHECK(find("HOLD n=100 bx=41000 by=-2000 bz=5400000"));

    /* ---- card: CARD asks main.c for a read; CARDSET validates and asks for a write ---- */
    setup(&a, &b);
    app_line(&a, "CARD");
    CHECK(a.card_req == CARD_REQ_READ);
    app_card_result(&a, CARD_REQ_READ, CARD_BLANK, NULL);
    CHECK(!strcmp(lines[nlines - 1], "CARD none status=blank u2_found=0"));
    CHECK(a.card_req == CARD_REQ_NONE);
    app_line(&a, "CARDSET 42 1 1 16000 2048 1000000");
    CHECK(!strcmp(lines[nlines - 1], "ERR CARDSET bad_args"));
    app_line(&a, "CARDSET 42 3 1 16000 2048 1000000 1330");
    CHECK(!strcmp(lines[nlines - 1], "ERR CARDSET u1"));
    app_line(&a, "CARDSET 1000000 1 1 16000 2048 1000000 1330");
    CHECK(!strcmp(lines[nlines - 1], "ERR CARDSET serial"));   /* sn is SB + 6 digits: no aliasing */
    app_line(&a, "CARDSET 42 1 1 16000 2048 3000000 1330");
    CHECK(!strcmp(lines[nlines - 1], "ERR CARDSET u2_gain"));
    CHECK(a.card_req == CARD_REQ_NONE);
    app_line(&a, "CARDSET 42 1 1 16000 2048 1001000 1330");
    CHECK(a.card_req == CARD_REQ_WRITE);
    CHECK(!strcmp(a.card_new.sn, "SB000042") && !strcmp(a.card_new.u1, "MT9102ET") && a.card_new.u2);
    CHECK(a.card_new.u2_gain_ppm == 1001000 && a.card_new.die_um == 1330);
    app_card_result(&a, CARD_REQ_WRITE, CARD_BUS, NULL);
    CHECK(!strcmp(lines[nlines - 1], "ERR CARDSET bus"));
    app_line(&a, "CARDSET 42 1 1 16000 2048 1001000 1330");
    app_card_result(&a, CARD_REQ_WRITE, CARD_OK, &a.card_new);
    CHECK(!strcmp(lines[nlines - 2], "OK CARDSET"));
    CHECK(!strcmp(lines[nlines - 1], "CARD sn=SB000042 u1=MT9102ET u2=1 u2_found=0 sens=16000 zero=2048 gain=1001000 die=1330"));
    app_line(&a, "STATUS");
    CHECK(strstr(lines[nlines - 1], " card=SB000042") != NULL);
    /* CARDSET refused while moving / faulted (one authorization predicate) */
    app_line(&a, "HOME");
    app_line(&a, "CARDSET 42 1 1 16000 2048 1001000 1330");
    CHECK(!strcmp(lines[nlines - 1], "ERR CARDSET busy st=HOMING"));
    app_line(&a, "CARD");                  /* no card bus maintenance while armed */
    CHECK(!strcmp(lines[nlines - 1], "ERR CARD busy st=HOMING"));
    CHECK(a.card_req == CARD_REQ_NONE && app_card_take(&a) == CARD_REQ_NONE);

    /* ---- a queued CARDSET reserves the bench: CARDSET + RAISE in one RX batch never overlap ---- */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "CARDSET 42 1 1 16000 2048 1001000 1330");
    app_line(&a, "RAISE 1000");
    CHECK(!strcmp(lines[nlines - 1], "ERR RAISE busy card"));
    app_line(&a, "CARD");
    CHECK(!strcmp(lines[nlines - 1], "ERR CARD busy card"));   /* no conflicting second request */
    run(&a, &b, 1);
    CHECK(app_card_take(&a) == CARD_REQ_WRITE && a.card_busy);
    p = b.st.pos_nm;
    for (int i = 0; i < 40; i++) {         /* the job runs over ~40 ticks; nothing may arm meanwhile */
        app_line(&a, "PRESS 500");
        CHECK(!strcmp(lines[nlines - 1], "ERR PRESS busy card"));
        run(&a, &b, 1);
        CHECK(!app_driver_on(&a) && !a.armed);
    }
    CHECK(b.st.pos_nm == p && b.steps_off == 0);
    app_card_result(&a, CARD_REQ_WRITE, CARD_OK, &a.card_new);
    CHECK(!a.card_busy);
    app_line(&a, "RAISE 1000");
    CHECK(!strcmp(lines[nlines - 1], "OK RAISE"));
    run(&a, &b, 1500);
    /* a fault between enqueue and execution cancels the write */
    app_line(&a, "CARDSET 43 1 1 16000 2048 1001000 1330");
    b.estop = 1;
    run(&a, &b, 1);
    CHECK(find("FAULT ESTOP") && find("ERR CARDSET cancelled fault"));
    CHECK(app_card_take(&a) == CARD_REQ_NONE && !a.card_busy);
    b.estop = 0;
    run(&a, &b, 2);
    app_line(&a, "CLEAR");
    /* and so does a detach (the read too) */
    app_line(&a, "CARD");
    b.unplugged = 1;
    run(&a, &b, 1);
    CHECK(find("ERR CARD cancelled detached") && app_card_take(&a) == CARD_REQ_NONE);
    b.unplugged = 0;

    /* ---- overload and detach in the same tick: the overload retreat never starts ---- */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "PRESS 500");
    run(&a, &b, 1800);                    /* on the switch */
    CHECK(a.st == ST_PRESSING && b.st.pos_nm < STUB_NM);
    b.extra_mgf = 300000;
    b.unplugged = 1;
    run(&a, &b, 1);
    CHECK(find("FAULT OVERLOAD") && find("RETREAT_ABORT VBUS"));
    CHECK(!a.armed && !a.retreat && !app_driver_on(&a) && (a.latched & (1u << FAULT_VBUS)));
    p = b.st.pos_nm;
    run(&a, &b, 200);
    CHECK(b.st.pos_nm == p);
    b.extra_mgf = 0;
    b.unplugged = 0;

    /* ---- overdue supervision (guard.c stopped the steps) faults a moving bench, not an idle one ---- */
    setup(&a, &b);
    home_and_zero(&a, &b);
    b.overdue = 1;
    run(&a, &b, 5);
    CHECK(!find("FAULT"));
    b.overdue = 0;
    app_line(&a, "RAISE 2000");
    run(&a, &b, 100);
    b.overdue = 1;
    CHECK(run_until(&a, &b, "FAULT OVERDUE", 2));
    CHECK(!app_driver_on(&a) && (a.latched & (1u << FAULT_OVERDUE)));
    b.overdue = 0;


    /* FORCE: force curve, press to F_limit and release, C lines on a 10 um travel grid */
    setup(&a, &b);
    app_line(&a, "FORCE");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE not_homed"));
    app_line(&a, "HOME");
    CHECK(run_until(&a, &b, "DONE HOME", 20000));
    app_line(&a, "FORCE");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE not_zeroed"));
    app_line(&a, "ZERO");
    CHECK(run_until(&a, &b, "DONE ZERO", 120000));
    app_line(&a, "FORCE 5");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE speed"));
    app_line(&a, "FORCE 201");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE speed"));
    app_line(&a, "FORCE 100 201");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE flimit"));
    app_line(&a, "FORCE 100 -2147483647");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE flimit"));
    app_line(&a, "FORCE 100 100 1");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE step"));
    app_line(&a, "FORCE 100 100 2147483647");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE step"));
    app_line(&a, "FORCE 100 100 10 1");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE bad_args"));
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));
    {
        double top = b.st.pos_nm;
        nlines = 0;
        nc = 0;
        b.peak_mgf = 0;
        app_line(&a, "FORCE");
        CHECK(!strcmp(lines[nlines - 1], "OK FORCE v=100000 flimit=100000 step=10000 cap=120000"));
        CHECK(a.st == ST_FORCE && app_driver_on(&a));
        app_line(&a, "PRESS 500");
        CHECK(!strcmp(lines[nlines - 1], "ERR PRESS busy st=FORCE"));
        CHECK(run_until(&a, &b, "DONE FORCE", 120000));
        char want[64];
        snprintf(want, sizeof want, "DONE FORCE n=%ld lost=0 missed=0", nc);
        CHECK(!strcmp(lines[nlines - 1], want));
        CHECK(count("DONE FORCE") + count("ERR FORCE") == 1);
        CHECK(!find("FAULT"));
        CHECK(a.st == ST_IDLE && !app_driver_on(&a));
        CHECK_NEAR(b.st.pos_nm, top, 3000);              /* back at the start height */
        CHECK(b.peak_mgf >= 100000 && b.peak_mgf < 103000); /* stops within ~0.3 um of F_limit (10 gf/um bottom) */
        CHECK(nc > 800 && nc < 1100);
        /* one press run then one release run */
        long k = 0;
        while (k < nc && c_dir[k] == 1) k++;
        long npress = k;
        while (k < nc && c_dir[k] == -1) k++;
        CHECK_EQ(k, nc);
        CHECK(npress > 400 && nc - npress > 380);
        CHECK_NEAR(c_x[0], -500000, 3000);               /* starts 0.5 mm above the ZERO contact */
        CHECK_NEAR(c_x[nc - 1], -500000, 12000);         /* and ends there */
        long xmax = 0, firstc = -1, gaps = 0;
        for (long i = 0; i < nc; i++) {
            if (c_x[i] > xmax) xmax = c_x[i];
            /* press: travel never goes back; release: never forward, but for one encoder count of
             * closed-loop dither at the turn-around, where the 2 gf rule samples */
            if (i && i < npress) CHECK(c_x[i] >= c_x[i - 1]);
            if (i > npress) CHECK(c_x[i] <= c_x[i - 1] + 1954);
            if (i && i != npress && labs(c_x[i] - c_x[i - 1]) > 10000 + 1953 + 1) gaps++;
            if (firstc < 0 && i < npress && c_f[i] > 3000) firstc = i;
        }
        CHECK_EQ(gaps, 0);                               /* no hole in the 10 um grid */
        CHECK(firstc > 0 && labs(c_x[firstc]) <= 4000);  /* the contact is travel 0 (ZERO's 3 gf) */
        CHECK_NEAR(xmax, 3500000 + 1750, 4000);          /* bottom-out at 3.5 mm, 100 gf at +1.75 um */
        CHECK_NEAR(c_f[npress - 1], 100000, 3000);       /* the turning point is a sample */
        /* spring zone: one sample per 10 um cell (+ the 2 gf force rule: 52 gf over the zone) */
        long nz = 0;
        for (long i = 0; i < npress; i++) nz += c_x[i] >= 500000 && c_x[i] < 3000000;
        CHECK(nz >= 250 && nz <= 260);
        /* a mid-travel sample matches the switch model (30 gf + 15 gf/mm) */
        for (long i = 0; i < npress; i++)
            if (c_x[i] >= 2000000) { CHECK_NEAR(c_f[i], 30000 + 15 * c_x[i] / 1000, 300); break; }
    }
    /* F_limit never reached: the run goes 5 mm below the contact and back, ERR FORCE no_limit */
    b.no_switch = 1;
    nlines = 0;
    app_line(&a, "FORCE 200");
    CHECK(run_until(&a, &b, "ERR FORCE", 120000));
    CHECK(!strncmp(lines[nlines - 1], "ERR FORCE no_limit n=", 21));
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));
    b.no_switch = 0;
    /* STOP: exactly one terminal line, then a controlled stop */
    nlines = 0;
    app_line(&a, "FORCE 200");
    run(&a, &b, 1000);
    app_line(&a, "STOP");
    CHECK(!strncmp(lines[nlines - 2], "ERR FORCE stopped n=", 20));
    CHECK(!strcmp(lines[nlines - 1], "OK STOP"));
    run(&a, &b, 500);
    CHECK(a.st == ST_IDLE && !app_driver_on(&a));
    CHECK(count("ERR FORCE") == 1 && !find("DONE FORCE"));

    /* FORCE cap: above F_limit + 20 gf the run latches OVERLOAD (far below the 250 gf limit) and
     * backs off 1 mm like any overload in contact; STOP keeps it, CLEAR re-checks, ZERO again */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "FORCE 200 50");
    CHECK(find("OK FORCE v=200000 flimit=50000 step=10000 cap=70000"));
    run(&a, &b, 4000);                                    /* 0.3 mm into the travel: ~35 gf */
    CHECK(a.st == ST_FORCE);
    b.extra_mgf = 40000;                                  /* a 40 gf jump: 75 gf > cap, < 250 gf */
    CHECK(run_until(&a, &b, "FAULT OVERLOAD", 3));
    CHECK(a.latched & (1u << FAULT_OVERLOAD));
    CHECK(!a.zero_valid && a.retreat && app_driver_on(&a));
    CHECK(!find("DONE FORCE") && !find("ERR FORCE"));    /* the FAULT line is the outcome */
    b.extra_mgf = 0;
    CHECK(run_until(&a, &b, "RETREAT_DONE", 3000));
    CHECK(!app_driver_on(&a));
    app_line(&a, "STOP");
    CHECK(a.st == ST_FAULT);
    app_line(&a, "FORCE");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE fault=OVERLOAD"));
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "OK CLEAR"));
    app_line(&a, "FORCE");
    CHECK(!strcmp(lines[nlines - 1], "ERR FORCE not_zeroed"));
    /* the cap is FORCE's only: after the run, 75 gf idle is no fault (250 gf still is) */
    b.extra_mgf = 75000;
    run(&a, &b, 20);
    CHECK(count("FAULT OVERLOAD") == 1 && a.st == ST_IDLE);
    CHECK_EQ(a.ovl_cap_mgf, 0);
    b.extra_mgf = 0;

    /* the tripped FORCE cap is part of the latched fault: STOP right after the trip (retreat cut
     * short) with the load held, then CLEAR must re-check against 70 gf, not 250 gf (review of #7) */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "FORCE 200 50");
    run(&a, &b, 4000);
    b.extra_mgf = 40000;
    CHECK(run_until(&a, &b, "FAULT OVERLOAD", 3));
    app_line(&a, "STOP");                                 /* retreat interrupted, the load stays */
    CHECK(find("OK STOP fault=OVERLOAD") && !app_driver_on(&a) && !a.retreat);
    CHECK_EQ(a.ovl_cap_mgf, 70000);
    run(&a, &b, 50);
    CHECK(a.force_mgf > 70000 && a.force_mgf < 250000);  /* ~75 gf: above the cap, below 250 gf */
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "ERR CLEAR OVERLOAD"));
    CHECK(a.st == ST_FAULT && (a.latched & (1u << FAULT_OVERLOAD)));
    app_line(&a, "STOP");                                 /* a second STOP changes nothing */
    run(&a, &b, 500);
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "ERR CLEAR OVERLOAD"));
    CHECK_EQ(a.ovl_cap_mgf, 70000);
    app_line(&a, "RAISE 1000");
    CHECK(!strcmp(lines[nlines - 1], "ERR RAISE fault=OVERLOAD"));
    /* reference-changing commands are refused while latched (review 2 of #7): LCAL 1 used to rescale
     * the 75 gf to 0 and let CLEAR and RAISE through */
    app_line(&a, "LCAL 1");
    CHECK(!strcmp(lines[nlines - 1], "ERR LCAL fault=OVERLOAD"));
    CHECK_EQ(a.lc_ngf_per_code, 466000);
    app_line(&a, "ZERO");
    CHECK(!strcmp(lines[nlines - 1], "ERR ZERO fault=OVERLOAD"));
    app_line(&a, "CARDSET 1 1 1 16000 2048 1000000 1330");
    CHECK(!strcmp(lines[nlines - 1], "ERR CARDSET fault=OVERLOAD"));
    run(&a, &b, 5);
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "ERR CLEAR OVERLOAD"));
    app_line(&a, "RAISE 1000");
    CHECK(!strcmp(lines[nlines - 1], "ERR RAISE fault=OVERLOAD"));
    CHECK(!app_driver_on(&a));
    /* and even if the gain changed anyway, CLEAR re-computes the force from the raw code with the
     * gain and tares captured at the trip */
    a.lc_ngf_per_code = 1;
    run(&a, &b, 5);
    CHECK(a.force_mgf < 1000);                            /* the live reading now looks unloaded */
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "ERR CLEAR OVERLOAD"));
    a.lc_ngf_per_code = 466000;
    run(&a, &b, 5);
    /* the load drops to 60 gf (still on the switch, below the cap): CLEAR succeeds, the cap goes */
    b.extra_mgf = 25000;
    run(&a, &b, 5);
    CHECK(a.force_mgf > 50000 && a.force_mgf <= 70000);
    app_line(&a, "CLEAR");
    CHECK(!strcmp(lines[nlines - 1], "OK CLEAR"));
    CHECK(a.st == ST_IDLE && !a.latched && !a.zero_valid);
    CHECK_EQ(a.ovl_cap_mgf, 0);
    b.extra_mgf = 75000;                                  /* idle: back to the 250 gf limit */
    run(&a, &b, 20);
    CHECK(count("FAULT OVERLOAD") == 1 && a.st == ST_IDLE);
    b.extra_mgf = 0;
    /* the cap ends with a run that ends without a fault (STOP of a FORCE run) */
    setup(&a, &b);
    home_and_zero(&a, &b);
    app_line(&a, "FORCE 200");
    run(&a, &b, 1000);
    CHECK_EQ(a.ovl_cap_mgf, 120000);
    /* reference-changing commands are refused during an active FORCE run */
    app_line(&a, "LCAL 1");
    CHECK(!strcmp(lines[nlines - 1], "ERR LCAL busy st=FORCE"));
    app_line(&a, "ZERO");
    CHECK(!strcmp(lines[nlines - 1], "ERR ZERO busy st=FORCE"));
    app_line(&a, "HOME");
    CHECK(!strcmp(lines[nlines - 1], "ERR HOME busy st=FORCE"));
    app_line(&a, "CARDSET 1 1 1 16000 2048 1000000 1330");
    CHECK(!strcmp(lines[nlines - 1], "ERR CARDSET busy st=FORCE"));
    CHECK(a.lc_ngf_per_code == 466000 && a.st == ST_FORCE && a.zero_valid);
    app_line(&a, "STOP");
    run(&a, &b, 500);
    CHECK(a.st == ST_IDLE && a.ovl_cap_mgf == 0);
    /* idle and unlatched, LCAL is accepted (calibration) */
    app_line(&a, "LCAL 470000");
    CHECK(!strcmp(lines[nlines - 1], "OK LCAL 470000"));
    CHECK_EQ(a.lc_ngf_per_code, 470000);
    app_line(&a, "LCAL 0");
    CHECK(!strcmp(lines[nlines - 1], "ERR LCAL range"));

    /* lost C lines are counted (lost=) and the e-stop still stops a FORCE run at once */
    setup(&a, &b);
    home_and_zero(&a, &b);
    drop_every = 7;
    app_line(&a, "FORCE 200");
    CHECK(run_until(&a, &b, "DONE FORCE", 120000));
    {
        const char *d = find("DONE FORCE");
        long n = -1, lost = -1;
        CHECK(d && sscanf(d, "DONE FORCE n=%ld lost=%ld", &n, &lost) == 2);
        CHECK(lost >= n / 7 - 1 && lost > 0);
        CHECK_EQ(a.ovl_cap_mgf, 0);                    /* a completed run drops its cap */
    }
    drop_every = 0;
    app_line(&a, "FORCE 200");
    run(&a, &b, 2000);
    b.estop = 1;
    CHECK(run_until(&a, &b, "FAULT ESTOP", 2));
    CHECK(!app_driver_on(&a) && a.st == ST_FAULT && !a.zero_valid);
    b.estop = 0;

    /* lossy drive (2 % short over the 15 mm homing travel): still lands on the encoder */
    setup(&a, &b);
    b.st.gain = 0.98;
    home_and_zero(&a, &b);
    CHECK_NEAR(a.stub_z_nm, (int32_t)(STUB_NM - LIM_UP_NM), 3000);
    CHECK(!find("FAULT"));
    DONE();
}
