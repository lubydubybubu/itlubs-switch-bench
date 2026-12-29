#include "sim.h"

/* run 1 ms = 50 step ticks, then the 1 kHz closed loop; returns false on a following error */
static int run_ms(zaxis_t *z, stage_t *s, int ms, int32_t *vmax_seen, int64_t *dv_max)
{
    int ok = 1;
    for (int m = 0; m < ms; m++) {
        for (int t = 0; t < 1000 / ZAXIS_TICK_US; t++) {
            int64_t v0 = z->v_pmps;
            stage_step(s, zaxis_tick(z));
            int32_t v = zaxis_v_nmps(z);
            if (vmax_seen && abs(v) > *vmax_seen) *vmax_seen = abs(v);
            if (dv_max && llabs(z->v_pmps - v0) > *dv_max) *dv_max = llabs(z->v_pmps - v0);
        }
        if (!zaxis_encoder(z, stage_enc(s))) ok = 0;
    }
    return ok;
}

int main(void)
{
    /* plain move: reaches the target, never overshoots, respects v and a */
    {
        zaxis_t z;
        stage_t s = {0, 1.0, 0};
        zaxis_init(&z, 0, 20000000);
        z.enabled = true;
        zaxis_move(&z, -3500000, 500000);
        int32_t vmax = 0;
        int64_t dvmax = 0;
        int32_t lowest = 0;
        for (int m = 0; m < 9000 && z.moving; m++) {
            CHECK(run_ms(&z, &s, 1, &vmax, &dvmax));
            if (zaxis_pos_nm(&z) < lowest) lowest = zaxis_pos_nm(&z);
        }
        CHECK(!z.moving);
        CHECK_EQ(zaxis_pos_nm(&z), -3500000);
        CHECK(lowest >= -3500000);
        CHECK(vmax <= 500000);
        CHECK(vmax >= 499000);
        CHECK(dvmax <= 4 * 20000000LL * 1000 * ZAXIS_TICK_US / 1000000);   /* the arrival tick may drop 4 dv */
        run_ms(&z, &s, 50, NULL, NULL);   /* settle the trim */
        CHECK_NEAR((int64_t)s.pos_nm, -3500000, 2000);
        CHECK_NEAR(z.steps, -11200, 8);  /* 3.5 mm / 312.5 nm */
    }
    /* reversal mid-move and stop */
    {
        zaxis_t z;
        stage_t s = {0, 1.0, 0};
        zaxis_init(&z, 0, 20000000);
        z.enabled = true;
        zaxis_move(&z, 5000000, 2000000);
        run_ms(&z, &s, 500, NULL, NULL);
        zaxis_move(&z, 0, 2000000);
        int32_t top = 0;
        for (int m = 0; m < 6000 && z.moving; m++) {
            run_ms(&z, &s, 1, NULL, NULL);
            if (zaxis_pos_nm(&z) > top) top = zaxis_pos_nm(&z);
        }
        CHECK_EQ(zaxis_pos_nm(&z), 0);
        CHECK(top < 1100000);             /* ~0.9 mm at 2 mm/s after 0.5 s + 0.1 mm braking */
        zaxis_move(&z, 10000000, 2000000);
        run_ms(&z, &s, 1000, NULL, NULL);
        int32_t p = zaxis_pos_nm(&z);
        zaxis_stop(&z);
        for (int m = 0; m < 1000 && z.moving; m++) run_ms(&z, &s, 1, NULL, NULL);
        CHECK(!z.moving);
        CHECK_NEAR(zaxis_pos_nm(&z) - p, 100000, 3000);   /* v^2/2a = 0.1 mm */
        zaxis_halt(&z);
        CHECK_EQ(zaxis_v_nmps(&z), 0);
    }
    /* lossy drive (steps 3 % short): the encoder loop still lands within one count */
    {
        zaxis_t z;
        stage_t s = {0, 0.97, 0};
        zaxis_init(&z, 0, 20000000);
        z.enabled = true;
        zaxis_move(&z, -3000000, 500000);
        for (int m = 0; m < 8000 && z.moving; m++) CHECK(run_ms(&z, &s, 1, NULL, NULL));
        run_ms(&z, &s, 100, NULL, NULL);
        CHECK_NEAR((int64_t)s.pos_nm, -3000000, 2000);
        CHECK(z.steps < -3000000 / 312.5 * 1.02);     /* the loop issued the missing steps */
    }
    /* stalled motor: following error */
    {
        zaxis_t z;
        stage_t s = {0, 1.0, 1};
        zaxis_init(&z, 0, 20000000);
        z.enabled = true;
        zaxis_move(&z, -3000000, 1000000);
        int ok = 1;
        for (int m = 0; m < 1000 && ok; m++) ok = run_ms(&z, &s, 1, NULL, NULL);
        CHECK(!ok);
        CHECK(abs(z.follow_nm) > ZAXIS_FOLLOW_MAX_NM);
    }
    DONE();
}
