#!/usr/bin/env python3
"""Schematic generator for the switch-bench boards (DESIGN.md 3.3, 7.2).

  sensor-card/sensor-card.kicad_sch   swappable KS-20 sensor card: U1 MT9102ET (KS-20 position),
                                      U2 TMAG5273A1 (optional), 24LC02 ID/calibration EEPROM,
                                      JST-SH 6 pin connector
  main-board/main-board.kicad_sch     STM32G474RET6 main board: 12 V in (eFuse), buck, LDOs, USB-C CDC,
                                      TMC2209 Z driver, AS5311 header, ADS1220 load cell ADC,
                                      card connector, limits / e-stop loop, NTC, link header

The symbol writer (pin stubs ending in net labels / power symbols, explicit no-connects) is
kicad_sch.py, copied from the latency board's generator.  The schematics are generated: change
this script and rerun it, do not edit them in the GUI.

The MCU pin map must stay in step with firmware/include/board.h and DESIGN.md 7.2.

usage: python3 tools/gen_sch.py          (from pcb/)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PCBDIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import kicad_sch as gs  # noqa: E402

LIB = "switchbench"
LIBDIR = os.path.join(PCBDIR, "lib")
gs.PROJECT_FP_LIB = LIB
gs.PROJECT_FP_DIR = os.path.join(LIBDIR, LIB + ".pretty")
gs.DATE = "2026-12-29"
gs.REV = "0.1"
gs.NS = gs.uuid.UUID("a3c1e0b2-6d4f-4c8e-9a17-5b2e8f0d4c61")
gs.POWER_NETS = {"GND": "power:GND", "+3V3": "power:+3V3", "+5V": "power:+5V", "+12V": "power:+12V",
                 "+3V3A": "power:+3.3VA"}

_orig_tree = gs.lib_tree


def _lib_tree(lib):
    if lib == LIB:
        if lib not in gs._libcache:
            with open(os.path.join(LIBDIR, LIB + ".kicad_sym")) as f:
                gs._libcache[lib] = gs.parse(f.read())[0]
        return gs._libcache[lib]
    return _orig_tree(lib)


gs.lib_tree = _lib_tree

R, C, ref, flag = gs.R, gs.C, gs.ref, gs.flag
FP_C0805 = "Capacitor_SMD:C_0805_2012Metric"
FP_C1206 = "Capacitor_SMD:C_1206_3216Metric"
FP_R1206 = "Resistor_SMD:R_1206_3216Metric"
FP_SMA = "Diode_SMD:D_SMA"
FP_XH = "Connector_JST:JST_XH_B{n}B-XH-A_1x0{n}_P2.50mm_Vertical"
FP_SJ = "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm"


class Grid:
    """next free spot on a sheet, row by row (parts are small; the writer draws no wires between parts)"""

    def __init__(self, x0, y0, dx, dy, cols):
        self.x0, self.y0, self.dx, self.dy, self.cols, self.i = x0, y0, dx, dy, cols, 0

    def __call__(self):
        x = self.x0 + (self.i % self.cols) * self.dx
        y = self.y0 + (self.i // self.cols) * self.dy
        self.i += 1
        return (x, y)


# ====================================================================== sensor card
def build_card():
    gs._refcount.clear()
    gs.REV = "0.1"
    sh = gs.Sheet("Sensor card", "card.kicad_sch", "switch-bench sensor card (KS-20)", paper="A4")
    sh.text("KS-20 sensor card, 22 x 22 x 1.2 mm, 2 layers (DESIGN.md 3.0, 3.3).\n"
            "TOP: only U1, at the switch centre (KS-20 keyboard position, footprint switchbench:KS20_Hall_SOT-23 with\n"
            "the 2 peg holes). The KS-20 housing bottom sits on the top face: no other part, no silk there.\n"
            "BOTTOM: U2 coaxial with U1 (die 2.30 mm below U1), EEPROM, decoupling, J1 (vertical, cable down).\n"
            "U1 alternatives on the same pads: MT9101ET (10 mV/mT, +-135 mT). U2 is optional (DNP = card without U2).\n"
            "EEPROM 0x50: serial, variant, U1 sensitivity / zero, U2 gain, effective die height (firmware CARD line).",
            (15, 15), 1.27)
    sh.part("Sensor_Magnetic:A1301xLH", "U1", "MT9102ET", (40, 70), 0, f"{LIB}:KS20_Hall_SOT-23",
            {"1": "+3V3A", "2": "HALL_OUT", "3": "GND"})
    C(sh, "100nF", (60, 70), "+3V3A", "GND")
    sh.part(f"{LIB}:TMAG5273A1QDBVR", "U2", "TMAG5273A1QDBVR", (100, 70), 0, None,
            {"1": "SCL", "2": "GND", "3": "GND", "4": "+3V3A", "5": "INT", "6": "SDA"})
    C(sh, "100nF", (125, 70), "+3V3A", "GND")
    sh.part("Memory_EEPROM:24AA02-OT", "U3", "24LC02BT-E/OT", (100, 115), 0, None,
            {"1": "SCL", "2": "GND", "3": "SDA", "4": "+3V3A", "5": "GND"})
    C(sh, "100nF", (125, 115), "+3V3A", "GND")
    sh.text("WP = GND: writable (calibration is written by the\nfirmware CARD command).", (85, 128))
    sh.part("Connector_Generic_MountingPin:Conn_01x06_MountingPin", "J1", "CARD (JST-SH 6)", (40, 115), 0,
            "Connector_JST:JST_SH_BM06B-SRSS-TB_1x06-1MP_P1.00mm_Vertical",
            {"1": "+3V3A", "2": "HALL_OUT", "3": "GND", "4": "SDA", "5": "SCL", "6": "INT", "MP": "GND"})
    sh.text("J1: 1 +3V3A, 2 HALL_OUT, 3 GND, 4 SDA, 5 SCL, 6 INT\n(same order as main board J-card). I2C pull-ups\nand the INT pull-up are on the main board.", (20, 135))
    for i, (fp, val) in enumerate([("Hole_NPTH_2.05mm_Dowel", "dowel"), ("Hole_NPTH_2.05mm_Dowel", "dowel"),
                                   ("Hole_NPTH_2.2mm_M2", "M2"), ("Hole_NPTH_2.2mm_M2", "M2")]):
        sh.part("Mechanical:MountingHole", f"H{i + 1}", val, (160 + 12 * i, 70), 0, f"{LIB}:{fp}", {})
    flag(sh, "+3V3A", (160, 110))
    flag(sh, "GND", (175, 110))
    return [sh]


# ====================================================================== main board
# STM32G474RET6 (LQFP-64) pin map = DESIGN.md 7.2 = firmware/switchbench/include/board.h
MCU_NETS = {
    "VDD": "+3V3", "VBAT": "+3V3", "VDDA": "+3V3A", "VREF+": "+3V3A", "VSS": "GND", "VSSA": "GND",
    "PG10": "NRST", "PB8": "BOOT0", "PF0": "HSE_IN", "PF1": "HSE_OUT",
    "PA13": "SWDIO", "PA14": "SWCLK", "PB3": "SWO",
    "PA11": "USB_DM", "PA12": "USB_DP",
    "PA0": "HALL_ADC",                       # ADC1_IN1, card U1 (ratiometric: VREF+ = VDDA = +3V3A)
    "PA4": "NTC_ADC",                        # ADC2_IN17
    "PA15": "ADC_DRDY",                      # TIM2_CH1 capture
    "PA1": "MARK",                           # TIM2_CH2 capture (link header)
    "PA3": "CARD_INT",                       # TIM2_CH4 capture (U2 INT)
    "PA5": "ADC_SCLK", "PA6": "ADC_DOUT", "PA7": "ADC_DIN", "PB4": "ADC_CS",   # SPI1, ADS1220
    "PC6": "ENC_A", "PC7": "ENC_B", "PC10": "ENC_I",                        # TIM3 encoder, index EXTI
    "PB13": "ENC_CLK", "PB14": "ENC_DO", "PB12": "ENC_CSN",                 # SPI2 SSI
    "PB1": "TRIG",                           # TIM3_CH4 compare (link header)
    "PA8": "STEP", "PB0": "DIR", "PB11": "EN_MCU", "PC3": "TMC_EN",          # EN through the e-stop loop; PC3 reads it back
    "PB10": "TMC_UART", "PB2": "TMC_DIAG",
    "PC8": "I2C_SCL", "PC9": "I2C_SDA",      # I2C3, card
    "PC0": "LIM_TOP", "PC1": "LIM_BOT",
    "PC13": "LED_STAT",
    "PA9": "VBUS_SENSE",                     # VBUS present (divider 10k / 27k): gate the USB FS pull-up on it
}


def build_main():
    gs._refcount.clear()
    gs.REV = "0.3"
    sheets = []

    # ------------------------------------------------------------------ power
    pw = gs.Sheet("Power", "power.kicad_sch", "switch-bench main board: power")
    pw.text("Motor supply: 12 V +-5 % (11.4 ... 12.6 V), >= 1.5 A. J1 -> F1 PTC 1.5 A -> D2 SMAJ24CA (bidirectional, Vbr >= 26.7 V,\n"
            "Vc <= 38.9 V at 10.3 A; VIN_F caps 100 V) -> U8 TPS26600 eFuse (IN abs +-62 V; IN-OUT -38.9 - 12.6 = -51.5 V):\n"
            "reverse polarity, reverse-current blocking, OV cut-off 14.84 V rising (13.72 V falling), UVLO 10.1 V,\n"
            "circuit breaker 1.23 A (~4 ms overload delay, auto-retry ~540 ms), output slew 12 V / 9.6 ms -> +12V.\n"
            "+12V (TMC2209 VS, TPS54202 VIN): D7 SMAJ15A braking shunt (Vbr >= 16.7 V, Vc <= 24.4 V at its rated 16.4 A pulse)\n"
            "+ C1 330 uF beside the TMC2209 take returned motor energy (the eFuse blocks it from the supply); D1 SS34 takes\n"
            "negative spikes. Rail peak vs U1 28 V / U6 29 V holds only within D7's pulse rating: bench-verify (pcb/README.md).\n"
            "TPS54202 buck 12 V -> 5.0 V (FB 47k + 27k over 10k = 5.006 V), OR-ed with USB VBUS by SS34 diodes:\n"
            "the MCU, the card and the ADC also run from USB alone (motor stops without 12 V).\n"
            "USB attach (rev 0.3): only C27 1 uF and the 4.7 nF CT (C48, CT to VIN) sit on VBUS (5 uC). D4 takes VBUS through U9 TPS22917 (MCU sheet) with a\n"
            "4.7 nF CT: ~0.49 V/ms, ~10 ms ramp, so +5V / +3V3 / +3V3A (~25 uF) charge at ~12 mA, not as an inrush step.\n"
            "Two ME6211 LDOs: +3V3 (digital) and +3V3A (card U1/U2, ADS1220 AVDD and bridge excitation, MCU VDDA / VREF+).\n"
            "+3V3A is the ratiometric reference: U1 and the ADC reference share one rail.",
            (20, 15))
    g = Grid(40, 60, 30, 30, 12)
    pw.part("Connector_Generic:Conn_01x02", "J1", "12V IN (+, GND)", (30, 70), 0,
            "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
            {"1": "VIN_RAW", "2": "GND"})
    pw.part("Device:Polyfuse", "F1", "1.5A hold", (55, 70), 90, "Fuse:Fuse_1812_4532Metric",
            {"1": "VIN_RAW", "2": "VIN_F"})
    pw.part("Diode:SS34", "D1", "SS34", (80, 80), 90, FP_SMA, {"A": "GND", "K": "+12V"})   # negative spikes on +12V (TPS2660 11.1)
    pw.part("Device:D_TVS", "D2", "SMAJ24CA", (80, 60), 90, FP_SMA, {"1": "VIN_F", "2": "GND"})   # bidirectional, input side
    pw.part("Device:C_Polarized", "C1", "330uF 35V", (125, 75), 0, "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm",
            {"1": "+12V", "2": "GND"})
    # rev 0.1 had a 100 nF here that ref() also numbered "C1" (the duplicate dropped it from the netlist).
    # Reserve C1 for the bulk capacitor so the later references keep their rev 0.1 numbers.
    gs._refcount["C"] = max(gs._refcount.get("C", 0), 1)
    flag(pw, "VIN_RAW", (30, 95))
    flag(pw, "VIN_F", (80, 95))
    flag(pw, "GND", (45, 95))
    # buck
    pw.part("Regulator_Switching:TPS54202DDC", "U1", "TPS54202DDCR", (90, 140), 0, None,
            {"VIN": "+12V", "GND": "GND", "EN": None, "BOOT": "BUCK_BST", "SW": "BUCK_SW", "FB": "BUCK_FB"})
    pw.text("EN floating = enabled\n(internal pull-up)", (60, 125))
    C(pw, "10uF 50V", (40, 145), "+12V", "GND", fp=FP_C1206)
    C(pw, "10uF 50V", (52, 145), "+12V", "GND", fp=FP_C1206)
    C(pw, "100nF", (64, 145), "+12V", "GND")
    C(pw, "100nF", (115, 125), "BUCK_BST", "BUCK_SW")
    pw.part("Device:L", "L1", "22uH", (130, 140), 90, "Inductor_SMD:L_Sunlord_SWPA4030S",
            {"1": "BUCK_SW", "2": "+5V_BUCK"})
    R(pw, "47k", (150, 150), "+5V_BUCK", "BUCK_FB_M")
    R(pw, "27k", (150, 165), "BUCK_FB_M", "BUCK_FB")
    R(pw, "10k", (150, 180), "BUCK_FB", "GND")
    C(pw, "22uF", (165, 150), "+5V_BUCK", "GND", fp=FP_C0805)
    C(pw, "22uF", (177, 150), "+5V_BUCK", "GND", fp=FP_C0805)
    pw.part("Diode:SS34", "D3", "SS34", (200, 140), 0, FP_SMA, {"A": "+5V_BUCK", "K": "+5V"})
    pw.part("Diode:SS34", "D4", "SS34", (200, 160), 0, FP_SMA, {"A": "VBUS_SW", "K": "+5V"})   # VBUS via U9 soft start
    C(pw, "4.7uF", (225, 150), "+5V", "GND", fp=FP_C0805)
    flag(pw, "+5V", (225, 175))
    # LDOs
    for i, out in enumerate(("+3V3", "+3V3A")):
        y = 220 + 40 * i
        pw.part("Regulator_Linear:ME6211C33M5", f"U{2 + i}", "ME6211C33M5G-N", (90, y), 0, None,
                {"1": "+5V", "3": "+5V", "2": "GND", "5": out})
        C(pw, "1uF", (60, y + 5), "+5V", "GND")
        C(pw, "4.7uF", (120, y + 5), out, "GND", fp=FP_C0805)
        C(pw, "100nF", (132, y + 5), out, "GND")
    pw.part("Device:LED", "D5", "white", (190, 230), 90, "LED_SMD:LED_0603_1608Metric",
            {"K": "GND", "A": "PWR_LED"})
    R(pw, "1k", (190, 210), "+3V3", "PWR_LED", rot=90)
    for i in range(4):
        pw.part("Mechanical:MountingHole", f"H{i + 1}", "M3", (250 + 12 * i, 230), 0,
                "MountingHole:MountingHole_3.2mm_M3", {})
    sheets.append(pw)

    # ------------------------------------------------------------------ MCU, USB
    mc = gs.Sheet("MCU", "mcu.kicad_sch", "switch-bench main board: MCU, USB, SWD")
    mc.text("STM32G474RET6 directly on the board (DESIGN.md 7.1). Pin map = DESIGN.md 7.2 = firmware/switchbench/include/board.h.\n"
            "USB FS device (CDC, Web Serial) on PA11/PA12 with the internal pull-up; SWD 2x5 1.27 mm; DFU via BOOT0 jumper JP1.",
            (20, 15))
    mc.part("MCU_ST_STM32G4:STM32G474RETx", "U4", "STM32G474RET6", (120, 120), 0, None, MCU_NETS, default_nc=True)
    g = Grid(200, 50, 14, 25, 8)
    for _ in range(4):
        C(mc, "100nF", g(), "+3V3", "GND")
    C(mc, "4.7uF", g(), "+3V3", "GND", fp=FP_C0805)
    C(mc, "100nF", g(), "+3V3", "GND")                        # VBAT
    C(mc, "1uF", g(), "+3V3A", "GND")                         # VDDA / VREF+
    C(mc, "100nF", g(), "+3V3A", "GND")
    C(mc, "100nF", g(), "NRST", "GND")
    R(mc, "10k", g(), "BOOT0", "GND")
    mc.part("Jumper:SolderJumper_2_Open", "JP1", "BOOT0=1 (DFU)", g(), 0, FP_SJ, {"1": "BOOT0", "2": "+3V3"})
    mc.part("Device:Crystal_GND24", "Y1", "24MHz", (210, 120), 0, "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
            {"1": "HSE_IN", "3": "HSE_OUT", "2": "GND", "4": "GND"})
    C(mc, "12pF", (230, 115), "HSE_IN", "GND")
    C(mc, "12pF", (230, 130), "HSE_OUT", "GND")
    mc.part("Connector_Generic:Conn_02x05_Odd_Even", "J2", "SWD", (290, 120), 0,
            "Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical",
            {"1": "+3V3", "2": "SWDIO", "3": "GND", "4": "SWCLK", "5": "GND", "6": "SWO", "7": None, "8": None,
             "9": "GND", "10": "NRST"})
    mc.text("SWD: ARM Cortex 10-pin (1 VTref, 2 SWDIO, 4 SWCLK, 6 SWO, 10 nRESET)", (265, 100))
    mc.part("Device:LED", "D6", "red", (290, 170), 90, "LED_SMD:LED_0603_1608Metric", {"K": "LED_STAT", "A": "LED_A"})
    R(mc, "1k", (290, 150), "+3V3", "LED_A", rot=90)
    # USB-C
    mc.part("Connector:USB_C_Receptacle_USB2.0_16P", "J3", "USB-C (CDC)", (60, 230), 0,
            "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
            {"VBUS": "VBUS", "CC1": "USB_CC1", "CC2": "USB_CC2", "A7": "USB_DM", "B7": "USB_DM",
             "A6": "USB_DP", "B6": "USB_DP", "SBU1": None, "SBU2": None, "GND": "GND", "SHIELD": "USB_SHIELD"})
    R(mc, "5.1k", (100, 215), "USB_CC1", "GND")
    R(mc, "5.1k", (112, 215), "USB_CC2", "GND")
    R(mc, "1M", (100, 255), "USB_SHIELD", "GND")
    C(mc, "4.7nF", (112, 255), "USB_SHIELD", "GND")
    mc.part("Power_Protection:USBLC6-2SC6", "U5", "USBLC6-2SC6", (150, 235), 0, None,
            {"1": "USB_DM", "6": "USB_DM", "3": "USB_DP", "4": "USB_DP", "5": "VBUS", "2": "GND"})
    C(mc, "1uF", (180, 235), "VBUS", "GND")
    flag(mc, "VBUS", (180, 260))
    sheets.append(mc)

    # ------------------------------------------------------------------ motion
    mo = gs.Sheet("Motion", "motion.kicad_sch", "switch-bench main board: Z driver, encoder, limits, e-stop, link")
    mo.text("TMC2209 (chip, JLC-assembled): STEP/DIR, single-wire UART (PB10 half duplex, 1k series), DIAG. MS1/MS2 = GND (UART address 0).\n"
            "VREF = GND: the firmware sets GCONF.i_scale_analog = 0 (internal reference, IRUN/IHOLD by UART). Until then the\n"
            "current scale is 0 (motor off). Sense 0.11 ohm: up to 1.7 A rms.\n"
            "E-STOP: the driver ~EN goes through the normally-closed e-stop loop (J6). Open loop -> 10k pull-up -> driver OFF in\n"
            "hardware, whatever the MCU does. PC3 reads ~EN back (e-stop / disabled). Without an e-stop button fit a shorting plug on J6.",
            (20, 15))
    mo.part("Driver_Motor:TMC2209-LA", "U6", "TMC2209-LA-T", (110, 120), 0, None,
            {"STEP": "STEP", "DIR": "DIR", "CLK": "GND", "~{PD}/UART": "TMC_PDN", "MS1/AD0": "GND", "MS2/AD1": "GND",
             "SPREAD": "GND", "~{EN}": "TMC_EN", "STDBY": "GND", "DIAG": "TMC_DIAG", "INDEX": None,
             "VCC_IO": "+3V3", "VS": "+12V", "GND": "GND", "NC": None, "VCP": "TMC_VCP", "5VOUT": "TMC_5V",
             "VREF": "GND", "CPO": "TMC_CPO", "CPI": "TMC_CPI", "OA1": "MOT_A1", "OA2": "MOT_A2", "OB1": "MOT_B1",
             "OB2": "MOT_B2", "BRA": "TMC_BRA", "BRB": "TMC_BRB"})
    g = Grid(170, 60, 14, 25, 8)
    C(mo, "100nF", g(), "+12V", "GND")
    C(mo, "10uF 50V", g(), "+12V", "GND", fp=FP_C1206)
    C(mo, "10uF 50V", g(), "+12V", "GND", fp=FP_C1206)
    C(mo, "100nF", g(), "TMC_VCP", "+12V")
    C(mo, "22nF", g(), "TMC_CPO", "TMC_CPI")
    C(mo, "4.7uF", g(), "TMC_5V", "GND", fp=FP_C0805)
    C(mo, "100nF", g(), "+3V3", "GND")
    R(mo, "1k", g(), "TMC_UART", "TMC_PDN")
    mo.part("Device:R", ref("R"), "0.11 1%", g(), 0, FP_R1206, {"1": "TMC_BRA", "2": "GND"})
    mo.part("Device:R", ref("R"), "0.11 1%", g(), 0, FP_R1206, {"1": "TMC_BRB", "2": "GND"})
    mo.part("Connector_Generic:Conn_01x04", "J4", "MOTOR (A1,A2,B1,B2)", (60, 200), 0, FP_XH.format(n=4),
            {"1": "MOT_A1", "2": "MOT_A2", "3": "MOT_B1", "4": "MOT_B2"})
    # e-stop loop
    R(mo, "1k", (110, 200), "EN_MCU", "ESTOP_A", rot=90)
    mo.part("Connector_Generic:Conn_01x02", "J6", "E-STOP (NC loop)", (140, 205), 0, FP_XH.format(n=2),
            {"1": "ESTOP_A", "2": "TMC_EN"})
    R(mo, "10k", (165, 200), "+3V3", "TMC_EN")
    # limits
    for i, (name, jref) in enumerate((("LIM_TOP", "J7"), ("LIM_BOT", "J8"))):
        x = 60 + 70 * i
        mo.part("Connector_Generic:Conn_01x03", jref, f"{name} (3V3,SIG,GND)", (x, 250), 0, FP_XH.format(n=3),
                {"1": "+3V3", "2": f"{name}_IN", "3": "GND"})
        R(mo, "10k", (x + 20, 240), "+3V3", f"{name}_IN")
        R(mo, "1k", (x + 32, 250), f"{name}_IN", name, rot=90)
        C(mo, "10nF", (x + 45, 260), name, "GND")
    mo.text("Limits: mechanical switch (NO or NC to GND, 10k pull-up) or 3.3 V opto endstop.\nNO/NC is a firmware setting.", (45, 225))
    # encoder header
    mo.part("Connector_Generic:Conn_02x04_Odd_Even", "J5", "AS5311 (2x4)", (260, 200), 0,
            "Connector_PinHeader_2.54mm:PinHeader_2x04_P2.54mm_Vertical",
            {"1": "+3V3", "2": "GND", "3": "ENC_A", "4": "ENC_B", "5": "ENC_I", "6": "ENC_CSN", "7": "ENC_CLK",
             "8": "ENC_DO"})
    mo.text("AS5311 adapter board, 3.3 V: 1 VDD, 2 GND, 3 A, 4 B,\n5 Index, 6 CSn, 7 CLK, 8 DO (SSI).", (235, 180))
    C(mo, "100nF", (300, 200), "+3V3", "GND")
    # link header
    R(mo, "100", (260, 250), "TRIG", "LINK_TRIG", rot=90)
    R(mo, "100", (260, 265), "MARK", "LINK_MARK", rot=90)
    mo.part("Connector_Generic:Conn_01x03", "J9", "LINK (TRIG,MARK,GND)", (300, 255), 0,
            "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
            {"1": "LINK_TRIG", "2": "LINK_MARK", "3": "GND"})
    mo.text("Latency-board link (DESIGN.md 7.4): header only, 3.3 V logic.\nNo firmware / page feature yet.", (240, 230))
    sheets.append(mo)

    # ------------------------------------------------------------------ sensors
    se = gs.Sheet("Sensors", "sensors.kicad_sch", "switch-bench main board: load cell ADC, sensor card, NTC")
    se.text("ADS1220: ratiometric bridge (REFP0/REFN0 = excitation +3V3A / GND), AIN1/AIN2 = S+/S-, RC 1k / 10nF differential.\n"
            "Card: HALL_OUT RC 100R / 10nF into PA0 (ADC1_IN1), I2C3 pull-ups 2.2k, U2 INT pull-up 10k.\n"
            "Keep the main board >= 100 mm from the sensor (magnetic parts: inductor, motor).", (20, 15))
    se.part("Analog_ADC:ADS1220xPW", "U7", "ADS1220IPWR", (100, 110), 0, None,
            {"REFP0": "+3V3A", "REFN0": "GND", "AIN0/REFP1": None, "AIN1": "LC_P", "AIN2": "LC_N",
             "AIN3/REFN1": None, "DVDD": "+3V3", "DGND": "GND", "AVDD": "+3V3A", "AVSS": "GND",
             "SCLK": "ADC_SCLK", "DIN": "ADC_DIN", "DOUT/~{DRDY}": "ADC_DOUT", "~{CS}": "ADC_CS",
             "~{DRDY}": "ADC_DRDY", "CLK": "GND"})
    C(se, "100nF", (150, 90), "+3V3A", "GND")
    C(se, "1uF", (162, 90), "+3V3A", "GND")
    C(se, "100nF", (174, 90), "+3V3", "GND")
    R(se, "1k", (50, 105), "LC_SP", "LC_P", rot=90)
    R(se, "1k", (50, 125), "LC_SN", "LC_N", rot=90)
    C(se, "10nF", (70, 115), "LC_P", "LC_N")
    se.part("Connector_Generic:Conn_01x04", "J10", "LOAD CELL (E+,E-,S+,S-)", (20, 115), 0, FP_XH.format(n=4),
            {"1": "+3V3A", "2": "GND", "3": "LC_SP", "4": "LC_SN"})
    # card
    se.part("Connector_Generic_MountingPin:Conn_01x06_MountingPin", "J11", "SENSOR CARD (JST-SH 6)", (40, 200), 0,
            "Connector_JST:JST_SH_SM06B-SRSS-TB_1x06-1MP_P1.00mm_Horizontal",
            {"1": "+3V3A", "2": "HALL_OUT", "3": "GND", "4": "I2C_SDA", "5": "I2C_SCL", "6": "CARD_INT", "MP": "GND"})
    R(se, "100", (90, 190), "HALL_OUT", "HALL_ADC", rot=90)
    C(se, "10nF", (110, 200), "HALL_ADC", "GND")
    R(se, "2.2k", (130, 190), "+3V3", "I2C_SDA")
    R(se, "2.2k", (142, 190), "+3V3", "I2C_SCL")
    R(se, "10k", (154, 190), "+3V3", "CARD_INT")
    # NTC
    se.part("Connector_Generic:Conn_01x02", "J12", "NTC 10k (socket)", (220, 200), 0, FP_XH.format(n=2),
            {"1": "NTC_ADC", "2": "GND"})
    R(se, "10k", (250, 190), "+3V3A", "NTC_ADC")
    C(se, "100nF", (262, 205), "NTC_ADC", "GND")
    sheets.append(se)

    # ------------------------------------------------------------------ rev 0.2 additions (numbered after all
    # rev 0.1 parts so the earlier references stay valid): 12 V input eFuse, rail shunt, VBUS sense
    pw.part("Power_Management:TPS26600PWP", "U8", "TPS26600PWPR", (300, 80), 0,
            "Package_SO:HTSSOP-16-1EP_4.4x5mm_P0.65mm_EP3.4x5mm_Mask2.66x2.46mm_ThermalVias",
            {"1": "VIN_F", "2": "VIN_F", "15": "+12V", "16": "+12V", "9": "GND", "8": "EF_RTN", "17": "EF_RTN",
             "3": "EF_UV", "5": "EF_OV", "11": "EF_ILIM", "12": "EF_DVDT",
             "6": None, "7": None, "14": None, "10": None})
    pw.text("U8: MODE open = circuit breaker, auto-retry. SHDN open (internal pull-up). FLT, IMON unused.\n"
            "RTN (pin 8 + pad) is its own island (EF_RTN), never tied to GND: that keeps the reverse-polarity block.\n"
            "OV = 1.19 V x 124.7k / 10k = 14.84 V; UV = 1.19 V x 124.7k / 14.7k = 10.1 V; ILIM = 12 / 10k = 1.2 A;\n"
            "dVdT 100 nF: 8e3 x 12 V x 100 nF = 9.6 ms ramp -> inrush 1.25 A per 1000 uF: ~0.46 A for the ~370 uF on +12V,\n"
            "~27 mJ in U8 per start (more per retry). PowerPAD = RTN: thermal vias to an isolated EF_RTN island on B.Cu.",
            (240, 150))
    C(pw, "1uF 100V", (250, 70), "VIN_F", "GND", fp=FP_C1206)  # >= 1 uF: input fall slew; 100 V > D2 clamp / 0.8, ~0.9 uF at 12 V
    C(pw, "100nF 100V", (238, 70), "VIN_F", "GND")            # eFuse IN bypass, at pins 1/2
    R(pw, "110k", (260, 100), "VIN_F", "EF_UV")
    R(pw, "4.7k", (260, 115), "EF_UV", "EF_OV")
    R(pw, "10k", (260, 130), "EF_OV", "EF_RTN")
    R(pw, "10k", (330, 110), "EF_ILIM", "EF_RTN")
    C(pw, "100nF", (345, 110), "EF_DVDT", "EF_RTN")
    pw.part("Device:D_Zener", "D7", "SMAJ15A", (365, 80), 90, FP_SMA, {"A": "GND", "K": "+12V"})  # unidirectional TVS
    C(mo, "100nF", (300, 60), "+12V", "GND")                  # second VS pin bypass (U6 pin 28)
    R(mc, "10k", (200, 255), "VBUS", "VBUS_SENSE")
    R(mc, "27k", (212, 255), "VBUS_SENSE", "GND")
    mc.text("VBUS_SENSE (PA9, FT): 3.6 V at 5 V VBUS, 0 V when unplugged even with 12 V present\n"
            "(D4 leakage into 7.3 k). Firmware enables the USB pull-up only while it is high.", (190, 270))

    # ------------------------------------------------------------------ rev 0.3 additions (numbered after rev 0.2):
    # USB attach soft start.  rev 0.2 charged ~93 uC from VBUS on a cold attach (USB 2.0 envelope 50 uC).
    mc.part("Power_Management:TPS22917DBV", "U9", "TPS22917DBVR", (240, 220), 0, None,
            {"1": "VBUS", "3": "VBUS", "2": "GND", "4": "USB_CT", "5": None, "6": "VBUS_SW"})
    C(mc, "4.7nF", (265, 230), "USB_CT", "VBUS")      # CT to VIN, not GND (TPS22917 datasheet 6 / 9.3.2)
    mc.text("U9 TPS22917: VBUS soft start into D4 (+5V OR). ON tied to VIN (on whenever VBUS is up), QOD open.\n"
            "C48 CT goes from CT to VIN (datasheet pin table and 9.3.2), not to GND.\n"
            "Slew = SRON / CT = 2300 (mV/us)pF / 4700 pF = 0.49 V/ms at 5 V: ~10 ms ramp; ~25 uF behind it charge at ~12 mA.\n"
            "Only C27 1 uF is charged directly (5 uC). tools/check_layout.py enforces both.", (220, 245))
    return sheets


# ====================================================================== writer
ROOT_NOTE = {
    "sensor-card": "switch-bench sensor card v0.1 (KS-20): U1 MT9102ET at the KS-20 keyboard position, U2 TMAG5273A1\n"
                   "(optional, bottom, coaxial), 24LC02 ID / calibration EEPROM, JST-SH 6 to the main board.\n"
                   "Generated by pcb/tools/gen_sch.py; see pcb/README.md and DESIGN.md 3.3.",
    "main-board": "switch-bench main board v0.3: STM32G474RET6, USB-C CDC, 12 V in (eFuse), TMC2209 Z driver, AS5311 header,\n"
                  "ADS1220 load cell ADC, sensor card connector, limits / e-stop loop, NTC, latency-board link header.\n"
                  "Generated by pcb/tools/gen_sch.py; see pcb/README.md and DESIGN.md 7.",
}


def write_root(project, sheets, outdir, root_uuid, sheet_uuids):
    items = []
    for i, sh in enumerate(sheets):
        x, y = 30 + (i % 3) * 80, 60 + (i // 3) * 60
        su = sheet_uuids[sh.file]
        items.append(
            f'\t(sheet (at {x} {y}) (size 60 30) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)'
            f' (fields_autoplaced yes)\n\t\t(stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0.0000))'
            f' (uuid {gs.q(su)})\n'
            f'\t\t(property "Sheetname" {gs.q(sh.name)} (at {x} {gs.fmt(y - 0.7112)} 0) {gs.eff("left bottom")})\n'
            f'\t\t(property "Sheetfile" {gs.q(sh.file)} (at {x} {gs.fmt(y + 30.5888)} 0) {gs.eff("left top")})\n'
            f'\t\t(instances (project {gs.q(project)} (path {gs.q("/" + root_uuid)} (page {gs.q(str(i + 2))}))))\n\t)')
    items.append(f'\t(text {gs.q(ROOT_NOTE[project])} (exclude_from_sim no) (at 30 25 0)'
                 f' (effects (font (size 2 2)) (justify left top)) (uuid {gs.q(gs.uid(project, "root-note"))}))')
    title = ROOT_NOTE[project].split(":")[0]
    body = (f'(kicad_sch\n\t(version {gs.SCH_VERSION})\n\t(generator "eeschema")\n\t(generator_version "9.0")\n'
            f'\t(uuid {gs.q(root_uuid)})\n\t(paper "A4")\n'
            f'\t(title_block (title {gs.q(title)}) (date {gs.q(gs.DATE)}) (rev {gs.q(gs.REV)}) (company "itlubs"))\n'
            f'\t(lib_symbols)\n' + "\n".join(items) + "\n"
            f'\t(sheet_instances (path "/" (page "1")))\n\t(embedded_fonts no)\n)\n')
    with open(os.path.join(outdir, project + ".kicad_sch"), "w") as f:
        f.write(body)


def lib_tables(sheets, outdir):
    syms = sorted({p.lib_id.split(":")[0] for sh in sheets for p in sh.parts} | {"power"})
    fps = sorted({p.fp.split(":")[0] for sh in sheets for p in sh.parts if p.fp})
    with open(os.path.join(outdir, "sym-lib-table"), "w") as f:
        f.write("(sym_lib_table\n  (version 7)\n")
        for l in syms:
            if l == LIB:
                f.write(f'  (lib (name "{l}")(type "KiCad")(uri "${{KIPRJMOD}}/../lib/{l}.kicad_sym")(options "")(descr "switch-bench project library"))\n')
            else:
                f.write(f'  (lib (name "{l}")(type "KiCad")(uri "${{KICAD9_SYMBOL_DIR}}/{l}.kicad_sym")(options "")(descr "KiCad standard library"))\n')
        f.write(")\n")
    with open(os.path.join(outdir, "fp-lib-table"), "w") as f:
        f.write("(fp_lib_table\n  (version 7)\n")
        for l in fps:
            if l == LIB:
                f.write(f'  (lib (name "{l}")(type "KiCad")(uri "${{KIPRJMOD}}/../lib/{l}.pretty")(options "")(descr "switch-bench project library"))\n')
            else:
                f.write(f'  (lib (name "{l}")(type "KiCad")(uri "${{KICAD9_FOOTPRINT_DIR}}/{l}.pretty")(options "")(descr "KiCad standard library"))\n')
        f.write(")\n")


def write_project(project, sheets):
    outdir = os.path.join(PCBDIR, project)
    os.makedirs(outdir, exist_ok=True)
    gs.PROJECT = project
    globals_ = gs.check(sheets)
    root_uuid = gs.uid(project, "root")
    sheet_uuids = {sh.file: gs.uid(project, "sheet", sh.file) for sh in sheets}
    write_root(project, sheets, outdir, root_uuid, sheet_uuids)
    lib_tables(sheets, outdir)
    for sh in sheets:
        gs.write_sheet(sh, f"/{root_uuid}/{sheet_uuids[sh.file]}", globals_, outdir,
                       gs.uid(project, "sheetfile", sh.file), None)
    print(f"{project}: wrote {project}.kicad_sch + " + ", ".join(s.file for s in sheets))


def main():
    write_project("sensor-card", build_card())
    write_project("main-board", build_main())


if __name__ == "__main__":
    main()
