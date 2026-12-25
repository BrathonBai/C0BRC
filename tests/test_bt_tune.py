import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import bt_tune


class BtTuneTests(unittest.TestCase):
    def test_parse_encrypted_le_peripheral_handle(self):
        output = (
            "Connections:\n"
            "\t> LE B0:E5:F9:EA:4A:28 handle 64 state 1 lm PERIPHERAL AUTH ENCRYPT \n"
        )
        self.assertEqual(bt_tune.parse_le_handles(output), [64])

    def test_ignore_central_and_unencrypted_connections(self):
        output = (
            "Connections:\n"
            "\t> LE AA:BB:CC:DD:EE:FF handle 10 state 1 lm CENTRAL ENCRYPT\n"
            "\t> LE 11:22:33:44:55:66 handle 11 state 1 lm PERIPHERAL\n"
            "\t> LE 77:88:99:AA:BB:CC handle 12 state 1 lm PERIPHERAL AUTH ENCRYPT \n"
        )
        self.assertEqual(bt_tune.parse_le_handles(output), [12])

    def test_lecup_command_is_15ms_zero_latency(self):
        cmd = bt_tune.build_lecup_command("/usr/bin/hcitool", 64)
        self.assertEqual(cmd[:3], ["/usr/bin/hcitool", "lecup", "--handle"])
        self.assertEqual(cmd[3], "0x0040")
        for key, value in (("--min", "12"), ("--max", "12"),
                           ("--latency", "0"), ("--timeout", "600")):
            self.assertEqual(cmd[cmd.index(key) + 1], value)

    def test_tuning_can_be_disabled(self):
        with patch.dict(os.environ, {"C0BRC_BT_TUNE": "off"}):
            self.assertFalse(bt_tune.tuning_enabled())
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("C0BRC_BT_TUNE", None)
            self.assertTrue(bt_tune.tuning_enabled())


if __name__ == "__main__":
    unittest.main()
