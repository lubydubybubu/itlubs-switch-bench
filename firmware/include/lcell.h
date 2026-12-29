/* ADS1220 sample bookkeeping (pure C, host tested): capture time of the last good result, age
 * against the time base read AFTER the capture (never the earlier 1 kHz snapshot), transfer
 * errors and missed DRDYs (TIM2 CC1 overcapture).  lcell_poll() is the whole per-tick polling
 * sequence; main.c only supplies the register / SPI accessors, so the order (capture, transfer,
 * then the clock read for the age) and the failure handling are covered by test_lcell. */
#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool have;          /* a good result has arrived */
    uint32_t last_us;   /* TIM2 capture time of the last good result */
    uint32_t errors;    /* SPI transfers that failed (result discarded) */
    uint32_t missed;    /* DRDYs lost to overcapture */
    bool err;           /* the last transfer failed */
    int32_t raw;        /* last good 24-bit result, sign extended */
    uint32_t age_us;    /* set by lcell_poll: age at the clock read after the poll */
} lcell_t;

typedef struct {
    /* a DRDY capture is pending (CC1IF); *overrun = CC1OF was set (and is cleared here) */
    bool (*pending)(bool *overrun);
    uint32_t (*capture)(void);          /* capture time (reading it clears CC1IF) */
    bool (*read)(uint8_t r[3]);         /* 24-bit SPI read; false = transfer failed */
    uint32_t (*now)(void);              /* free-running TIM2 */
} lcell_hw_t;

/* A DRDY capture was serviced: xfer_ok = the 24-bit read completed; overrun = CC1OF was set. */
void lcell_capture(lcell_t *l, uint32_t cap_us, bool xfer_ok, bool overrun);
/* Age of the last good result at now_us (read after any capture): wrap-safe, UINT32_MAX if none. */
uint32_t lcell_age(const lcell_t *l, uint32_t now_us);
/* Service a pending DRDY (if any), then read the clock and set age_us. Returns true on a new
 * good result. */
bool lcell_poll(lcell_t *l, const lcell_hw_t *hw);
