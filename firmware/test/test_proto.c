#include <string.h>
#include "sim.h"
#include "proto.h"

int main(void)
{
    cmd_t c = proto_parse("PRESS 500 150 20");
    CHECK_EQ(c.id, CMD_PRESS); CHECK_EQ(c.nargs, 3);
    CHECK_EQ(c.arg[0], 500); CHECK_EQ(c.arg[1], 150); CHECK_EQ(c.arg[2], 20);
    c = proto_parse("  PRESS   -5  ");
    CHECK_EQ(c.id, CMD_PRESS); CHECK_EQ(c.arg[0], -5);
    CHECK_EQ(proto_parse("PRESS").id, CMD_BAD);
    CHECK_EQ(proto_parse("PRESS 1 2 3 4").id, CMD_BAD);
    CHECK_EQ(proto_parse("PRESS 1x").id, CMD_BAD);
    CHECK_EQ(proto_parse("PRESS 99999999999").id, CMD_BAD);
    CHECK_EQ(proto_parse("HOME 1").id, CMD_BAD);
    CHECK_EQ(proto_parse("HOME").id, CMD_HOME);
    CHECK_EQ(proto_parse("home").id, CMD_BAD);
    CHECK_EQ(proto_parse("HOMEX").id, CMD_BAD);
    CHECK_EQ(proto_parse("").id, CMD_NONE);
    CHECK_EQ(proto_parse("   ").id, CMD_NONE);
    const char *words[] = {"HELLO", "STATUS", "ZERO", "STOP", "HB", "CARD"};
    for (unsigned i = 0; i < 6; i++) { CHECK(proto_parse(words[i]).id > CMD_BAD); CHECK(!strcmp(proto_parse(words[i]).name, words[i])); }
    CHECK_EQ(proto_parse("RAISE 10000").id, CMD_RAISE);
    c = proto_parse("FORCE");
    CHECK_EQ(c.id, CMD_FORCE); CHECK_EQ(c.nargs, 0); CHECK(!strcmp(c.name, "FORCE"));
    c = proto_parse("FORCE 100 100 10");
    CHECK_EQ(c.id, CMD_FORCE); CHECK_EQ(c.nargs, 3); CHECK_EQ(c.arg[2], 10);
    CHECK_EQ(proto_parse("FORCE 1 2 3 4").id, CMD_BAD);
    CHECK_EQ(proto_parse("FORCE 1.5").id, CMD_BAD);
    CHECK_EQ(proto_parse("HOLD 200").id, CMD_HOLD);
    CHECK_EQ(proto_parse("STREAM 1").id, CMD_STREAM);
    CHECK_EQ(proto_parse("LCAL 466000").id, CMD_LCAL);

    linebuf_t lb = {0};
    const char *in = "HELLO\r\nSTATUS\n";
    int lines = 0;
    for (const char *p = in; *p; p++) if (linebuf_put(&lb, *p)) { lines++; CHECK(!strcmp(lb.buf, lines == 1 ? "HELLO" : "STATUS")); }
    CHECK_EQ(lines, 2);
    for (int i = 0; i < 300; i++) CHECK_EQ(linebuf_put(&lb, 'A'), 0);
    CHECK_EQ(linebuf_put(&lb, '\n'), 0);          /* overflowed line dropped */
    for (const char *p = "HB\n"; *p; p++) if (linebuf_put(&lb, *p)) CHECK(!strcmp(lb.buf, "HB"));
    DONE();
}
