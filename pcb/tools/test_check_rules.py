#!/usr/bin/env python3
"""Regression tests for tools/check_rules.py (no KiCad needed): python3 tools/test_check_rules.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_rules import CAP_NETS, cap_net_errors, ct_cap  # noqa: E402

EXPECT = CAP_NETS["main-board"]


def board(**over):
    caps = {ref: [f"/X/{a}", b] for ref, (a, b) in EXPECT.items()}
    caps.update(over)
    return caps


class CapNets(unittest.TestCase):
    def test_current_intent_passes(self):
        self.assertEqual(cap_net_errors(board(), EXPECT), [])

    def test_grounded_ct_fails(self):
        # rev 0.3 as first reviewed: C48 from CT to GND
        caps = board(C48=["/MCU/USB_CT", "GND"])
        errs = cap_net_errors(caps, EXPECT)
        self.assertEqual(len(errs), 1)
        self.assertIn("C48", errs[0])
        ref, msg = ct_cap(caps, "/MCU/USB_CT", "/MCU/VBUS")
        self.assertIsNone(ref)
        self.assertIn("GND", msg)

    def test_ct_to_vin_found(self):
        self.assertEqual(ct_cap(board(), "/MCU/USB_CT", "/MCU/VBUS"), ("C48", None))

    def test_missing_ct(self):
        caps = board()
        del caps["C48"]
        self.assertEqual(ct_cap(caps, "USB_CT", "VBUS")[0], None)

    def test_decoupling_on_wrong_rail(self):
        errs = cap_net_errors(board(C22=["+3V3", "GND"]), EXPECT)     # VREF+ cap on the digital rail
        self.assertEqual(len(errs), 1)
        self.assertIn("C22", errs[0])

    def test_unlisted_and_removed_caps(self):
        caps = board(C99=["+3V3", "GND"])
        del caps["C5"]
        errs = cap_net_errors(caps, EXPECT)
        self.assertTrue(any("C99" in e and "not in CAP_NETS" in e for e in errs))
        self.assertTrue(any("C5" in e and "not on the board" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
