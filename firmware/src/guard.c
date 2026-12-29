#include "guard.h"

bool guard_isr_tick(guard_t *g, bool vbus_level)
{
    g->tick++;
    vbus_event_t ev = vbus_tick(&g->vb, vbus_level);
    if (ev == VBUS_CONNECT) g->events |= GUARD_EV_CONNECT;
    if (ev == VBUS_DISCONNECT) g->events |= GUARD_EV_DISCONNECT;
    if (!g->vb.present && !(g->inhibit & GUARD_DETACH)) {
        g->inhibit |= GUARD_DETACH;
        g->detach_stops++;
    }
    if (g->tick - g->served > GUARD_LATE_MS && !(g->inhibit & GUARD_LATE)) {
        g->inhibit |= GUARD_LATE;
        g->late_events++;
    }
    return g->inhibit != 0;
}

void guard_served(guard_t *g) { g->served = g->tick; }

uint8_t guard_take_events(guard_t *g)
{
    uint8_t e = g->events;       /* main.c calls this with TIM7 masked: no bit can be lost in between */
    g->events = 0;
    return e;
}

void guard_release(guard_t *g, bool armed)
{
    if (armed) return;
    uint8_t clr = 0;
    if (g->vb.present) clr |= GUARD_DETACH;
    if (g->tick - g->served <= GUARD_LATE_MS) clr |= GUARD_LATE;
    g->inhibit &= (uint8_t)~clr;     /* main.c calls this with TIM7 masked */
}
