#include "tmc2209.h"

/* CRC8, polynomial x^8 + x^2 + x + 1, bytes fed LSB first (TMC2209 datasheet, UART interface) */
uint8_t tmc_crc(const uint8_t *d, int n)
{
    uint8_t crc = 0;
    for (int i = 0; i < n; i++) {
        uint8_t b = d[i];
        for (int j = 0; j < 8; j++) {
            if ((crc >> 7) ^ (b & 1u)) crc = (uint8_t)((crc << 1) ^ 0x07);
            else crc = (uint8_t)(crc << 1);
            b >>= 1;
        }
    }
    return crc;
}

void tmc_write_datagram(uint8_t out[8], uint8_t node, uint8_t reg, uint32_t val)
{
    out[0] = 0x05;
    out[1] = node;
    out[2] = (uint8_t)(reg | 0x80);
    out[3] = (uint8_t)(val >> 24);
    out[4] = (uint8_t)(val >> 16);
    out[5] = (uint8_t)(val >> 8);
    out[6] = (uint8_t)val;
    out[7] = tmc_crc(out, 7);
}
