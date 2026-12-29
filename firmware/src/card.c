#include "card.h"
#include <string.h>

uint8_t card_crc8(const uint8_t *p, int n)
{
    uint8_t c = 0;
    while (n--) {
        c ^= *p++;
        for (int i = 0; i < 8; i++) c = (uint8_t)(c & 0x80 ? (c << 1) ^ 0x07 : c << 1);
    }
    return c;
}

static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static uint16_t get16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }

void card_encode(const card_info_t *c, uint8_t out[CARD_LEN])
{
    memset(out, 0, CARD_LEN);
    memcpy(out, "SBC1", 4);
    out[4] = 1;
    strncpy((char *)out + 5, c->sn, 8);
    strncpy((char *)out + 13, c->u1, 8);
    out[21] = (uint8_t)((c->u2 ? 1 : 0) | (c->u1_bottom ? 2 : 0));
    put16(out + 22, c->u1_sens_uv_mt);
    put16(out + 24, c->u1_zero);
    uint32_t g = (uint32_t)c->u2_gain_ppm;
    out[26] = (uint8_t)g; out[27] = (uint8_t)(g >> 8); out[28] = (uint8_t)(g >> 16); out[29] = (uint8_t)(g >> 24);
    put16(out + 30, c->die_um);
    out[39] = card_crc8(out, 39);
}

static void text(char *dst, const uint8_t *src)
{
    for (int i = 0; i < 8; i++) {
        char ch = (char)src[i];
        dst[i] = (ch >= 0x21 && ch <= 0x7E) ? ch : (ch == 0 ? 0 : '?');   /* printable, no spaces (key=value line) */
        if (!ch) break;
    }
    dst[8] = 0;
}

card_status_t card_decode(const uint8_t in[CARD_LEN], card_info_t *c)
{
    memset(c, 0, sizeof *c);
    bool blank = true;
    for (int i = 0; i < CARD_LEN; i++) blank = blank && in[i] == 0xFF;
    if (blank) return CARD_BLANK;
    if (memcmp(in, "SBC1", 4) != 0) return CARD_BAD_VERSION;
    if (card_crc8(in, 39) != in[39]) return CARD_BAD_CRC;
    if (in[4] != 1) return CARD_BAD_VERSION;
    text(c->sn, in + 5);
    text(c->u1, in + 13);
    c->u2 = in[21] & 1;
    c->u1_bottom = (in[21] & 2) != 0;
    c->u1_sens_uv_mt = get16(in + 22);
    c->u1_zero = get16(in + 24);
    c->u2_gain_ppm = (int32_t)((uint32_t)in[26] | (uint32_t)in[27] << 8 | (uint32_t)in[28] << 16 | (uint32_t)in[29] << 24);
    c->die_um = get16(in + 30);
    c->valid = true;
    return CARD_OK;
}

enum { P_PROBE, P_PAGE, P_POLL, P_READ };

void card_job_start(card_job_t *j, const card_info_t *w, int max_polls)
{
    memset(j, 0, sizeof *j);
    j->write = w != NULL;
    j->max_polls = max_polls;
    if (w) card_encode(w, j->img);
    j->phase = P_PROBE;
}

static bool finish(card_job_t *j, card_status_t st)
{
    j->st = st;
    j->done = true;
    return true;
}

bool card_job_step(card_job_t *j, const i2c_bus_t *bus, uint8_t addr)
{
    if (j->done) return true;
    switch (j->phase) {
    case P_PROBE:
        if (!bus->xfer(bus->ctx, addr, 0, 0, 0, 0)) return finish(j, CARD_ABSENT);
        j->phase = j->write ? P_PAGE : P_READ;
        return false;
    case P_PAGE: {
        uint8_t w[1 + CARD_PAGE];
        w[0] = (uint8_t)j->page;
        memcpy(w + 1, j->img + j->page, CARD_PAGE);
        if (!bus->xfer(bus->ctx, addr, w, sizeof w, 0, 0)) return finish(j, CARD_BUS);
        j->polls = 0;
        j->phase = P_POLL;
        return false;
    }
    case P_POLL:                                            /* NACK while the write cycle runs */
        if (!bus->xfer(bus->ctx, addr, 0, 0, 0, 0)) {
            if (++j->polls >= j->max_polls) return finish(j, CARD_BUS);
            return false;
        }
        j->page += CARD_PAGE;
        j->phase = j->page < CARD_LEN ? P_PAGE : P_READ;
        return false;
    default: {                                              /* P_READ */
        uint8_t b[CARD_LEN];
        uint8_t a0 = 0;
        if (!bus->xfer(bus->ctx, addr, &a0, 1, b, CARD_LEN)) return finish(j, CARD_BUS);
        card_status_t st = card_decode(b, &j->out);
        if (j->write && st == CARD_OK) {
            uint8_t img2[CARD_LEN];
            card_encode(&j->out, img2);
            if (memcmp(j->img, img2, CARD_LEN) != 0) st = CARD_BAD_CRC;
        }
        return finish(j, st);
    }
    }
}

static card_status_t run(card_job_t *j, const i2c_bus_t *bus, uint8_t addr)
{
    while (!card_job_step(j, bus, addr)) {
    }
    return j->st;
}

card_status_t card_read(const i2c_bus_t *bus, uint8_t addr, card_info_t *c)
{
    card_job_t j;
    card_job_start(&j, NULL, 0);
    card_status_t st = run(&j, bus, addr);
    *c = j.out;
    if (st != CARD_OK) memset(c, 0, sizeof *c);
    return st;
}

card_status_t card_write(const i2c_bus_t *bus, uint8_t addr, const card_info_t *c, int max_polls)
{
    card_job_t j;
    card_job_start(&j, c, max_polls);
    return run(&j, bus, addr);
}

const char *card_status_name(card_status_t s)
{
    static const char *const n[] = {"ok", "absent", "blank", "bad_crc", "bad_version", "bus"};
    return (unsigned)s <= CARD_BUS ? n[s] : "?";
}
