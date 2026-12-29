# Host tests (ASan + UBSan), no hardware:
#   test_zaxis   src/zaxis.c: trapezoid profile reaches the target without overshoot, speed and
#                acceleration limits, step count = distance / 312.5 nm, stop / halt, the closed
#                loop trims out a lossy drive (encoder truth), following error on a stalled motor
#   test_safety  src/safety.c: every fault rule and its priority, encoder in-pole mismatch wrap
#   test_proto   src/proto.c: commands, argument counts and ranges, overflowing lines dropped
#   test_lcell   src/lcell.c: lcell_poll on mocked TIM2 / SPI (clock read after the capture, DRDY
#                after the tick snapshot, SPI failure kept stale and counted, overcapture, wrap)
#   test_tmc     src/tmc2209.c: write datagram layout, CRC against an independent CRC-8 form
#   test_app     src/app.c + zaxis + safety + proto on a simulated stage (steps -> carriage ->
#                AS5311 counts, upper limit switch, KS-20 spring + bottom-out on the load cell):
#                HOME (fast, back off, slow, clear), ZERO touch-off, PRESS cycles to F_stop and
#                back, RAISE, HOLD averages, STOP, faults (e-stop, overload, DRDY silence + 1 mm
#                retreat, heartbeat, unhomed travel, soft limit, stalled motor), stream lines;
#                idle boot with drift + stale DRDY (no steps, no EN, no retreat), retreat aborts
#                (STOP, stall, host loss, e-stop), ZERO lift-before-tare and tare-shift refusal,
#                PRESS argument overflow, one terminal line per PRESS, lost / missed counts;
#                authorization: latched faults (STOP never clears, CLEAR re-checks), zero_valid
#                (DRDY glitch / SPI error / fault / HOME invalidate), persistent overload
# Run: make -C firmware/test
CC ?= cc
CFLAGS = -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined -fno-sanitize-recover=all \
         -I../include -Ifake
TESTS = test_zaxis test_safety test_proto test_app test_tmc test_lcell

all: $(TESTS)
	@for t in $(TESTS); do ./$$t || exit 1; done

test_zaxis: test_zaxis.c ../src/zaxis.c sim.h
	$(CC) $(CFLAGS) -o $@ test_zaxis.c ../src/zaxis.c
test_safety: test_safety.c ../src/safety.c
	$(CC) $(CFLAGS) -o $@ test_safety.c ../src/safety.c
test_proto: test_proto.c ../src/proto.c
	$(CC) $(CFLAGS) -o $@ test_proto.c ../src/proto.c
test_app: test_app.c ../src/app.c ../src/zaxis.c ../src/safety.c ../src/proto.c sim.h
	$(CC) $(CFLAGS) -o $@ test_app.c ../src/app.c ../src/zaxis.c ../src/safety.c ../src/proto.c

test_lcell: test_lcell.c ../src/lcell.c
	$(CC) $(CFLAGS) -o $@ test_lcell.c ../src/lcell.c
test_tmc: test_tmc.c ../src/tmc2209.c
	$(CC) $(CFLAGS) -o $@ test_tmc.c ../src/tmc2209.c

clean:
	rm -f $(TESTS)
.PHONY: all clean
