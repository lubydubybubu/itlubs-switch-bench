/* Z axis: trapezoidal motion profile, step generation and encoder closed loop (pure C, host tested).
 *
 * Positions are in the encoder frame, in nm (AS5311 counts x 1953.125 nm); the step count is only a
 * means to move.  zaxis_tick() runs at a fixed rate (the step tick, ZAXIS_TICK_US) and returns the
 * step to emit; zaxis_encoder() runs at 1 kHz with the latched encoder position and trims the
 * step target so the encoder follows the profile (DESIGN 3.1: the recorded position is always the
 * encoder, steps are speed control only). */
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define ZAXIS_TICK_US 20            /* 50 kHz step tick: up to 50 k usteps/s = 15.6 mm/s */
#define ZAXIS_CORR_MAX_NM 1000000   /* closed-loop trim limit (lead error over the 25 mm travel) */
#define ZAXIS_FOLLOW_MAX_NM 100000  /* |profile - encoder| above this = following error */

typedef struct {
    int64_t pos_pm;      /* profile position (encoder frame), pm */
    int64_t v_pmps;      /* profile velocity, pm/s (signed) */
    int64_t target_pm;
    int64_t vmax_pmps;   /* > 0 */
    int64_t acc_pmps2;   /* > 0 */
    int64_t corr_pm;     /* closed-loop trim added to the step target */
    int64_t step_pm;     /* position the issued steps stand for */
    int32_t steps;       /* issued usteps (signed) */
    int32_t follow_nm;   /* last profile - encoder */
    bool moving;
    bool enabled;        /* steps are emitted only while enabled (app arms / disarms) */
} zaxis_t;

void zaxis_init(zaxis_t *z, int32_t enc_nm, int32_t acc_nmps2);
/* Move to target_nm at up to v_nmps (> 0). Replaces any move in progress (smoothly). */
void zaxis_move(zaxis_t *z, int32_t target_nm, int32_t v_nmps);
/* Decelerate to a stop at the configured acceleration. */
void zaxis_stop(zaxis_t *z);
/* Stop now (limits, faults): the profile freezes where it is. */
void zaxis_halt(zaxis_t *z);
/* Re-base the profile and the steps on the encoder (after a halt, at power up). */
void zaxis_sync(zaxis_t *z, int32_t enc_nm);
/* Step tick: returns +1 (one ustep up), -1 (down) or 0; always 0 while not enabled. */
int zaxis_tick(zaxis_t *z);
/* 1 kHz: closed loop with the latched encoder position. Returns false on a following error. */
bool zaxis_encoder(zaxis_t *z, int32_t enc_nm);
static inline int32_t zaxis_pos_nm(const zaxis_t *z) { return (int32_t)(z->pos_pm / 1000); }
static inline int32_t zaxis_v_nmps(const zaxis_t *z) { return (int32_t)(z->v_pmps / 1000); }
