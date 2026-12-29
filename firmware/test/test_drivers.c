/* Drivers on simulated buses: AS5311 SSI frames, TMAG5273 configuration and results, card EEPROM
 * layout / CRC / page writes with ACK polling, VBUS debounce. */
#include "sim.h"
#include "i2c_sim.h"
#include "as5311.h"
#include "tmag5273.h"
#include "card.h"
#include "vbus.h"

static void test_as5311(void)
{
    as5311_t a = as5311_parse(as5311_frame(0, 1, 0, 0, 0, 0, 0));
    CHECK(a.valid && !a.warn);
    CHECK_EQ(a.pos, 0);
    a = as5311_parse(as5311_frame(4095, 1, 0, 0, 0, 0, 0));
    CHECK(a.valid);
    CHECK_EQ(a.pos, 4095);
    CHECK_EQ(a.nm, 1999511);                        /* 4095 x 2 mm / 4096 */
    a = as5311_parse(as5311_frame(2048, 1, 0, 0, 0, 0, 0));
    CHECK_EQ(a.nm, 1000000);
    CHECK(!as5311_parse(as5311_frame(1234, 1, 0, 0, 0, 0, 1)).valid);   /* parity */
    CHECK(!as5311_parse(as5311_frame(1234, 0, 0, 0, 0, 0, 0)).valid);   /* offset compensation not done */
    CHECK(!as5311_parse(as5311_frame(1234, 1, 1, 0, 0, 0, 0)).valid);   /* cordic overflow */
    CHECK(as5311_parse(as5311_frame(1234, 1, 0, 1, 0, 0, 0)).warn);     /* linearity alarm */
    CHECK(as5311_parse(as5311_frame(1234, 1, 0, 0, 1, 1, 0)).warn);     /* field out of range */
    CHECK(!as5311_parse(as5311_frame(1234, 1, 0, 0, 1, 0, 0)).warn);    /* moving away: still ok */
    CHECK(!as5311_parse(0xFFFFFF).valid);           /* DO stuck high (no head): parity / COF fail */
    CHECK(!as5311_parse(0xFFFFFF).warn);            /* ... and no spurious field warning */
    CHECK(!as5311_parse(0x000000).valid);           /* DO stuck low: OCF clear */
    /* every single-bit flip in the frame is caught by parity or the status bits */
    uint32_t good = as5311_frame(1500, 1, 0, 0, 0, 0, 0);
    for (int bit = 5; bit < 23; bit++) {
        as5311_t f = as5311_parse(good ^ (1u << bit));
        CHECK(!f.valid || f.warn);
    }
}

static void test_tmag(void)
{
    sim_bus_t sb = {0};
    i2c_bus_t bus = sim_bus(&sb);
    tmag_t t;
    /* absent */
    CHECK(!tmag_init(&t, &bus, 0x35, TMAG_REST));
    CHECK(!t.present);
    /* wrong device at the address */
    sim_dev_t *d = sim_add(&sb, 0x35, 1);
    d->reg[0x0E] = 0x12;
    CHECK(!tmag_init(&t, &bus, 0x35, TMAG_REST));
    d->reg[0x0E] = 0x49;
    /* rest: X Y Z, 8x, +-40 mT, continuous, INT pulse on result */
    CHECK(tmag_init(&t, &bus, 0x35, TMAG_REST));
    CHECK(t.present && t.mode == TMAG_REST);
    CHECK_EQ(d->reg[TMAG_REG_DEVICE_CONFIG_1], 3 << 2);
    CHECK_EQ(d->reg[TMAG_REG_SENSOR_CONFIG_1], 7 << 4);
    CHECK_EQ(d->reg[TMAG_REG_SENSOR_CONFIG_2], 0);
    CHECK_EQ(d->reg[TMAG_REG_INT_CONFIG_1], 0xA4);
    CHECK_EQ(d->reg[TMAG_REG_DEVICE_CONFIG_2], 2);
    /* results: +1 code, -32768 codes (full scale), 5.4 mT */
    d->reg[0x12] = 0x00; d->reg[0x13] = 0x01;
    d->reg[0x14] = 0x80; d->reg[0x15] = 0x00;
    int16_t z = (int16_t)(5400000LL * 64 / 78125);  /* 4423 codes */
    d->reg[0x16] = (uint8_t)((uint16_t)z >> 8); d->reg[0x17] = (uint8_t)z;
    tmag_sample_t s;
    CHECK(tmag_read(&t, &s));
    CHECK(s.xyz);
    CHECK_EQ(s.x_nt, 1220);
    CHECK_EQ(s.y_nt, -40000000);
    CHECK_NEAR(s.z_nt, 5400000, 1300);
    /* press: Z only, 4x; only the Z registers are read */
    CHECK(tmag_set_mode(&t, TMAG_PRESS));
    CHECK_EQ(d->reg[TMAG_REG_DEVICE_CONFIG_1], 2 << 2);
    CHECK_EQ(d->reg[TMAG_REG_SENSOR_CONFIG_1], 4 << 4);
    d->reg[0x12] = 0x7F;                            /* X garbage must not matter */
    CHECK(tmag_read(&t, &s));
    CHECK(!s.xyz);
    CHECK_NEAR(s.z_nt, 5400000, 1300);
    /* one failed read: counted, configuration kept; TMAG_READ_FAILS in a row: unconfigured */
    d->fail_next = 1;
    CHECK(!tmag_read(&t, &s));
    CHECK_EQ(t.errors, 1);
    CHECK(tmag_ok(&t));
    CHECK(tmag_read(&t, &s));
    d->fail_next = TMAG_READ_FAILS;
    for (int i = 0; i < TMAG_READ_FAILS; i++) CHECK(!tmag_read(&t, &s));
    CHECK(!tmag_ok(&t) && t.present && !t.configured && t.mode == TMAG_OFF);
    d->fail_next = 0;
    CHECK(!tmag_read(&t, &s));                      /* refused until reconfigured */
    CHECK(tmag_set_mode(&t, TMAG_PRESS));
    CHECK(tmag_read(&t, &s));
    /* a NACK at each of the 7 configuration writes: never reported configured, no result used,
     * the old mode is not kept (the chip may sit in standby), and a full retry recovers */
    for (int k = 0; k < 7; k++) {
        CHECK(tmag_set_mode(&t, TMAG_PRESS));
        int before = d->writes;
        sb.xfers = 0;
        d->fail_next = 0;
        /* let k writes through, then NACK one */
        d->fail_after = k + 1;
        CHECK(!tmag_set_mode(&t, TMAG_REST));
        CHECK_EQ(d->writes - before, k);
        CHECK(!t.configured && t.mode == TMAG_OFF && !tmag_ok(&t));
        CHECK(!tmag_read(&t, &s));
        CHECK(tmag_set_mode(&t, TMAG_REST));
        CHECK(tmag_ok(&t) && t.mode == TMAG_REST);
    }
    /* init: ID read but configuration NACKed -> present, not configured, returns false */
    d->fail_after = 2;
    CHECK(!tmag_init(&t, &bus, 0x35, TMAG_REST));
    CHECK(t.present && !t.configured && !tmag_ok(&t));
    CHECK(tmag_set_mode(&t, TMAG_REST));
    CHECK(tmag_set_mode(&t, TMAG_OFF));
    CHECK_EQ(d->reg[TMAG_REG_DEVICE_CONFIG_2], 0);
    CHECK(!tmag_read(&t, &s));
    /* conversion-centre offsets (DESIGN 3.3) */
    CHECK_EQ(tmag_axis_offset_us(TMAG_REST, 0), 500);
    CHECK_EQ(tmag_axis_offset_us(TMAG_REST, 1), 300);
    CHECK_EQ(tmag_axis_offset_us(TMAG_REST, 2), 100);
    CHECK_EQ(tmag_axis_offset_us(TMAG_PRESS, 2), 50);
}

static void test_card(void)
{
    card_info_t c = {0}, r;
    strcpy(c.sn, "SB000042");
    strcpy(c.u1, "MT9102ET");
    c.u2 = true;
    c.u1_sens_uv_mt = 16000;
    c.u1_zero = 2048;
    c.u2_gain_ppm = -1234;
    c.die_um = 1330;
    uint8_t img[CARD_LEN];
    card_encode(&c, img);
    CHECK(card_decode(img, &r) == CARD_OK);
    CHECK(r.valid && !strcmp(r.sn, "SB000042") && !strcmp(r.u1, "MT9102ET") && r.u2 && !r.u1_bottom);
    CHECK_EQ(r.u1_sens_uv_mt, 16000);
    CHECK_EQ(r.u2_gain_ppm, -1234);
    CHECK_EQ(r.die_um, 1330);
    img[7] ^= 1;
    CHECK(card_decode(img, &r) == CARD_BAD_CRC && !r.valid);
    memset(img, 0xFF, sizeof img);
    CHECK(card_decode(img, &r) == CARD_BLANK);
    /* a space or control character in a text field is replaced (the CARD line is key=value) */
    strcpy(c.sn, "SB 01\x01");
    card_encode(&c, img);
    CHECK(card_decode(img, &r) == CARD_OK);
    CHECK(!strcmp(r.sn, "SB?01?"));
    strcpy(c.sn, "SB000042");

    sim_bus_t sb = {0};
    i2c_bus_t bus = sim_bus(&sb);
    CHECK(card_read(&bus, 0x50, &r) == CARD_ABSENT);
    sim_dev_t *e = sim_add(&sb, 0x50, 2);
    CHECK(card_read(&bus, 0x50, &r) == CARD_BLANK);
    /* incremental: exactly one transfer per step (probe, 5 x (page + polls), read back) */
    {
        card_job_t j;
        card_job_start(&j, &c, 10);
        int steps = 0, x0 = sb.xfers;
        while (!card_job_step(&j, &bus, 0x50)) {
            steps++;
            CHECK_EQ(sb.xfers - x0, steps);
        }
        CHECK(j.st == CARD_OK && !strcmp(j.out.sn, c.sn));
        CHECK_EQ(sb.xfers - x0, 1 + 5 * (1 + 4) + 1);    /* busy_after_write 3: 3 NACKed polls + 1 ACK */
    }
    e->page_writes = 0;
    CHECK(card_write(&bus, 0x50, &c, 10) == CARD_OK);
    CHECK_EQ(e->page_writes, 5);                    /* 40 bytes in 8-byte pages, each polled */
    CHECK(card_read(&bus, 0x50, &r) == CARD_OK);
    CHECK(!strcmp(r.sn, "SB000042") && r.u2 && r.die_um == 1330);
    /* a write cycle longer than the poll budget is a bus error, not a silent success */
    e->busy_after_write = 50;
    CHECK(card_write(&bus, 0x50, &c, 10) == CARD_BUS);
    e->busy = 0;
    e->busy_after_write = 3;
    /* read error */
    e->fail_next = 0;
    e->busy = 1;                                    /* probe NACK = absent (mid write cycle) */
    CHECK(card_read(&bus, 0x50, &r) == CARD_ABSENT);
    CHECK(!strcmp(card_status_name(CARD_BAD_CRC), "bad_crc"));
}

static void test_vbus(void)
{
    vbus_t v = {0};
    CHECK(!v.present);
    CHECK(vbus_tick(&v, true) == VBUS_NONE);
    CHECK(vbus_tick(&v, true) == VBUS_NONE);
    CHECK(vbus_tick(&v, true) == VBUS_CONNECT);     /* 3 ms high */
    CHECK(v.present);
    CHECK(vbus_tick(&v, true) == VBUS_NONE);
    CHECK(vbus_tick(&v, false) == VBUS_NONE);       /* 1 ms glitch: ignored */
    CHECK(vbus_tick(&v, true) == VBUS_NONE);
    CHECK(vbus_tick(&v, false) == VBUS_NONE);
    CHECK(vbus_tick(&v, false) == VBUS_DISCONNECT); /* 2 ms low */
    CHECK(!v.present);
    CHECK(vbus_tick(&v, true) == VBUS_NONE);        /* bounce on re-plug */
    CHECK(vbus_tick(&v, false) == VBUS_NONE);
    for (int i = 0; i < 2; i++) CHECK(vbus_tick(&v, true) == VBUS_NONE);
    CHECK(vbus_tick(&v, true) == VBUS_CONNECT);
    CHECK_EQ(v.attaches, 2);
    CHECK_EQ(v.detaches, 1);
}

int main(void)
{
    test_as5311();
    test_tmag();
    test_card();
    test_vbus();
    DONE();
}
