/* Real-time motion guard, run in the TIM7 1 kHz interrupt (pure C, host tested in test_guard.c).
 *
 * Everything in app_tick_1ms() (limits, overload, heartbeat, ...) runs in the main loop, which also does
 * the card-bus I2C.  The step tick (TIM6) does not wait for it.  This guard makes the main loop's
 * timeliness itself a hardware-enforced interlock:
 *   - VBUS (PA9) is debounced here, not in the main loop: VBUS_OFF_MS consecutive low samples set
 *     GUARD_DETACH, so a detach stops the steps within VBUS_OFF_MS ms (+ one 20 us step tick) whatever the
 *     main loop is doing (a stuck I2C transfer included).
 *   - if the main loop has not finished a supervision tick (guard_served) for more than GUARD_LATE_MS
 *     ticks, GUARD_LATE is set: overdue supervision stops the steps as well.
 * While any reason is set the step tick makes no steps and main.c holds ~EN high (driver off).  The app
 * sees the reasons as sensors (usb_detached, overdue) and faults if it was moving (FAULT VBUS / OVERDUE);
 * guard_release() clears a reason only once the app is disarmed and the cause is gone. */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "vbus.h"

#define GUARD_LATE_MS 4          /* supervision ticks the main loop may fall behind */
/* PA9 low -> steps stopped: VBUS_OFF_MS samples at 1 kHz (the first within 1 ms) + one 20 us step tick */
#define GUARD_DETACH_BOUND_US (VBUS_OFF_MS * 1000u + 20u)

enum { GUARD_DETACH = 1, GUARD_LATE = 2 };
enum { GUARD_EV_CONNECT = 1, GUARD_EV_DISCONNECT = 2 };

typedef struct {
    vbus_t vb;
    volatile uint32_t tick;      /* ISR ticks */
    volatile uint32_t served;    /* tick of the last finished supervision (main loop) */
    volatile uint8_t inhibit;    /* GUARD_* reasons; no steps while non-zero */
    volatile uint8_t events;     /* GUARD_EV_* for the main loop (USB start / stop) */
    uint32_t late_events, detach_stops;
} guard_t;

/* TIM7 ISR, 1 kHz, with the PA9 level.  Returns true when steps must not be made. */
bool guard_isr_tick(guard_t *g, bool vbus_level);
/* main loop, after app_tick_1ms() of the newest tick */
void guard_served(guard_t *g);
/* main loop: take the pending USB events (main loop only; the ISR only sets bits) */
uint8_t guard_take_events(guard_t *g);
/* main loop: clear the reasons whose cause is gone, but only while the app is disarmed */
void guard_release(guard_t *g, bool armed);
static inline bool guard_steps_ok(const guard_t *g) { return g->inhibit == 0; }
