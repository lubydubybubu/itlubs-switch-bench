#include "lcell.h"

void lcell_capture(lcell_t *l, uint32_t cap_us, bool xfer_ok, bool overrun)
{
    if (overrun) l->missed++;
    l->err = !xfer_ok;
    if (!xfer_ok) {
        l->errors++;
        return;
    }
    l->have = true;
    l->last_us = cap_us;
}

uint32_t lcell_age(const lcell_t *l, uint32_t now_us)
{
    if (!l->have) return UINT32_MAX;
    return now_us - l->last_us;   /* capture happened before now was read: modulo 2^32 is exact */
}

bool lcell_poll(lcell_t *l, const lcell_hw_t *hw)
{
    bool fresh = false;
    bool overrun = false;
    if (hw->pending(&overrun)) {
        uint32_t t = hw->capture();
        uint8_t r[3] = {0, 0, 0};
        bool ok = hw->read(r);
        lcell_capture(l, t, ok, overrun);
        if (ok) {
            int32_t v = (int32_t)((uint32_t)r[0] << 16 | (uint32_t)r[1] << 8 | r[2]);
            if (v & 0x800000) v -= 0x1000000;
            l->raw = v;
            fresh = true;
        }
    }
    l->age_us = lcell_age(l, hw->now());   /* after the capture: never older than it */
    return fresh;
}
