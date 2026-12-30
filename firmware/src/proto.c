#include "proto.h"
#include <string.h>

static const struct { const char *w; cmd_id_t id; int min, max; } CMDS[] = {
    {"HELLO", CMD_HELLO, 0, 0}, {"STATUS", CMD_STATUS, 0, 0}, {"HOME", CMD_HOME, 0, 0},
    {"ZERO", CMD_ZERO, 0, 0},
    {"PRESS", CMD_PRESS, 1, 3},   /* speed_um_s [fstop_gf] [count] */
    {"FORCE", CMD_FORCE, 0, 3},   /* [speed_um_s] [flimit_gf] [step_um]: force curve, press + release */
    {"RAISE", CMD_RAISE, 1, 1},   /* um up */
    {"HOLD", CMD_HOLD, 1, 1},     /* window ms */
    {"STOP", CMD_STOP, 0, 0}, {"CLEAR", CMD_CLEAR, 0, 0}, {"HB", CMD_HB, 0, 0}, {"CARD", CMD_CARD, 0, 0},
    {"STREAM", CMD_STREAM, 1, 1}, /* 0 / 1 */
    {"LCAL", CMD_LCAL, 1, 1},     /* load cell gain, ngf per ADS1220 code */
    {"CARDSET", CMD_CARDSET, 7, 7}, /* serial, U1 code, U2 fitted, U1 uV/mT, U1 zero, U2 gain ppm, die um */
};

static int parse_int(const char **p, int32_t *out)
{
    const char *s = *p;
    int neg = 0;
    if (*s == '-' || *s == '+') neg = *s++ == '-';
    if (*s < '0' || *s > '9') return 0;
    int64_t v = 0;
    while (*s >= '0' && *s <= '9') {
        v = v * 10 + (*s++ - '0');
        if (v > 2147483647LL) return 0;
    }
    if (*s != ' ' && *s != '\0') return 0;
    *out = (int32_t)(neg ? -v : v);
    *p = s;
    return 1;
}

cmd_t proto_parse(const char *line)
{
    cmd_t c = {CMD_NONE, 0, {0}, ""};
    while (*line == ' ') line++;
    if (*line == '\0') return c;
    const char *e = line;
    while (*e && *e != ' ') e++;
    size_t n = (size_t)(e - line);
    c.id = CMD_BAD;
    for (size_t i = 0; i < sizeof CMDS / sizeof CMDS[0]; i++) {
        if (strlen(CMDS[i].w) == n && memcmp(CMDS[i].w, line, n) == 0) {
            c.name = CMDS[i].w;
            const char *p = e;
            int k = 0;
            for (;;) {
                while (*p == ' ') p++;
                if (*p == '\0') break;
                if (k == PROTO_MAX_ARGS || !parse_int(&p, &c.arg[k])) return (cmd_t){CMD_BAD, 0, {0}, CMDS[i].w};
                k++;
            }
            if (k < CMDS[i].min || k > CMDS[i].max) return (cmd_t){CMD_BAD, 0, {0}, CMDS[i].w};
            c.id = CMDS[i].id;
            c.nargs = k;
            return c;
        }
    }
    return c;
}

int linebuf_put(linebuf_t *lb, char c)
{
    if (c == '\r') return 0;
    if (c == '\n') {
        int ok = !lb->overflow;
        lb->buf[lb->n < PROTO_LINE_MAX ? lb->n : PROTO_LINE_MAX - 1] = '\0';
        lb->n = 0;
        lb->overflow = 0;
        return ok;
    }
    if (lb->n >= PROTO_LINE_MAX - 1) {
        lb->overflow = 1;   /* the whole line is dropped */
        return 0;
    }
    lb->buf[lb->n++] = c;
    return 0;
}
