/* Card bus (I2C3) scheduler: U2 TMAG5273 and the ID EEPROM (pure C, host tested in test_guard.c).
 *
 * main.c calls cbus_tick() once per 1 kHz tick.  Each call does at most one piece of bounded bus work:
 *   1. a U2 (re)configuration when the wanted mode differs or the last one failed (<= 7 writes; after a
 *      failure only every CBUS_U2_RETRY_MS), else
 *   2. a U2 result read when an INT was captured (2 or 6 bytes), else
 *   3. one card-job transfer (probe, page write, ACK poll or the 40-byte read), only while disarmed.
 * Every transfer goes through the bounded raw driver and i2c_health (bus.h): a stuck bus costs at most
 * CBUS_TICK_MAX_US in one tick and nothing once quarantined, so the main loop keeps its 1 kHz supervision
 * (and guard.c stops the steps anyway if it does not). */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "bus.h"
#include "card.h"
#include "tmag5273.h"

#define CBUS_U2_RETRY_MS 100
#define CBUS_POLLS 12                 /* EEPROM ACK polls per page, one per tick (24LC02 write cycle <= 5 ms) */
/* worst case of one cbus_tick(): a U2 init (ID read + 7 writes) all at their deadlines, plus one recovery */
#define CBUS_TICK_MAX_US (i2c_budget_us(1, 2) + 7u * i2c_budget_us(2, 0) + I2C_RECOVER_US)

typedef struct {
    i2c_result_t (*xfer)(void *ctx, uint8_t addr, const uint8_t *w, size_t nw, uint8_t *r, size_t nr);
    void *ctx;
} i2c_raw_t;

typedef enum { CBUS_JOB_NONE = 0, CBUS_JOB_READ, CBUS_JOB_WRITE } cbus_job_kind_t;

typedef struct {
    i2c_raw_t raw;
    i2c_health_t health;
    uint32_t now_ms;
    i2c_bus_t bus;              /* health-gated view of raw, for the drivers */
    tmag_t tmag;
    uint8_t u2_addr, card_addr;
    uint32_t u2_fail_ms;        /* time of the last failed (re)configuration */
    bool u2_failed;
    cbus_job_kind_t job_kind;
    bool job_u2_probe;          /* a READ job re-probes U2 first (the card may have been swapped) */
    card_job_t job;
} cbus_t;

typedef struct {
    bool u2_new;
    tmag_sample_t u2;
    bool job_done;
    cbus_job_kind_t job_kind;
    card_status_t job_st;
    card_info_t job_info;
} cbus_out_t;

void cbus_init(cbus_t *c, i2c_raw_t raw, uint8_t u2_addr, uint8_t card_addr);
void cbus_start_job(cbus_t *c, cbus_job_kind_t kind, const card_info_t *w);
static inline bool cbus_job_busy(const cbus_t *c) { return c->job_kind != CBUS_JOB_NONE; }
void cbus_tick(cbus_t *c, uint32_t now_ms, bool armed, tmag_mode_t want, bool int_pending, cbus_out_t *o);
