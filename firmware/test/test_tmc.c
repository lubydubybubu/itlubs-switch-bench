#include "sim.h"
#include "tmc2209.h"

/* independent reference: the TMC CRC is CRC-8/0x07 over each byte fed LSB first, i.e. the
 * ordinary MSB-first CRC-8 over bit-reversed bytes */
static uint8_t rev8(uint8_t b) { uint8_t r = 0; for (int i = 0; i < 8; i++) if (b & (1u << i)) r |= (uint8_t)(0x80u >> i); return r; }
static uint8_t crc8_msb(const uint8_t *d, int n)
{
    uint8_t c = 0;
    for (int i = 0; i < n; i++) {
        c ^= rev8(d[i]);
        for (int j = 0; j < 8; j++) c = (c & 0x80) ? (uint8_t)((c << 1) ^ 0x07) : (uint8_t)(c << 1);
    }
    return c;
}

int main(void)
{
    uint8_t d[8];
    tmc_write_datagram(d, 0, TMC_REG_CHOPCONF, 0x14000053u);
    CHECK_EQ(d[0], 0x05); CHECK_EQ(d[1], 0); CHECK_EQ(d[2], 0xEC);
    CHECK_EQ(d[3], 0x14); CHECK_EQ(d[4], 0x00); CHECK_EQ(d[5], 0x00); CHECK_EQ(d[6], 0x53);
    CHECK_EQ(d[7], crc8_msb(d, 7));
    uint32_t x = 1;
    for (int i = 0; i < 1000; i++) {
        x = x * 1103515245u + 12345u;
        tmc_write_datagram(d, (uint8_t)(i & 3), (uint8_t)(x & 0x7F), x);
        CHECK_EQ(d[7], crc8_msb(d, 7));
    }
    DONE();
}
