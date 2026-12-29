#include "sim.h"
#include "lcell.h"

/* ---------------------------------------------------------------- mocked TIM2 / SPI for lcell_poll */
static struct {
    uint32_t clock;          /* TIM2->CNT */
    int drdy;                /* CC1IF */
    int ovf;                 /* CC1OF */
    uint32_t ccr;            /* CCR1 */
    int spi_ok;
    uint8_t data[3];
    int capture_read;        /* CCR1 read in this poll */
    int now_before_capture;  /* the clock was read before CCR1 while a capture was pending */
    uint32_t drdy_at;        /* the DRDY edge lands this many us after the poll starts */
} hw;
static bool m_pending(bool *ovr)
{
    hw.clock += hw.drdy_at;  /* time passes inside the poll: the DRDY may land after the tick snapshot */
    if (!hw.drdy) return false;
    *ovr = hw.ovf;
    hw.ovf = 0;
    return true;
}
static uint32_t m_capture(void) { hw.capture_read = 1; hw.drdy = 0; return hw.ccr; }
static bool m_read(uint8_t r[3])
{
    hw.clock += 10;          /* SPI transfer time */
    r[0] = hw.data[0]; r[1] = hw.data[1]; r[2] = hw.data[2];
    return hw.spi_ok;
}
static uint32_t m_now(void)
{
    if (hw.drdy) hw.now_before_capture = 1;
    return hw.clock;
}
static const lcell_hw_t mock = {m_pending, m_capture, m_read, m_now};

static void poll_tests(void)
{
    lcell_t l = {0};
    /* tick snapshot at 1000; DRDY captured at 1005 while the main loop is busy; poll at 1000 */
    hw.clock = 1000;
    hw.drdy_at = 5;
    hw.drdy = 1; hw.ccr = 1005; hw.spi_ok = 1;
    hw.data[0] = 0xFF; hw.data[1] = 0xFF; hw.data[2] = 0xFE;   /* -2 */
    CHECK(lcell_poll(&l, &mock));
    CHECK(!hw.now_before_capture);
    CHECK_EQ(l.raw, -2);
    CHECK_EQ(l.age_us, 10);                 /* 1015 - 1005: never "snapshot - capture" */
    CHECK(l.age_us < 5000);
    CHECK(!l.err);

    /* no DRDY: the result ages against the live clock */
    hw.drdy_at = 0;
    hw.clock = 4000;
    CHECK(!lcell_poll(&l, &mock));
    CHECK_EQ(l.age_us, 2995);

    /* SPI failure: not fresh, raw kept, err set, error counted, still aging */
    hw.drdy = 1; hw.ccr = 4100; hw.spi_ok = 0; hw.clock = 4100;
    hw.data[0] = 0x12;
    CHECK(!lcell_poll(&l, &mock));
    CHECK(l.err);
    CHECK_EQ(l.errors, 1);
    CHECK_EQ(l.raw, -2);
    CHECK_EQ(l.age_us, 4110 - 1005);
    hw.clock = 6100;
    lcell_poll(&l, &mock);
    CHECK(l.age_us > 5000);                 /* the 5 ms DRDY rule sees the failure */

    /* recovery with an overcapture: counted as missed, fresh again; err clears */
    hw.drdy = 1; hw.ovf = 1; hw.ccr = 6200; hw.spi_ok = 1; hw.clock = 6200;
    hw.data[0] = 0x00; hw.data[1] = 0x01; hw.data[2] = 0x00;
    CHECK(lcell_poll(&l, &mock));
    CHECK_EQ(l.missed, 1);
    CHECK(!l.err);
    CHECK_EQ(l.raw, 256);
    CHECK_EQ(l.age_us, 10);

    /* wrap of TIM2 between capture and the clock read */
    hw.drdy = 1; hw.ccr = 0xFFFFFFFBu; hw.clock = 0xFFFFFFFBu;
    CHECK(lcell_poll(&l, &mock));
    CHECK_EQ(l.age_us, 10);
}

int main(void)
{
    poll_tests();
    lcell_t l = {0};
    CHECK_EQ(lcell_age(&l, 1000), UINT32_MAX);          /* no result yet: stale, not fresh */

    /* the review case: tick snapshot at 1000, DRDY captured at 1005, age read at 1010.  The old
     * snapshot - capture form gave 1000 - 1005 = 4294967291 us. */
    lcell_capture(&l, 1005, true, false);
    CHECK_EQ(lcell_age(&l, 1010), 5);
    CHECK_EQ(lcell_age(&l, 1005), 0);

    /* TIM2 wrap between capture and read */
    lcell_capture(&l, 0xFFFFFFF0u, true, false);
    CHECK_EQ(lcell_age(&l, 0x10), 0x20);

    /* a failed SPI transfer keeps the previous result (it ages) and is counted */
    lcell_capture(&l, 0x100, false, false);
    CHECK_EQ(l.errors, 1);
    CHECK_EQ(lcell_age(&l, 0x10 + 6000), 6000 + 0x20);   /* > 5 ms: the DRDY rule trips */

    /* an overcapture (CC1OF) means a DRDY was lost; the new one still counts */
    lcell_capture(&l, 20000, true, true);
    CHECK_EQ(l.missed, 1);
    CHECK_EQ(lcell_age(&l, 20300), 300);
    DONE();
}
