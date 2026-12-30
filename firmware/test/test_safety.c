#include <string.h>
#include "sim.h"
#include "safety.h"

int main(void)
{
    safety_cfg_t c;
    safety_defaults(&c);
    safety_in_t ok = {0};
    ok.following_ok = true;
    ok.homed = true;
    ok.z_nm = -10000000;
    ok.lc_present = true;
    ok.force_mgf = 1000;
    ok.lc_age_us = 1000;
    CHECK_EQ(safety_check(&c, &ok), FAULT_NONE);

    safety_in_t t;
#define TRY(field, val, want) do { t = ok; t.field = val; CHECK_EQ(safety_check(&c, &t), want); } while (0)
    TRY(estop_open, true, FAULT_ESTOP);
    TRY(lim_dn, true, FAULT_LIMIT_DN);
    TRY(lim_up, true, FAULT_LIMIT_UP);
    t = ok; t.lim_up = true; t.homing = true; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    TRY(force_mgf, 250001, FAULT_OVERLOAD);
    TRY(force_mgf, 250000, FAULT_NONE);
    /* a FORCE run's own cap (F_limit + 20 gf) */
    t = ok; t.force_cap_mgf = 120000; t.force_mgf = 120001; CHECK_EQ(safety_check(&c, &t), FAULT_OVERLOAD);
    t.force_mgf = 120000; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    t.force_cap_mgf = 0; t.force_mgf = 200000; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    t.force_cap_mgf = 300000; t.force_mgf = 250001; CHECK_EQ(safety_check(&c, &t), FAULT_OVERLOAD);   /* never above 250 gf */
    TRY(lc_age_us, 5001, FAULT_LOADCELL);
    TRY(lc_rail, true, FAULT_LOADCELL);
    t = ok; t.lc_present = false; t.lc_age_us = 999999; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    TRY(enc_warn, true, FAULT_ENCODER);
    TRY(enc_mismatch_nm, 4001, FAULT_ENCODER);
    TRY(following_ok, false, FAULT_FOLLOWING);
    TRY(z_nm, -24000001, FAULT_SOFTLIMIT);
    TRY(z_nm, 500001, FAULT_SOFTLIMIT);
    t = ok; t.homed = false; t.z_start_nm = 1000; t.z_nm = 1000 - 2000001; CHECK_EQ(safety_check(&c, &t), FAULT_UNHOMED);
    t = ok; t.homed = false; t.z_start_nm = 1000; t.z_nm = 1000 - 2000000; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    t = ok; t.stub_known = true; t.stub_z_nm = -10200000; t.v_nmps = -1000001; CHECK_EQ(safety_check(&c, &t), FAULT_SPEED);
    t.v_nmps = -1000000; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    t.v_nmps = -2000000; t.z_nm = -9600000; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);   /* 0.6 mm above */
    t = ok; t.moving = true; t.move_limit_ms = 100; t.move_age_ms = 101; CHECK_EQ(safety_check(&c, &t), FAULT_TIMEOUT);
    t = ok; t.moving = true; t.hb_age_ms = 1001; CHECK_EQ(safety_check(&c, &t), FAULT_HEARTBEAT);
    t = ok; t.moving = false; t.hb_age_ms = 999999; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    t = ok; t.moving = true; t.usb_detached = true; CHECK_EQ(safety_check(&c, &t), FAULT_VBUS);
    t = ok; t.moving = true; t.usb_detached = true; t.hb_age_ms = 5000; CHECK_EQ(safety_check(&c, &t), FAULT_VBUS);
    t = ok; t.moving = false; t.usb_detached = true; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    CHECK(!strcmp(fault_name(FAULT_VBUS), "VBUS"));
    t = ok; t.moving = true; t.overdue = true; CHECK_EQ(safety_check(&c, &t), FAULT_OVERDUE);
    t = ok; t.moving = false; t.overdue = true; CHECK_EQ(safety_check(&c, &t), FAULT_NONE);
    CHECK(!strcmp(fault_name(FAULT_OVERDUE), "OVERDUE"));
    /* priority: e-stop first */
    t = ok; t.estop_open = true; t.force_mgf = 999999; t.lim_dn = true; CHECK_EQ(safety_check(&c, &t), FAULT_ESTOP);

    CHECK_EQ(enc_mismatch(0, 0), 0);
    CHECK_EQ(enc_mismatch(2000000 + 1000, 1000), 0);
    CHECK_EQ(enc_mismatch(-1000, 1999000), 0);
    CHECK_EQ(enc_mismatch(1999000, 1000), 2000);    /* across the wrap */
    CHECK_EQ(enc_mismatch(5000, 0), 5000);
    for (int f = 0; f < FAULT_COUNT; f++) CHECK(strcmp(fault_name((fault_t)f), "?") != 0);
    DONE();
}
