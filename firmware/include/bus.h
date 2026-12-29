/* Bus interfaces for the drivers (as5311.c, tmag5273.c, card.c): main.c implements them on the HAL,
 * the host tests on simulated devices. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    /* 7-bit address. nw > 0 and nr > 0: write then repeated start and read; nr == 0: write only;
     * nw == 0 and nr == 0: address probe (ACK).  false = NACK / bus error. */
    bool (*xfer)(void *ctx, uint8_t addr, const uint8_t *w, size_t nw, uint8_t *r, size_t nr);
    void *ctx;
} i2c_bus_t;

/* ---- bounded I2C (main.c drives I2C3 by register with these limits; host tests use the same numbers)
 * Every transfer has a deadline: i2c_budget_us() for its bytes at 400 kHz with margin for clock stretching.
 * A transfer that misses it is aborted (peripheral reset) and the bus is recovered (9 SCL pulses + STOP,
 * at most I2C_RECOVER_US).  So one transfer costs at most i2c_budget_us() + I2C_RECOVER_US, whatever the
 * bus does.  I2C_QUARANTINE_FAILS timeouts in a row take the bus out of service for I2C_QUARANTINE_MS:
 * a stuck bus then costs nothing per tick.  A NACK (absent device, EEPROM write cycle) is not a bus fault. */
typedef enum { I2C_OK = 0, I2C_NACK, I2C_TIMEOUT } i2c_result_t;

#define I2C_BYTE_US 30u              /* 9 bits at 400 kHz = 22.5 us, + margin */
#define I2C_FIXED_US 60u             /* start, stop, peripheral setup */
#define I2C_RECOVER_US 150u
#define I2C_QUARANTINE_FAILS 3
#define I2C_QUARANTINE_MS 500u

static inline uint32_t i2c_budget_us(size_t nw, size_t nr)
{
    size_t bytes = 1 + nw + (nr ? 1 + nr : 0);      /* address [+ data] [+ address again + data] */
    return I2C_FIXED_US + I2C_BYTE_US * (uint32_t)bytes;
}

typedef struct {
    uint8_t fails;              /* timeouts in a row */
    bool down;
    uint32_t down_since_ms;
    uint32_t timeouts, quarantines;
} i2c_health_t;

/* may a transfer start now? (false while quarantined) */
bool i2c_health_allow(i2c_health_t *h, uint32_t now_ms);
void i2c_health_report(i2c_health_t *h, uint32_t now_ms, i2c_result_t r);
