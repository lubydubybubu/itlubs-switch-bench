/* switch-bench main board: pin map and mechanical constants.
 * Must stay in step with DESIGN.md 7.2 and pcb/tools/gen_sch.py (MCU_NETS). */
#pragma once

/* ---------------------------------------------------------------- pins (DESIGN 7.2) */
#define PIN_HALL        GPIOA, GPIO_PIN_0   /* U1 HALL_OUT, ADC1_IN1 */
#define PIN_MARK        GPIOA, GPIO_PIN_1   /* link MARK in, TIM2_CH2 (follow-up, DESIGN 7.4) */
#define PIN_U2_INT      GPIOA, GPIO_PIN_3   /* TMAG5273 INT, TIM2_CH4 */
#define PIN_NTC         GPIOA, GPIO_PIN_4   /* socket NTC, ADC2_IN17 */
#define PIN_ADS_SCK     GPIOA, GPIO_PIN_5   /* SPI1 */
#define PIN_ADS_MISO    GPIOA, GPIO_PIN_6
#define PIN_ADS_MOSI    GPIOA, GPIO_PIN_7
#define PIN_ADS_CS      GPIOB, GPIO_PIN_4
#define PIN_ADS_DRDY    GPIOA, GPIO_PIN_15  /* TIM2_CH1 */
#define PIN_VBUS_SENSE  GPIOA, GPIO_PIN_9   /* USB VBUS through a divider: high = host attached */
#define PIN_STEP        GPIOA, GPIO_PIN_8   /* TIM1_CH1 (driven as GPIO by the step tick here) */
#define PIN_DIR         GPIOB, GPIO_PIN_0
#define PIN_TRIG        GPIOB, GPIO_PIN_1   /* link TRIG out, TIM3_CH4 (follow-up) */
#define PIN_TMC_DIAG    GPIOB, GPIO_PIN_2
#define PIN_TMC_UART    GPIOB, GPIO_PIN_10  /* USART3 half duplex */
#define PIN_EN          GPIOB, GPIO_PIN_11  /* TMC2209 ~EN through the e-stop loop: low = enabled */
#define PIN_SSI_CS      GPIOB, GPIO_PIN_12  /* AS5311 CSn */
#define PIN_SSI_CLK     GPIOB, GPIO_PIN_13  /* SPI2 */
#define PIN_SSI_DO      GPIOB, GPIO_PIN_14
#define PIN_LIM_UP      GPIOC, GPIO_PIN_0
#define PIN_LIM_DN      GPIOC, GPIO_PIN_1
#define PIN_EN_SENSE    GPIOC, GPIO_PIN_3   /* ~EN at the driver: high while EN is driven low = e-stop open */
#define PIN_ENC_A       GPIOC, GPIO_PIN_6   /* TIM3 encoder */
#define PIN_ENC_B       GPIOC, GPIO_PIN_7
#define PIN_I2C_SCL     GPIOC, GPIO_PIN_8   /* I2C3, card */
#define PIN_I2C_SDA     GPIOC, GPIO_PIN_9
#define PIN_ENC_I       GPIOC, GPIO_PIN_10
#define PIN_LED         GPIOC, GPIO_PIN_13

/* limit switches: NO to GND with pull-ups -> active low (NO/NC choice is firmware, DESIGN 7.2) */
#define LIMIT_ACTIVE_LEVEL 0

/* ---------------------------------------------------------------- mechanics (DESIGN 3.1) */
#define Z_LEAD_NM          2000000   /* T8x2 lead screw, 2 mm lead (printed-frame Z, DESIGN 6.1) */
#define Z_USTEPS_PER_REV   6400      /* 200 full steps x 1/32: keeps 312.5 nm per ustep */
#define Z_PM_PER_USTEP     312500    /* 312.5 nm = Z_LEAD_NM / Z_USTEPS_PER_REV */
_Static_assert((long long)Z_LEAD_NM * 1000 / Z_USTEPS_PER_REV == Z_PM_PER_USTEP, "lead / microsteps != ustep size");
#define ENC_NM_PER_COUNT_X8 15625    /* AS5311 A/B: 2 mm / 1024 = 1953.125 nm (x8 to stay integer) */
#define ENC_POLE_NM        2000000   /* AS5311 pole pair */
#define ENC_SSI_BITS       12        /* in-pole absolute position, 488 nm/code */

/* ---------------------------------------------------------------- U2 (TMAG5273, DESIGN 3.3)
 * U2 sits upside down on the card underside. Assumed with package pin 1 towards bench -X:
 * bench X = sensor X, bench Y = -sensor Y, bench Z = -sensor Z.  Check the signs at bring-up by
 * moving a magnet +X, +Y, +Z. */
#define U2_BENCH_X(sx, sy, sz) (sx)
#define U2_BENCH_Y(sx, sy, sz) (-(sy))
#define U2_BENCH_Z(sx, sy, sz) (-(sz))
#define U2_I2C_ADDR 0x35
#define CARD_EEPROM_ADDR 0x50

/* ---------------------------------------------------------------- TMC2209 (UART address 0: MS1 = MS2 = GND)
 * VREF is tied to GND on the board, so the driver is unusable until GCONF selects the internal
 * reference: GCONF = pdn_disable | mstep_reg_select (i_scale_analog = 0), MRES = 1/32. Current
 * (Rsense 0.11 ohm, VSENSE = 0): I_rms ~ (CS + 1) / 32 x 1.77 A.  20 mm pancake NEMA17 (1.0 A
 * rated) run at ~0.66 A -> IRUN 11, IHOLD 5 (cooler motor, less stray field).  Placeholders until
 * the motor is bought. */
#define TMC_GCONF       0x000000C0u
#define TMC_IHOLD_IRUN  ((6u << 16) | (11u << 8) | 5u)
#define TMC_CHOPCONF    0x13000053u   /* reset value with MRES = 3 (1/32) */
#define TMC_UART_BAUD   115200
