/* Safety limits (DESIGN 3.6, 7.3): pure C, evaluated every 1 ms by app.c. */
#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef enum {
    FAULT_NONE = 0,
    FAULT_ESTOP,        /* e-stop loop open (driver already off in hardware) */
    FAULT_LIMIT_UP,     /* upper limit switch outside homing */
    FAULT_LIMIT_DN,     /* lower limit switch */
    FAULT_OVERLOAD,     /* force above the overload limit (250 gf, or a FORCE run's F_limit + 20 gf) */
    FAULT_LOADCELL,     /* ADS1220 DRDY silent > 5 ms or code at the rail */
    FAULT_ENCODER,      /* AS5311 field warning or A/B vs SSI mismatch > 4 um */
    FAULT_SOFTLIMIT,    /* outside the travel range (homed) */
    FAULT_UNHOMED,      /* more than 2 mm below the power-up position before homing */
    FAULT_SPEED,        /* faster than 1 mm/s within 0.5 mm above the stub */
    FAULT_FOLLOWING,    /* encoder does not follow the profile */
    FAULT_TIMEOUT,      /* motion took longer than its limit */
    FAULT_HEARTBEAT,    /* no HB from the host while moving */
    FAULT_VBUS,         /* USB unplugged (PA9 VBUS_SENSE low) while moving: the host is gone */
    FAULT_OVERDUE,      /* the main loop missed supervision ticks while moving (guard.c stopped the steps) */
    FAULT_COUNT
} fault_t;

typedef struct {
    int32_t overload_mgf;       /* 250000 */
    uint32_t drdy_timeout_us;   /* 5000 */
    int32_t enc_mismatch_nm;    /* 4000 */
    int32_t z_min_nm, z_max_nm; /* soft limits, homed frame */
    int32_t unhomed_down_nm;    /* 2000000 */
    int32_t stub_zone_nm;       /* 500000 above the stub */
    int32_t stub_vmax_nmps;     /* 1000000 */
    uint32_t heartbeat_ms;      /* 1000 */
} safety_cfg_t;

typedef struct {
    bool estop_open, lim_up, lim_dn;
    bool homing;                /* upper limit is the homing target, not a fault */
    bool moving;
    bool homed;
    int32_t z_nm;               /* homed frame if homed, else encoder frame */
    int32_t z_start_nm;         /* encoder frame at power up (unhomed rule) */
    int32_t v_nmps;             /* profile velocity, signed (+ = up) */
    bool stub_known;
    int32_t stub_z_nm;
    bool lc_present;
    int32_t force_mgf;
    int32_t force_cap_mgf;      /* > 0: a run's own overload limit below overload_mgf (FORCE: F_limit + 20 gf) */
    uint32_t lc_age_us;
    bool lc_rail;
    bool enc_warn;
    int32_t enc_mismatch_nm;    /* |A/B in-pole - SSI|, wrap-aware (enc_mismatch()) */
    bool following_ok;
    uint32_t move_age_ms, move_limit_ms;
    uint32_t hb_age_ms;
    bool usb_detached;          /* VBUS gone (debounced): treated like heartbeat loss */
    bool overdue;               /* guard.c: supervision was late (steps already stopped) */
} safety_in_t;

void safety_defaults(safety_cfg_t *c);
fault_t safety_check(const safety_cfg_t *c, const safety_in_t *in);
const char *fault_name(fault_t f);
/* |A/B position modulo the pole pair - SSI in-pole position|, shortest way round, nm */
int32_t enc_mismatch(int32_t ab_nm, int32_t ssi_nm);
