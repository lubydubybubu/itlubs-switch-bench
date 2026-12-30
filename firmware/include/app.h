/* Bench state machine (pure C, host tested): commands, homing, touch-off, press cycles, holds,
 * safety, and the sample stream.  main.c feeds it sensor snapshots every 1 ms and calls
 * zaxis_tick() on app.z from the step tick. */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "proto.h"
#include "safety.h"
#include "zaxis.h"
#include "card.h"
#include "tmag5273.h"

#define FW_VERSION "0.1.0"

typedef enum { ST_IDLE, ST_HOMING, ST_ZEROING, ST_PRESSING, ST_MOVING, ST_FORCE, ST_FAULT } state_t;

typedef struct {
    uint32_t t_us;              /* TIM2 time of the 1 kHz tick (encoder latch, ADC start) */
    int32_t enc_nm;             /* A/B count x 1953.125 nm, extended to 32 bit */
    bool ssi_valid;
    int32_t ssi_nm;             /* in-pole absolute position */
    bool enc_warn;              /* AS5311 field out of range */
    uint16_t hall;              /* U1 ADC code (12 bit, oversampled) */
    bool lc_present;
    bool lc_new;                /* a DRDY arrived since the last tick */
    int32_t lc_raw;             /* ADS1220 code */
    uint32_t lc_t_us;           /* DRDY capture time */
    uint32_t lc_age_us;         /* age of the last good result (lcell_age, after the capture) */
    bool lc_err;                /* the last transfer failed (result discarded) */
    uint32_t lc_missed;         /* cumulative DRDYs lost to overcapture */
    bool u2_present, u2_new;    /* u2_present: found and configured (tmag_ok), results usable */
    bool u2_found;              /* answered with the TI ID (maybe not configured) */
    uint32_t u2_errors;         /* failed U2 transfers, total */
    bool u2_xyz;                /* the new U2 result has X, Y, Z (rest mode); false: Z only (press mode) */
    int32_t bx_nt, by_nt, bz_nt;/* bench axes (board.h transform applied), nT */
    uint32_t u2_t_us;           /* INT capture time */
    bool estop_open, lim_up, lim_dn;
    bool usb_detached;          /* PA9 VBUS_SENSE low (debounced in the TIM7 ISR, guard.c): the host is gone */
    bool overdue;               /* guard.c stopped the steps: the main loop fell > GUARD_LATE_MS behind */
} sensors_t;

/* card EEPROM requests: the app decides, main.c does the I2C and reports back (app_card_result) */
typedef enum { CARD_REQ_NONE = 0, CARD_REQ_READ, CARD_REQ_WRITE } card_req_t;

typedef struct app {
    zaxis_t z;
    safety_cfg_t cfg;
    state_t st;
    int phase;                  /* sub-state of homing / zeroing / pressing */
    fault_t fault;
    bool homed;
    bool armed;                 /* motion authorised: driver enabled, steps allowed */
    bool retreat;               /* load-cell fault back-off in progress (armed in FAULT) */
    int32_t home_enc_nm;        /* encoder value at z = 0 (upper limit) */
    int32_t start_enc_nm;       /* power-up encoder value (unhomed rule) */
    bool ssi_ref_valid;
    int32_t ssi_ref_ab, ssi_ref_ssi;
    /* Authorization state (one predicate, app.c authorize()):
     *   latched     faults that happened and were not cleared; STOP never clears them, only
     *               CLEAR does, after re-checking each one's condition.  Non-zero = ST_FAULT.
     *   zero_valid  the touch-off and tare can be trusted for PRESS.  Only a successful ZERO
     *               sets it; any fault, an unhealthy load cell (DRDY silence, SPI error, rail)
     *               even while idle, HOME, and the start of any ZERO clear it. */
    uint32_t latched;           /* 1 << fault_t */
    int32_t ovl_cap_mgf;        /* > 0: the active overload threshold below the 250 gf limit (FORCE:
                                 * F_limit + 20 gf).  Set when a FORCE run starts; part of the fault
                                 * state: it stays through a latched OVERLOAD, STOP and a refused CLEAR,
                                 * and only a successful CLEAR or a FORCE that ends without a fault
                                 * drops it.  CLEAR re-checks OVERLOAD against it. */
    /* force references captured when OVERLOAD latched (gain and both tares): CLEAR re-computes the
     * force from the raw code with these, so no later recalibration can hide the load.  (LCAL and
     * ZERO are refused while anything is latched anyway: authorize().) */
    bool ovl_ref_valid;
    int32_t ovl_ngf_per_code, ovl_tare, ovl_tare0;
    bool zero_valid;
    bool stub_known;            /* a stub height was measured in this homed frame (speed zone only) */
    int32_t stub_z_nm;          /* touch-off height, homed frame */
    int32_t lc_tare;
    bool lc_tare0_set;
    int32_t lc_tare0;           /* first unloaded tare: independent overload reference */
    int32_t lc_ngf_per_code;
    int32_t force_mgf;          /* against the current tare */
    int32_t force0_mgf;         /* against the first tare */
    uint32_t settle_ms;
    /* press */
    int32_t press_v, press_fstop_mgf, press_left, press_top_nm, press_n, press_done;
    bool press_failed;
    uint32_t press_drops0, press_missed0;
    /* force curve (FORCE): press to F_limit, release to the start; C lines at a fixed travel step
     * (and a force step on the steep parts), travel from the ZERO contact */
    int32_t fc_v, fc_limit_mgf, fc_step_nm, fc_top_nm;
    int32_t fc_last_x_nm, fc_last_mgf;  /* last emitted sample */
    bool fc_any;                        /* a sample was emitted in this direction */
    bool fc_failed;                     /* F_limit not reached within the depth */
    uint32_t fc_n;                      /* C lines emitted (lost ones included) */
    uint32_t drops;             /* output lines the transport refused */
    /* hold */
    uint32_t hold_left_ms;
    int64_t hold_sum[3];
    uint32_t hold_n;
    /* timing */
    uint32_t now_ms, move_t0_ms, move_limit_ms, hb_ms;
    bool stream;
    card_info_t card;           /* last read (card.valid) */
    card_status_t card_status;
    card_req_t card_req;        /* requested, not yet taken by main.c (app_card_take) */
    bool card_busy;             /* main.c is running the card job: the bench is reserved (no motion) */
    card_info_t card_new;       /* CARDSET image to write */
    sensors_t last;
    int (*out)(void *ctx, const char *line);   /* < 0: the line was dropped */
    void *out_ctx;
} app_t;

void app_init(app_t *a, const sensors_t *s, int (*out)(void *, const char *), void *ctx);
void app_line(app_t *a, const char *line);
void app_tick_1ms(app_t *a, const sensors_t *s);
/* true only while motion is authorised (main.c drives ~EN low); never at boot or in IDLE */
bool app_driver_on(const app_t *a);
const char *state_name(state_t s);
/* U2 mode the app wants now: Z-only during touch-off and presses, XYZ otherwise (DESIGN 3.3) */
tmag_mode_t app_u2_mode(const app_t *a);
/* main.c, each tick while disarmed: the card request to run now, or NONE.  Cancels it (ERR CARD /
 * CARDSET cancelled) if a fault latched, VBUS went away or something armed since it was queued.  A taken
 * request reserves the bench (authorize() refuses every motion command) until app_card_result(). */
card_req_t app_card_take(app_t *a);
/* main.c finished a card request (or the boot read): store it and report (CARD line) */
void app_card_result(app_t *a, card_req_t req, card_status_t st, const card_info_t *info);
