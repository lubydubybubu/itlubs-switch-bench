/* Sensor card ID / calibration EEPROM (24LC02, I2C 0x50; pure C over i2c_bus_t, host tested).
 * Layout v1, 40 bytes at address 0 (5 pages of 8):
 *   0  "SBC1"           4  layout version (1)
 *   5  serial, 8 ASCII  13 U1 part, 8 ASCII (NUL padded)
 *   21 flags: b0 U2 fitted, b1 U1 on the bottom side
 *   22 U1 sensitivity, uV/mT (u16 LE)   24 U1 zero, ADC code (u16 LE)
 *   26 U2 gain, ppm (i32 LE, 1000000 = 1.0)   30 effective U1 die height, um (u16 LE)
 *   32..38 reserved (0)   39 CRC-8 (poly 0x07, init 0) over bytes 0..38 */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "bus.h"

#define CARD_LEN 40
#define CARD_PAGE 8

typedef struct {
    bool valid;
    char sn[9];
    char u1[9];
    bool u2;            /* U2 fitted per the EEPROM */
    bool u1_bottom;
    uint16_t u1_sens_uv_mt, u1_zero;
    int32_t u2_gain_ppm;
    uint16_t die_um;
} card_info_t;

typedef enum { CARD_OK = 0, CARD_ABSENT, CARD_BLANK, CARD_BAD_CRC, CARD_BAD_VERSION, CARD_BUS } card_status_t;

uint8_t card_crc8(const uint8_t *p, int n);
void card_encode(const card_info_t *c, uint8_t out[CARD_LEN]);
card_status_t card_decode(const uint8_t in[CARD_LEN], card_info_t *c);
/* Incremental card access: one I2C transfer per card_job_step(), so the main loop runs one bounded
 * transfer per 1 kHz tick instead of blocking for a whole read or a 5-page write (~30 ms). */
typedef struct {
    bool write;
    bool done;
    int phase, page, polls, max_polls;
    uint8_t img[CARD_LEN];
    card_info_t out;            /* read (or read back) */
    card_status_t st;
} card_job_t;

void card_job_start(card_job_t *j, const card_info_t *w /* NULL: read */, int max_polls);
/* one transfer; true once finished (j->st, j->out) */
bool card_job_step(card_job_t *j, const i2c_bus_t *bus, uint8_t addr);

/* whole read / write in one call (tests, tools): loops card_job_step() */
card_status_t card_read(const i2c_bus_t *bus, uint8_t addr, card_info_t *c);
/* page writes with ACK polling (max_polls address probes per page, ~5 ms write cycle), then read back */
card_status_t card_write(const i2c_bus_t *bus, uint8_t addr, const card_info_t *c, int max_polls);
const char *card_status_name(card_status_t s);
