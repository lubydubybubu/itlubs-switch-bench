#include "tmag5273.h"

static bool wr(tmag_t *t, uint8_t reg, uint8_t v)
{
    uint8_t b[2] = {reg, v};
    if (t->bus.xfer(t->bus.ctx, t->addr, b, 2, 0, 0)) return true;
    t->errors++;
    return false;
}

static bool rd(tmag_t *t, uint8_t reg, uint8_t *r, int n)
{
    if (t->bus.xfer(t->bus.ctx, t->addr, &reg, 1, r, (size_t)n)) return true;
    t->errors++;
    return false;
}

/* register values per mode */
#define CONV_AVG(n) ((uint8_t)((n) << 2))          /* DEVICE_CONFIG_1 b4:2: 2 = 4x, 3 = 8x */
#define MAG_CH(n)   ((uint8_t)((n) << 4))          /* SENSOR_CONFIG_1 b7:4: 4 = Z, 7 = X Y Z */
#define OP_CONTINUOUS 0x02                         /* DEVICE_CONFIG_2 b1:0 */
#define INT_RSLT_PULSE ((uint8_t)(0x80 | 0x20 | (1u << 2)))   /* RSLT_INT, INT_STATE pulse, INT_MODE 1 */

static void unconfigured(tmag_t *t)
{
    t->configured = false;
    t->mode = TMAG_OFF;     /* unknown hardware state: possibly standby half-way through a reconfiguration */
}

bool tmag_set_mode(tmag_t *t, tmag_mode_t mode)
{
    if (!t->present) return false;
    t->read_fails = 0;
    bool ok = wr(t, TMAG_REG_DEVICE_CONFIG_2, 0x00);          /* standby while reconfiguring */
    if (ok && mode != TMAG_OFF) {
        ok = ok && wr(t, TMAG_REG_DEVICE_CONFIG_1, CONV_AVG(mode == TMAG_PRESS ? 2 : 3));
        ok = ok && wr(t, TMAG_REG_SENSOR_CONFIG_1, MAG_CH(mode == TMAG_PRESS ? 4 : 7));
        ok = ok && wr(t, TMAG_REG_SENSOR_CONFIG_2, 0x00);     /* +-40 mT X/Y and Z, no angle */
        ok = ok && wr(t, TMAG_REG_T_CONFIG, 0x00);            /* no temperature channel */
        ok = ok && wr(t, TMAG_REG_INT_CONFIG_1, INT_RSLT_PULSE);
        ok = ok && wr(t, TMAG_REG_DEVICE_CONFIG_2, OP_CONTINUOUS);
    }
    if (!ok) {
        unconfigured(t);
        return false;
    }
    t->mode = mode;
    t->configured = true;
    return true;
}

bool tmag_init(tmag_t *t, const i2c_bus_t *bus, uint8_t addr, tmag_mode_t mode)
{
    t->bus = *bus;
    t->addr = addr;
    t->present = false;
    unconfigured(t);
    t->errors = 0;
    t->read_fails = 0;
    uint8_t id[2];
    if (!rd(t, TMAG_REG_MANUF_ID_LSB, id, 2)) return false;
    if (id[0] != 0x49 || id[1] != 0x54) return false;         /* "IT" little end first: 0x5449 */
    t->present = true;
    return tmag_set_mode(t, mode);
}

static int32_t nt(uint8_t msb, uint8_t lsb)
{
    int16_t c = (int16_t)((uint16_t)msb << 8 | lsb);
    return (int32_t)((int64_t)c * TMAG_NT_PER_CODE_X64 / 64);
}

static bool read_failed(tmag_t *t)
{
    if (++t->read_fails >= TMAG_READ_FAILS) unconfigured(t);   /* reconfigure before trusting it again */
    return false;
}

bool tmag_read(tmag_t *t, tmag_sample_t *out)
{
    uint8_t r[6];
    if (!tmag_ok(t)) return false;
    if (t->mode == TMAG_PRESS) {
        if (!rd(t, TMAG_REG_Z_MSB, r, 2)) return read_failed(t);
        t->read_fails = 0;
        out->xyz = false;
        out->z_nt = nt(r[0], r[1]);
        return true;
    }
    if (!rd(t, TMAG_REG_X_MSB, r, 6)) return read_failed(t);
    t->read_fails = 0;
    out->xyz = true;
    out->x_nt = nt(r[0], r[1]);
    out->y_nt = nt(r[2], r[3]);
    out->z_nt = nt(r[4], r[5]);
    return true;
}

uint32_t tmag_axis_offset_us(tmag_mode_t mode, int axis)
{
    /* per-axis conversion 25 us x average; axis k of n is centred (n - k - 0.5) conversions before INT */
    if (mode == TMAG_PRESS) return 50;                        /* Z only, 4x: 100 us / 2 */
    int n = 3;
    uint32_t conv = 25u * 8u;
    return (uint32_t)((2 * (n - axis) - 1) * conv / 2);       /* X 500, Y 300, Z 100 */
}
