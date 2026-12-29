#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "usbd_cdc.h"
extern USBD_CDC_ItfTypeDef cdc_fops;
/* queue a line (adds '\n'); returns -1 when it is dropped (ring full, or for a bulk line above
 * 3/4 full, or no reader) */
int cdc_line(const char *s, bool bulk);
/* move queued bytes to the endpoint when it is free (main loop) */
void cdc_poll(void);
uint32_t cdc_dropped(void);
int cdc_dtr(void);
void cmd_rx_byte(uint8_t c); /* main.c, USB interrupt context */
void cdc_flush(void);        /* main loop: forget queued output (detach) */
