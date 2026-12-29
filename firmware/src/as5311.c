#include "as5311.h"
#include "board.h"

static int parity(uint32_t x)
{
    int p = 0;
    while (x) {
        p ^= 1;
        x &= x - 1;
    }
    return p;
}

as5311_t as5311_parse(uint32_t raw24)
{
    as5311_t r = {0};
    uint32_t f = (raw24 >> 5) & 0x3FFFFu;        /* 18 bits after the dummy bit: D11..D0 S4..S0 PAR */
    r.pos = (uint16_t)(f >> 6);
    r.status = (uint8_t)((f >> 1) & 0x1F);
    bool ocf = r.status & 0x10, cof = r.status & 0x08, lin = r.status & 0x04;
    bool inc = r.status & 0x02, dec = r.status & 0x01;
    r.nm = (int32_t)((int64_t)r.pos * ENC_POLE_NM / 4096);
    r.valid = ocf && !cof && parity(f) == 0;
    r.warn = r.valid && (lin || (inc && dec));   /* only a frame that passed parity / OCF / COF can warn */
    return r;
}

uint32_t as5311_frame(uint16_t pos, bool ocf, bool cof, bool lin, bool inc, bool dec, bool bad_parity)
{
    uint32_t f = ((uint32_t)(pos & 0xFFF) << 6) | ((uint32_t)ocf << 5) | ((uint32_t)cof << 4) | ((uint32_t)lin << 3) |
                 ((uint32_t)inc << 2) | ((uint32_t)dec << 1);
    f |= (uint32_t)(parity(f) ^ bad_parity);
    return (1u << 23) | (f << 5) | 0x1Fu;         /* dummy bit high, trailing bits high (DO idles high) */
}
