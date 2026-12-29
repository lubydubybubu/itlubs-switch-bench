/* TMAG5273A1 (card U2) on I2C3 (pure C over i2c_bus_t, host tested against a simulated register file).
 * Registers and bit fields from the public datasheet (SLYS045).  Modes (DESIGN 3.3):
 *   TMAG_PRESS  Z only, 4x average (~125 us per set, 1 kHz)   -> "B <t> <bz>" lines
 *   TMAG_REST   X, Y, Z, 8x average (~625 us per set, 250 Hz) -> "M <t> <bx> <by> <bz>" lines
 * Continuous conversion; INT pulses low at each result (RSLT_INT, INT_MODE 1, INT_STATE pulse) and
 * TIM2_CH4 captures it.  Range +-40 mT on all axes (A1: 40 mT / 32768 per code = 1220.7 nT). */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "bus.h"

#define TMAG_REG_DEVICE_CONFIG_1 0x00
#define TMAG_REG_DEVICE_CONFIG_2 0x01
#define TMAG_REG_SENSOR_CONFIG_1 0x02
#define TMAG_REG_SENSOR_CONFIG_2 0x03
#define TMAG_REG_T_CONFIG        0x07
#define TMAG_REG_INT_CONFIG_1    0x08
#define TMAG_REG_DEVICE_ID       0x0D
#define TMAG_REG_MANUF_ID_LSB    0x0E
#define TMAG_REG_MANUF_ID_MSB    0x0F
#define TMAG_REG_X_MSB           0x12
#define TMAG_REG_Z_MSB           0x16
#define TMAG_REG_CONV_STATUS     0x18

#define TMAG_NT_PER_CODE_X64 78125   /* 40 mT / 32768 = 1220.703125 nT (x64 to stay integer) */

typedef enum { TMAG_OFF = 0, TMAG_PRESS, TMAG_REST } tmag_mode_t;

typedef struct {
    i2c_bus_t bus;
    uint8_t addr;
    bool present;       /* answered with the TI manufacturer ID */
    bool configured;    /* the last tmag_set_mode() completed: the hardware is in `mode`.  Any failed write
                         * (or TMAG_READ_FAILS failed reads in a row) clears it and sets mode = TMAG_OFF:
                         * no result is used until a full reconfiguration succeeds */
    tmag_mode_t mode;
    uint32_t errors;    /* failed transfers, total */
    uint8_t read_fails; /* failed result reads in a row */
} tmag_t;

#define TMAG_READ_FAILS 3

/* usable results: found, configured, converting */
static inline bool tmag_ok(const tmag_t *t) { return t->present && t->configured && t->mode != TMAG_OFF; }

typedef struct {
    bool xyz;           /* false: only z is new (TMAG_PRESS) */
    int32_t x_nt, y_nt, z_nt;   /* sensor axes */
} tmag_sample_t;

/* probe (manufacturer ID 0x5449 "TI") and configure for 'mode'; false = absent or bus error */
bool tmag_init(tmag_t *t, const i2c_bus_t *bus, uint8_t addr, tmag_mode_t mode);
bool tmag_set_mode(tmag_t *t, tmag_mode_t mode);
/* read the result registers for the current mode (after an INT) */
bool tmag_read(tmag_t *t, tmag_sample_t *out);
/* centre-of-conversion offset of axis k (0 = X, 1 = Y, 2 = Z) before the INT edge, us (DESIGN 3.3) */
uint32_t tmag_axis_offset_us(tmag_mode_t mode, int axis);
