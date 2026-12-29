"""JLCPCB / LCSC part numbers for the switch-bench boards (sensor card, main board).

Codes from the JLCPCB / LCSC catalogue (2026-12-28/29 lookups, C148223 / C13832 / C15725 / C2681320 re-checked
2026-12-30; basic passives reused from
itlubs-latency-bench hardware/kicad/tools/parts.py).  Stock and basic/extended status change: re-check every line
in the JLCPCB BOM tool before ordering (nothing has been ordered or uploaded).

'smt': True = JLCPCB SMT assembly; False = through-hole, hand-soldered by the owner.
'vr': capacitor / diode voltage rating (V); 'vc': TVS clamp at rated pulse current (V), both
read by check_layout.py (cap rating vs clamp).
'verify': the code is a best match that still needs a datasheet / stock check before ordering.
"""

_BY_VALUE = {
    # ---------------- resistors 0603 1 % (JLC basic, UNI-ROYAL)
    ("100", "R_0603_1608Metric"): dict(mpn="0603WAF1000T5E", mfr="UNI-ROYAL", lcsc="C22775"),
    ("1k", "R_0603_1608Metric"): dict(mpn="0603WAF1001T5E", mfr="UNI-ROYAL", lcsc="C21190"),
    ("2.2k", "R_0603_1608Metric"): dict(mpn="0603WAF2201T5E", mfr="UNI-ROYAL", lcsc="C4190"),
    ("5.1k", "R_0603_1608Metric"): dict(mpn="0603WAF5101T5E", mfr="UNI-ROYAL", lcsc="C23186"),
    ("10k", "R_0603_1608Metric"): dict(mpn="0603WAF1002T5E", mfr="UNI-ROYAL", lcsc="C25804"),
    ("27k", "R_0603_1608Metric"): dict(mpn="0603WAF2702T5E", mfr="UNI-ROYAL", lcsc="C22967"),
    ("4.7k", "R_0603_1608Metric"): dict(mpn="0603WAF4701T5E", mfr="UNI-ROYAL", lcsc="C23162"),
    ("110k", "R_0603_1608Metric"): dict(mpn="0603WAF1103T5E", mfr="UNI-ROYAL", note="eFuse UVLO/OVP ladder", vr=50, lcsc="C25805"),
    ("47k", "R_0603_1608Metric"): dict(mpn="0603WAF4702T5E", mfr="UNI-ROYAL", lcsc="C25819"),
    ("1M", "R_0603_1608Metric"): dict(mpn="0603WAF1004T5E", mfr="UNI-ROYAL", lcsc="C22935"),
    ("0.11 1%", "R_1206_3216Metric"): dict(mpn="RLH12FTCR110", mfr="Ralec", note="TMC2209 sense, 0.25 W",
                                           lcsc="C22464898", verify=True),
    # ---------------- capacitors
    ("4.7nF", "C_0603_1608Metric"): dict(mpn="0603B472K500NT", mfr="FH", lcsc="C53987"),
    ("10nF", "C_0603_1608Metric"): dict(mpn="CL10B103KB8NNNC", mfr="Samsung Electro-Mechanics", lcsc="C1589"),
    ("22nF", "C_0603_1608Metric"): dict(mpn="CL10B223KB8NNNC", mfr="Samsung Electro-Mechanics", lcsc="C21122"),
    ("12pF", "C_0603_1608Metric"): dict(mpn="CL10C120JB8NNNC", mfr="Samsung Electro-Mechanics", lcsc="C38523"),
    ("100nF", "C_0603_1608Metric"): dict(mpn="CC0603KRX7R9BB104", mfr="YAGEO", note="50 V", vr=50, lcsc="C14663"),
    ("1uF", "C_0603_1608Metric"): dict(mpn="CL10A105KB8NNNC", mfr="Samsung Electro-Mechanics", lcsc="C15849"),
    ("4.7uF", "C_0805_2012Metric"): dict(mpn="CL21A475KAQNNNE", mfr="Samsung Electro-Mechanics", note="25 V", lcsc="C1779"),
    ("10uF", "C_0805_2012Metric"): dict(mpn="CL21A106KAYNNNE", mfr="Samsung Electro-Mechanics", note="25 V", lcsc="C15850"),
    ("22uF", "C_0805_2012Metric"): dict(mpn="CL21A226MAQNNNE", mfr="Samsung Electro-Mechanics", note="25 V", lcsc="C45783"),
    ("1uF 100V", "C_1206_3216Metric"): dict(mpn="CL31B105KCHNNNE", mfr="Samsung Electro-Mechanics", vr=100, lcsc="C13832"),
    ("100nF 100V", "C_0603_1608Metric"): dict(mpn="CL10B104KC8NNNC", mfr="Samsung Electro-Mechanics", vr=100, lcsc="C15725"),
    ("10uF 50V", "C_1206_3216Metric"): dict(mpn="CL31B106KBHNNNE", mfr="Samsung Electro-Mechanics", vr=50, lcsc="C89632"),
    ("330uF 35V", "CP_Radial_D10.0mm_P5.00mm"): dict(mpn="PA35V330M10x12", mfr="JIERR", vr=35, lcsc="C46550428", smt=False),
    # ---------------- magnetics, protection, crystal, LEDs
    ("22uH", "L_Sunlord_SWPA4030S"): dict(mpn="SWPA4030S220MT", mfr="Sunlord", lcsc="C83472"),
    ("1.5A hold", "Fuse_1812_4532Metric"): dict(mpn="1812L150/24GR", mfr="LUTE", note="24 V", lcsc="C22392774"),
    ("SS34", "D_SMA"): dict(mpn="SS34", mfr="MDD(Microdiode Semiconductor)", vr=40, lcsc="C8678"),
    ("SMAJ24CA", "D_SMA"): dict(mpn="SMAJ24CA", mfr="Littelfuse", note="input TVS, bidirectional, Vbr >= 26.7 V, Vc <= 38.9 V",
                                vc=38.9, lcsc="C148223"),   # 2026-12-30: LCSC SMAJ24CA Littelfuse SMA, Vc 38.9 V, in stock
    ("SMAJ15A", "D_SMA"): dict(mpn="SMAJ15A", mfr="Littelfuse", note="+12V braking shunt, Vbr >= 16.7 V, Vc <= 24.4 V",
                               vc=24.4, lcsc="C148216", verify=True),
    ("24MHz", "Crystal_SMD_3225-4Pin_3.2x2.5mm"): dict(mpn="X322524MOB4SI", mfr="YXC Crystal Oscillators", lcsc="C70590"),
    ("red", "LED_0603_1608Metric"): dict(mpn="KT-0603R", mfr="Hubei KENTO Elec", lcsc="C2286"),
    ("white", "LED_0603_1608Metric"): dict(mpn="KT-0603W", mfr="Hubei KENTO Elec", lcsc="C2290"),
    # ---------------- semiconductors
    ("MT9102ET", "KS20_Hall_SOT-23"): dict(mpn="MT9102ET", mfr="MagnTek", note="16 mV/mT @ 3.3 V, SOT-23",
                                           lcsc="C5447698", jlc_fp="SOT-23"),
    ("TMAG5273A1QDBVR", "SOT-23-6"): dict(mpn="TMAG5273A1QDBVR", mfr="TI", note="optional U2", lcsc="C3716049"),
    ("24LC02BT-E/OT", "SOT-23-5"): dict(mpn="24LC02BT-E/OT", mfr="Microchip", lcsc="C2061350"),
    ("STM32G474RET6", "LQFP-64_10x10mm_P0.5mm"): dict(mpn="STM32G474RET6", mfr="ST", lcsc="C521608"),
    ("TMC2209-LA-T", "VQFN-28-1EP_5x5mm_P0.5mm_EP3.7x3.7mm_ThermalVias"): dict(mpn="TMC2209-LA-T", mfr="ADI/Trinamic",
                                                                               lcsc="C2150710"),
    ("ADS1220IPWR", "TSSOP-16_4.4x5mm_P0.65mm"): dict(mpn="ADS1220IPWR", mfr="TI", lcsc="C48263"),
    ("TPS26600PWPR", "HTSSOP-16-1EP_4.4x5mm_P0.65mm_EP3.4x5mm_Mask2.66x2.46mm_ThermalVias"):
        dict(mpn="TPS26600PWPR", mfr="TI", note="12 V input eFuse (reverse, OV, ILIM)", lcsc="C544399"),
    ("TPS54202DDCR", "SOT-23-6"): dict(mpn="TPS54202DDCR", mfr="TI", lcsc="C191884"),
    ("ME6211C33M5G-N", "SOT-23-5"): dict(mpn="ME6211C33M5G-N", mfr="MICRONE", lcsc="C82942"),
    ("USBLC6-2SC6", "SOT-23-6"): dict(mpn="USBLC6-2SC6", mfr="ST", lcsc="C7519"),
    ("TPS22917DBVR", "SOT-23-6"): dict(mpn="TPS22917DBVR", mfr="TI", note="VBUS soft-start load switch (CT)", lcsc="C2681320"),
}

_BY_FOOTPRINT = {
    "USB_C_Receptacle_HRO_TYPE-C-31-M-12": dict(mpn="TYPE-C-31-M-12", mfr="Korean Hroparts Elec", lcsc="C165948"),
    "JST_SH_BM06B-SRSS-TB_1x06-1MP_P1.00mm_Vertical": dict(mpn="BM06B-SRSS-TB(LF)(SN)", mfr="JST", lcsc="C160392"),
    "JST_SH_SM06B-SRSS-TB_1x06-1MP_P1.00mm_Horizontal": dict(mpn="SM06B-SRSS-TB(LF)(SN)", mfr="JST", lcsc="C160405"),
    "TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal":
        dict(mpn="KF128-5.08-2P-AA", mfr="Cixi Kefa Elec", note="MKDS 1,5/2-5.08 compatible", lcsc="C474952", smt=False),
    "JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical": dict(mpn="B2B-XH-A(LF)(SN)", mfr="JST", lcsc="C158012", smt=False, verify=True),
    "JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical": dict(mpn="B3B-XH-A(LF)(SN)", mfr="JST", lcsc="C144394", smt=False, verify=True),
    "JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical": dict(mpn="B4B-XH-A(LF)(SN)", mfr="JST", lcsc="C144395", smt=False, verify=True),
    "PinHeader_1x03_P2.54mm_Vertical": dict(mpn="PZ254V-11-03P", mfr="XFCN", lcsc="C2937625", smt=False),
    "PinHeader_2x04_P2.54mm_Vertical": dict(mpn="PZ254V-12-8P", mfr="XFCN", lcsc="C492421", smt=False),
    "PinHeader_2x05_P1.27mm_Vertical": dict(mpn="2x5 1.27 mm THT header (SWD)", lcsc="", smt=False),
    "SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm": dict(mpn="(solder jumper, open)", lcsc="", smt=False, nopart=True),
    "MountingHole_3.2mm_M3": dict(mpn="(hole)", lcsc="", smt=False, nopart=True),
    "Hole_NPTH_2.05mm_Dowel": dict(mpn="(hole)", lcsc="", smt=False, nopart=True),
    "Hole_NPTH_2.2mm_M2": dict(mpn="(hole)", lcsc="", smt=False, nopart=True),
}


def lcsc_for(ref, value, footprint):
    name = footprint.split(":")[-1]
    part = dict(_BY_VALUE.get((value, name)) or _BY_FOOTPRINT.get(name) or {})
    part.setdefault("smt", True)
    part.setdefault("lcsc", "")
    part.setdefault("mpn", "")
    return part
