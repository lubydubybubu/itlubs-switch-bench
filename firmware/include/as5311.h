/* AS5311 SSI frame (pure C, host tested).  main.c clocks 24 bits on SPI2 (CPOL 1, CPHA 0: CLK idles
 * high, the first falling edge latches the position and its bit is a dummy, the device shifts on
 * rising edges).  Frame after the dummy bit: D11..D0, OCF, COF, LIN, MagINC, MagDEC, even parity over
 * the 18 bits; the 5 trailing bits are ignored.  Check the bit alignment at bring-up (pcb/README.md). */
#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool valid;         /* OCF set, COF clear, parity even: position usable */
    bool warn;          /* valid frame with the field out of range (MagINC and MagDEC) or LIN: encoder fault.
                         * An invalid frame (no head: DO stuck) only disables the A/B-SSI comparison. */
    uint16_t pos;       /* 0..4095 over the 2 mm pole pair */
    int32_t nm;         /* pos x 2 mm / 4096 = 488.28 nm per code */
    uint8_t status;     /* OCF COF LIN INC DEC (bits 4..0) */
} as5311_t;

as5311_t as5311_parse(uint32_t raw24);
/* encode (tests, simulated device): 24-bit word as clocked out */
uint32_t as5311_frame(uint16_t pos, bool ocf, bool cof, bool lin, bool inc, bool dec, bool bad_parity);
