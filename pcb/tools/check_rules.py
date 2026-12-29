"""Pure netlist rules for tools/check_layout.py (no pcbnew, so tools/test_check_rules.py can test them).

  capacitor nets  every capacitor on the board has exactly the net pair written here.  A decoupling, timing or
                  soft-start cap that ends up on the wrong net (rev 0.3 first had the TPS22917 CT cap C48 to GND;
                  the datasheet wants CT to VIN) fails, and so does a new capacitor nobody listed.  Nets are the
                  short names (no sheet path).  Non-GND pairs carry the reason.
  soft-start CT   the load switch's CT capacitor goes from the CT pin to the switch's VIN net (TPS22917 pin table
                  and 9.3.2); a CT cap to GND is reported as such.
"""

CAP_NETS = {
    "main-board": {
        "C1": ("+12V", "GND"), "C2": ("+12V", "GND"), "C3": ("+12V", "GND"), "C4": ("+12V", "GND"),
        "C5": ("BUCK_BST", "BUCK_SW"),          # TPS54202 bootstrap: BOOT to SW
        "C6": ("+5V_BUCK", "GND"), "C7": ("+5V_BUCK", "GND"), "C8": ("+5V", "GND"), "C9": ("+5V", "GND"),
        "C10": ("+3V3", "GND"), "C11": ("+3V3", "GND"), "C12": ("+5V", "GND"), "C13": ("+3V3A", "GND"),
        "C14": ("+3V3A", "GND"), "C15": ("+3V3", "GND"), "C16": ("+3V3", "GND"), "C17": ("+3V3", "GND"),
        "C18": ("+3V3", "GND"), "C19": ("+3V3", "GND"), "C20": ("+3V3", "GND"), "C21": ("+3V3A", "GND"),
        "C22": ("+3V3A", "GND"), "C23": ("NRST", "GND"), "C24": ("HSE_IN", "GND"), "C25": ("HSE_OUT", "GND"),
        "C26": ("USB_SHIELD", "GND"), "C27": ("VBUS", "GND"),
        "C28": ("+12V", "GND"), "C29": ("+12V", "GND"), "C30": ("+12V", "GND"),
        "C31": ("+12V", "TMC_VCP"),             # TMC2209 charge-pump tank: VCP to VS
        "C32": ("TMC_CPI", "TMC_CPO"),          # TMC2209 charge-pump flying cap
        "C33": ("TMC_5V", "GND"), "C34": ("+3V3", "GND"), "C35": ("LIM_TOP", "GND"), "C36": ("LIM_BOT", "GND"),
        "C37": ("+3V3", "GND"), "C38": ("+3V3A", "GND"), "C39": ("+3V3A", "GND"), "C40": ("+3V3", "GND"),
        "C41": ("LC_N", "LC_P"),                # ADS1220 differential input filter
        "C42": ("HALL_ADC", "GND"), "C43": ("NTC_ADC", "GND"),
        "C44": ("VIN_F", "GND"), "C45": ("VIN_F", "GND"),
        "C46": ("EF_DVDT", "EF_RTN"),           # TPS26600 dVdT to RTN (the protected return)
        "C47": ("+12V", "GND"),
        "C48": ("USB_CT", "VBUS"),              # TPS22917 CT to VIN (not GND)
    },
}

# load switch: ref, CT pin, VIN pin
SOFT_START = {"main-board": ("U9", "4", "1")}


def short(net):
    return net.rsplit("/", 1)[-1]


def cap_net_errors(caps, expect):
    """caps: ref -> iterable of pad nets (full or short names); expect: ref -> net pair.
    Returns a list of messages, one per wrong, missing or unlisted capacitor."""
    errs = []
    for ref in sorted(caps):
        got = sorted({short(n) for n in caps[ref] if n})
        want = expect.get(ref)
        if want is None:
            errs.append(f"{ref} on {'/'.join(got)}: not in CAP_NETS (tools/check_rules.py): list its intended nets")
        elif got != sorted(want):
            errs.append(f"{ref} on {'/'.join(got)}, expected {'/'.join(sorted(want))}")
    for ref in sorted(set(expect) - set(caps)):
        errs.append(f"{ref} listed in CAP_NETS but not on the board")
    return errs


def ct_cap(caps, ct_net, vin_net):
    """(ref, None) for the CT capacitor from ct_net to vin_net, or (None, message)"""
    ct_net, vin_net = short(ct_net), short(vin_net)
    found = None
    for ref, nets in caps.items():
        n = {short(x) for x in nets if x}
        if ct_net not in n:
            continue
        if n == {ct_net, vin_net}:
            found = ref
        else:
            return None, f"{ref} on CT net {ct_net} goes to {'/'.join(sorted(n - {ct_net})) or 'nothing'}, not VIN {vin_net}"
    if found is None:
        return None, f"no CT capacitor from {ct_net} to VIN {vin_net}"
    return found, None
