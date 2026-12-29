/* Simulated I2C bus for driver tests: a TMAG5273-like register file and a 24LC02 (8-byte pages
 * that wrap, NACK during the write cycle).  Implements i2c_bus_t. */
#pragma once
#include <string.h>
#include "bus.h"

typedef struct {
    uint8_t addr;
    uint8_t reg[256];
    uint8_t ptr;
    int kind;           /* 1 = TMAG register file, 2 = 24LC02 */
    int busy;           /* EEPROM: probes NACKed after a page write */
    int busy_after_write;
    int writes, page_writes;
    int fail_next;      /* force the next transfer to NACK */
    int fail_after;     /* 1 = NACK the next transfer, n = NACK the n-th transfer from now (0 = off) */
    int present;
} sim_dev_t;

typedef struct {
    sim_dev_t dev[4];
    int n;
    int xfers;
} sim_bus_t;

static inline sim_dev_t *sim_find(sim_bus_t *b, uint8_t addr)
{
    for (int i = 0; i < b->n; i++)
        if (b->dev[i].addr == addr && b->dev[i].present) return &b->dev[i];
    return 0;
}

static inline bool sim_xfer(void *ctx, uint8_t addr, const uint8_t *w, size_t nw, uint8_t *r, size_t nr)
{
    sim_bus_t *b = ctx;
    b->xfers++;
    sim_dev_t *d = sim_find(b, addr);
    if (!d) return false;
    if (d->fail_next) { d->fail_next--; return false; }
    if (d->fail_after && --d->fail_after == 0) return false;
    if (d->busy) { d->busy--; return false; }
    if (nw == 0 && nr == 0) return true;                 /* probe */
    if (nw) d->ptr = w[0];
    if (nw > 1) {
        if (d->kind == 2) {                              /* page write: wraps inside the 8-byte page */
            uint8_t base = (uint8_t)(d->ptr & ~7u), off = (uint8_t)(d->ptr & 7u);
            for (size_t i = 1; i < nw; i++) { d->reg[base | off] = w[i]; off = (uint8_t)((off + 1) & 7u); }
            d->busy = d->busy_after_write;
            d->page_writes++;
        } else {
            for (size_t i = 1; i < nw; i++) d->reg[(uint8_t)(d->ptr + i - 1)] = w[i];
        }
        d->writes++;
    }
    for (size_t i = 0; i < nr; i++) r[i] = d->reg[d->ptr++];
    return true;
}

static inline i2c_bus_t sim_bus(sim_bus_t *b) { return (i2c_bus_t){sim_xfer, b}; }

static inline sim_dev_t *sim_add(sim_bus_t *b, uint8_t addr, int kind)
{
    sim_dev_t *d = &b->dev[b->n++];
    memset(d, 0, sizeof *d);
    d->addr = addr;
    d->kind = kind;
    d->present = 1;
    if (kind == 2) { memset(d->reg, 0xFF, sizeof d->reg); d->busy_after_write = 3; }
    if (kind == 1) { d->reg[0x0E] = 0x49; d->reg[0x0F] = 0x54; d->reg[0x0D] = 0x01; }
    return d;
}
