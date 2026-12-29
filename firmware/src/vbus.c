#include "vbus.h"

vbus_event_t vbus_tick(vbus_t *v, bool level)
{
    if (level == v->present) {
        v->run = 0;
        return VBUS_NONE;
    }
    if (++v->run < (v->present ? VBUS_OFF_MS : VBUS_ON_MS)) return VBUS_NONE;
    v->run = 0;
    v->present = level;
    if (level) {
        v->attaches++;
        return VBUS_CONNECT;
    }
    v->detaches++;
    return VBUS_DISCONNECT;
}
