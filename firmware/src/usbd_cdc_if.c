/* CDC interface: received bytes go to the command line assembler in main.c; lines to the host
 * go through a TX ring that cdc_poll() empties into the IN endpoint (64-byte packets). */
#include "usbd_cdc.h"
#include "cdc_if.h"

extern USBD_HandleTypeDef usbd;
static uint8_t rx_buf[64];
static uint8_t tx_pkt[512];
static uint8_t ring[8192];
static volatile uint32_t head, tail;   /* head: main loop writes, tail: cdc_poll */
static uint32_t dropped;
static volatile uint8_t dtr;
static USBD_CDC_LineCodingTypeDef coding = {115200, 0, 0, 8};

static int8_t cdc_init(void)
{
    USBD_CDC_SetTxBuffer(&usbd, tx_pkt, 0);
    USBD_CDC_SetRxBuffer(&usbd, rx_buf);
    return USBD_OK;
}
static int8_t cdc_deinit(void) { dtr = 0; return USBD_OK; }
static int8_t cdc_control(uint8_t cmd, uint8_t *pbuf, uint16_t length)
{
    (void)length;
    if (cmd == CDC_SET_LINE_CODING) memcpy(&coding, pbuf, 7);       /* baud is ignored */
    else if (cmd == CDC_GET_LINE_CODING) memcpy(pbuf, &coding, 7);
    else if (cmd == CDC_SET_CONTROL_LINE_STATE) dtr = (uint8_t)(((USBD_SetupReqTypedef *)(void *)pbuf)->wValue & 1u);
    return USBD_OK;
}
static int8_t cdc_receive(uint8_t *buf, uint32_t *len)
{
    for (uint32_t i = 0; i < *len; i++) cmd_rx_byte(buf[i]);
    USBD_CDC_SetRxBuffer(&usbd, rx_buf);
    USBD_CDC_ReceivePacket(&usbd);
    return USBD_OK;
}
static int8_t cdc_tx_done(uint8_t *buf, uint32_t *len, uint8_t ep)
{
    (void)buf; (void)len; (void)ep;
    return USBD_OK;
}

USBD_CDC_ItfTypeDef cdc_fops = {cdc_init, cdc_deinit, cdc_control, cdc_receive, cdc_tx_done};

int cdc_dtr(void) { return dtr; }
uint32_t cdc_dropped(void) { return dropped; }

int cdc_line(const char *s, bool bulk)
{
    uint32_t n = (uint32_t)strlen(s) + 1;
    uint32_t used = head - tail;
    /* bulk lines may fill 3/4 of the ring; the last quarter is kept for control lines */
    uint32_t cap = bulk ? sizeof ring / 4 * 3 : sizeof ring;
    if (!dtr || used + n > cap) { dropped++; return -1; }   /* nobody reading, or full */
    for (const char *p = s; *p; p++) ring[head++ % sizeof ring] = (uint8_t)*p;
    ring[head++ % sizeof ring] = '\n';
    return 0;
}

/* main loop only (it owns tail in cdc_poll too): drop the backlog after a detach */
void cdc_flush(void)
{
    dtr = 0;
    tail = head;
}

void cdc_poll(void)
{
    USBD_CDC_HandleTypeDef *h = usbd.pClassData;
    if (h == NULL || usbd.dev_state != USBD_STATE_CONFIGURED || h->TxState != 0) return;
    uint32_t n = head - tail;
    if (n == 0) return;
    if (n > sizeof tx_pkt) n = sizeof tx_pkt;
    if (n % 64 == 0) n--;              /* no exact multiple of 64: avoids needing a ZLP */
    for (uint32_t i = 0; i < n; i++) tx_pkt[i] = ring[(tail + i) % sizeof ring];
    tail += n;
    USBD_CDC_SetTxBuffer(&usbd, tx_pkt, n);
    USBD_CDC_TransmitPacket(&usbd);
}
