/* TMC2209 single-wire UART write datagrams (pure C, host tested). */
#pragma once
#include <stdint.h>

#define TMC_REG_GCONF      0x00
#define TMC_REG_IHOLD_IRUN 0x10
#define TMC_REG_CHOPCONF   0x6C

uint8_t tmc_crc(const uint8_t *d, int n);
/* 8-byte write datagram: sync 0x05, node address, register | 0x80, data MSB first, CRC */
void tmc_write_datagram(uint8_t out[8], uint8_t node, uint8_t reg, uint32_t val);
