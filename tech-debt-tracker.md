# Tech debt tracker

- USB: NUCLEO-G474RE's on-board USB is the ST-LINK (VCP = MCU UART), not the G474 USB FS device; DESIGN 7.1/7.3 assume USB FS CDC on PA11/PA12, which needs its own connector on the carrier board. Follow-up: decide VCP-UART vs native USB (throughput ~32 kB/s, DFU) in the phase-2 schematic.
- pin/timer plan: encoder-mode timer (AS5311 A/B), Z STEP timer, ADS1220 DRDY input capture, MARK capture, TRIG compare, 2 SPI, TMC2209 UART address and 5 V/3V3 power margin are listed but not assigned to G474 pins/timers. Follow-up: pin/timer map with conflict check before the carrier board.
- MARK (DESIGN 7.4): MARK marks when the latency board received the report, so it includes keyboard scan and USB polling latency; the actuation point is biased by speed × latency. Follow-up: multi-speed extrapolation to zero speed and separate press/release event matching in both firmwares (this repo and itlubs-latency-bench firmware/h743).
