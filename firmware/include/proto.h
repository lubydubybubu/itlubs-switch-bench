/* Line protocol over USB CDC (firmware/README.md): one command per line, ASCII, '\n' terminated. */
#pragma once
#include <stdint.h>

#define PROTO_VERSION 1
#define PROTO_LINE_MAX 96
#define PROTO_MAX_ARGS 8

typedef enum {
    CMD_NONE = 0, CMD_BAD, CMD_HELLO, CMD_STATUS, CMD_HOME, CMD_ZERO, CMD_PRESS, CMD_RAISE, CMD_HOLD,
    CMD_STOP, CMD_HB, CMD_CARD, CMD_STREAM, CMD_LCAL, CMD_CLEAR, CMD_CARDSET, CMD_FORCE
} cmd_id_t;

typedef struct {
    cmd_id_t id;
    int nargs;
    int32_t arg[PROTO_MAX_ARGS];
    const char *name;   /* command word as recognised (for OK / ERR replies) */
} cmd_t;

/* Parse one line (without the newline). Integers only, decimal, optional sign. */
cmd_t proto_parse(const char *line);

/* Byte-wise line assembly: returns 1 when a complete line is in buf (NUL terminated). */
typedef struct {
    char buf[PROTO_LINE_MAX];
    uint16_t n;
    uint8_t overflow;
} linebuf_t;
int linebuf_put(linebuf_t *lb, char c);
