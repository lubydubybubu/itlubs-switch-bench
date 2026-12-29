/* USB attach / detach from PA9 VBUS_SENSE (pure C, host tested).  The FS pull-up (DP) is enabled only
 * while VBUS is present: a device that pulls DP up without VBUS back-powers the host's D+ (USB 2.0
 * 7.1.5.1), which happens here whenever the bench runs from 12 V with the cable unplugged. */
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define VBUS_ON_MS  3   /* consecutive 1 ms samples high before the pull-up goes on */
#define VBUS_OFF_MS 2   /* consecutive samples low before it goes off (detach) */

typedef enum { VBUS_NONE = 0, VBUS_CONNECT, VBUS_DISCONNECT } vbus_event_t;

typedef struct {
    bool present;       /* debounced VBUS */
    uint8_t run;        /* consecutive samples disagreeing with 'present' */
    uint32_t attaches, detaches;
} vbus_t;

/* 1 kHz with the PA9 level; returns the pull-up action to take now. Starts detached. */
vbus_event_t vbus_tick(vbus_t *v, bool level);
