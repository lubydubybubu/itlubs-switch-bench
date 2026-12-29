/* USB descriptors. VID 0x1209 is pid.codes (open hardware); the PID is a placeholder until one is requested. */
#include "usbd_desc.h"
#include "usbd_core.h"

#define VID 0x1209
#define PID 0x0002 /* placeholder */
#define LANGID 0x0409

static uint8_t str_buf[USBD_MAX_STR_DESC_SIZ];

static uint8_t dev_desc[USB_LEN_DEV_DESC] __attribute__((aligned(4))) = {
    0x12, USB_DESC_TYPE_DEVICE, 0x00, 0x02, 0x02, 0x00, 0x00, USB_MAX_EP0_SIZE, LOBYTE(VID), HIBYTE(VID),
    LOBYTE(PID), HIBYTE(PID), 0x00, 0x01, USBD_IDX_MFC_STR, USBD_IDX_PRODUCT_STR, USBD_IDX_SERIAL_STR,
    USBD_MAX_NUM_CONFIGURATION};

static uint8_t langid[USB_LEN_LANGID_STR_DESC] __attribute__((aligned(4))) = {
    USB_LEN_LANGID_STR_DESC, USB_DESC_TYPE_STRING, LOBYTE(LANGID), HIBYTE(LANGID)};

static uint8_t *str(const char *s, uint16_t *len)
{
    USBD_GetString((uint8_t *)s, str_buf, len);
    return str_buf;
}

static uint8_t *device(USBD_SpeedTypeDef sp, uint16_t *len) { (void)sp; *len = sizeof dev_desc; return dev_desc; }
static uint8_t *lang(USBD_SpeedTypeDef sp, uint16_t *len) { (void)sp; *len = sizeof langid; return langid; }
static uint8_t *mfr(USBD_SpeedTypeDef sp, uint16_t *len) { (void)sp; return str("itlubs", len); }
static uint8_t *product(USBD_SpeedTypeDef sp, uint16_t *len) { (void)sp; return str("itlubs switch-bench", len); }
static uint8_t *serial(USBD_SpeedTypeDef sp, uint16_t *len)
{
    (void)sp;
    static char sn[9];
    uint32_t u = HAL_GetUIDw0() ^ HAL_GetUIDw1() ^ HAL_GetUIDw2();
    for (int i = 0; i < 8; i++) sn[i] = "0123456789ABCDEF"[(u >> (28 - 4 * i)) & 15];
    return str(sn, len);
}
static uint8_t *config(USBD_SpeedTypeDef sp, uint16_t *len) { (void)sp; return str("CDC", len); }
static uint8_t *iface(USBD_SpeedTypeDef sp, uint16_t *len) { (void)sp; return str("switch-bench", len); }

USBD_DescriptorsTypeDef FS_Desc = {device, lang, mfr, product, serial, config, iface};
