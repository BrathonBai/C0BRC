import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import hid


class HidTests(unittest.TestCase):
    def test_report_map_has_keyboard_and_consumer_reports(self):
        self.assertIn(bytes([0x85, 0x01]), hid.BLE_REPORT_MAP)
        self.assertIn(bytes([0x85, 0x02]), hid.BLE_REPORT_MAP)
        self.assertEqual(hid.BLE_REPORT_MAP[-1], 0xC0)
        self.assertGreater(len(hid.BLE_REPORT_MAP), 80)

    def test_single_keys(self):
        self.assertEqual(hid.parse_tap("UP"), hid.HidTap("key", 0x52))
        self.assertEqual(hid.parse_tap("z"), hid.HidTap("key", 0x1D))
        self.assertEqual(hid.parse_tap("KEY_C"), hid.HidTap("key", 0x06))
        self.assertEqual(hid.parse_tap("SPACE"), hid.HidTap("key", 0x2C))

    def test_modified_keys(self):
        self.assertEqual(hid.parse_tap("Shift+N"), hid.HidTap("key", 0x11, hid.MOD_LSHIFT))
        self.assertEqual(
            hid.parse_tap("ctrl+alt+delete"),
            hid.HidTap("key", 0x4C, hid.MOD_LCTRL | hid.MOD_LALT),
        )
        self.assertEqual(hid.parse_tap("CMD+Q"), hid.HidTap("key", 0x14, hid.MOD_LGUI))
        self.assertEqual(hid.parse_tap("SHIFT+."),
                         hid.HidTap("key", 0x37, hid.MOD_LSHIFT))
        self.assertEqual(hid.parse_tap("SHIFT+,"),
                         hid.HidTap("key", 0x36, hid.MOD_LSHIFT))

    def test_consumer_aliases(self):
        self.assertEqual(hid.parse_tap("PLAY_PAUSE"), hid.HidTap("consumer", 0x00CD))
        self.assertEqual(hid.parse_tap("CONSUMER_NEXT"), hid.HidTap("consumer", 0x00B5))
        self.assertEqual(hid.parse_tap("CONSUMER_PREV"), hid.HidTap("consumer", 0x00B6))
        self.assertEqual(hid.parse_tap("volume_up"), hid.HidTap("consumer", 0x00E9))

    def test_none_means_no_binding(self):
        for value in (None, "", "  ", "NONE", "none", "-"):
            self.assertIsNone(hid.parse_tap(value))

    def test_invalid_bindings_raise(self):
        for value in ("HYPER+X", "SHIFT+NOTAKEY", "CTRL+", "NOPE", "A+B"):
            with self.assertRaises(ValueError, msg=value):
                hid.parse_tap(value)

    def test_report_payloads(self):
        keyboard = hid.parse_tap("SHIFT+N")
        self.assertEqual(keyboard.keyboard_report(), bytes([0x02, 0, 0x11, 0, 0, 0, 0, 0]))
        self.assertEqual(len(keyboard.keyboard_report()), 8)
        consumer = hid.parse_tap("PLAY_PAUSE")
        self.assertEqual(consumer.consumer_report(), bytes([0xCD, 0x00]))
        self.assertEqual(hid.EMPTY_KEYBOARD_REPORT, bytes(8))
        self.assertEqual(hid.EMPTY_CONSUMER_REPORT, bytes(2))
        with self.assertRaises(ValueError):
            keyboard.consumer_report()
        with self.assertRaises(ValueError):
            consumer.keyboard_report()

    def test_humanize(self):
        self.assertEqual(hid.humanize_tap(hid.parse_tap("Z")), "Z")
        self.assertEqual(hid.humanize_tap(hid.parse_tap("SHIFT+P")), "Shift+P")
        self.assertEqual(hid.humanize_tap(hid.parse_tap("PLAY_PAUSE")), "Play/Pause")
        self.assertEqual(hid.humanize_tap(hid.parse_tap("PAGEDOWN")), "Pgdown")
        self.assertEqual(hid.humanize_tap(hid.parse_tap("SHIFT+.")), "Shift+.")
        self.assertEqual(hid.humanize_tap(hid.parse_tap("SHIFT+,")), "Shift+,")
        self.assertEqual(hid.humanize_tap(hid.parse_tap("SHIFT+RIGHT")), "Shift+Right")
        self.assertEqual(hid.humanize_tap(None), "—")


if __name__ == "__main__":
    unittest.main()
