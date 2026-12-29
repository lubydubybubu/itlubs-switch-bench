#include "bus.h"

bool i2c_health_allow(i2c_health_t *h, uint32_t now_ms)
{
    if (h->down && now_ms - h->down_since_ms >= I2C_QUARANTINE_MS) {
        h->down = false;            /* one trial transfer; a timeout puts it straight back */
        h->fails = I2C_QUARANTINE_FAILS - 1;
    }
    return !h->down;
}

void i2c_health_report(i2c_health_t *h, uint32_t now_ms, i2c_result_t r)
{
    if (r != I2C_TIMEOUT) {
        h->fails = 0;
        return;
    }
    h->timeouts++;
    if (++h->fails >= I2C_QUARANTINE_FAILS && !h->down) {
        h->down = true;
        h->down_since_ms = now_ms;
        h->quarantines++;
    }
}
