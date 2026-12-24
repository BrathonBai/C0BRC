"""HID data for C0BRC.

The remote exposes one Bluetooth LE HOGP (HID over GATT) keyboard report and
one Consumer Control report.  Keys are sent as a single press + release;
there is no mouse or absolute pointer support.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# USB HID modifier bits (Keyboard/Keypad page).
MOD_LCTRL = 0x01
MOD_LSHIFT = 0x02
MOD_LALT = 0x04
MOD_LGUI = 0x08
MOD_RCTRL = 0x10
MOD_RSHIFT = 0x20
MOD_RALT = 0x40
MOD_RGUI = 0x80

# Combined report map used by the BLE HOGP service:
#   Report ID 1: 8-byte keyboard input + 1-byte LED output
#   Report ID 2: 2-byte Consumer Control input
# Report IDs are carried by the 0x2908 Report Reference descriptors, so the
# notification payload itself starts with the modifier byte, not the report ID.
BLE_REPORT_MAP = bytes([
    # --- Report ID 1: keyboard ---
    0x05, 0x01,        # Usage Page (Generic Desktop)
    0x09, 0x06,        # Usage (Keyboard)
    0xA1, 0x01,        # Collection (Application)
    0x85, 0x01,        #   Report ID (1)
    0x05, 0x07,        #   Usage Page (Keyboard/Keypad)
    0x19, 0xE0,        #   Usage Minimum (224)
    0x29, 0xE7,        #   Usage Maximum (231)
    0x15, 0x00,        #   Logical Minimum (0)
    0x25, 0x01,        #   Logical Maximum (1)
    0x75, 0x01,        #   Report Size (1)
    0x95, 0x08,        #   Report Count (8)
    0x81, 0x02,        #   Input (Data, Var, Abs)
    0x95, 0x01,        #   Report Count (1)
    0x75, 0x08,        #   Report Size (8)
    0x81, 0x01,        #   Input (Const)
    0x95, 0x05,        #   Report Count (5)
    0x75, 0x01,        #   Report Size (1)
    0x05, 0x08,        #   Usage Page (LEDs)
    0x19, 0x01,        #   Usage Minimum (Num Lock)
    0x29, 0x05,        #   Usage Maximum (Kana)
    0x91, 0x02,        #   Output (Data, Var, Abs)
    0x95, 0x01,        #   Report Count (1)
    0x75, 0x03,        #   Report Size (3)
    0x91, 0x01,        #   Output (Const)
    0x95, 0x06,        #   Report Count (6)
    0x75, 0x08,        #   Report Size (8)
    0x15, 0x00,        #   Logical Minimum (0)
    0x25, 0x65,        #   Logical Maximum (101)
    0x05, 0x07,        #   Usage Page (Keyboard/Keypad)
    0x19, 0x00,        #   Usage Minimum (0)
    0x29, 0x65,        #   Usage Maximum (101)
    0x81, 0x00,        #   Input (Data, Array, Abs)
    0xC0,              # End Collection

    # --- Report ID 2: Consumer Control ---
    0x05, 0x0C,        # Usage Page (Consumer)
    0x09, 0x01,        # Usage (Consumer Control)
    0xA1, 0x01,        # Collection (Application)
    0x85, 0x02,        #   Report ID (2)
    0x15, 0x00,        #   Logical Minimum (0)
    0x26, 0xFF, 0x03,  #   Logical Maximum (0x03FF)
    0x19, 0x00,        #   Usage Minimum (0)
    0x2A, 0xFF, 0x03,  #   Usage Maximum (0x03FF)
    0x75, 0x10,        #   Report Size (16)
    0x95, 0x01,        #   Report Count (1)
    0x81, 0x00,        #   Input (Data, Array, Abs)
    0xC0,              # End Collection
])

EMPTY_KEYBOARD_REPORT = bytes(8)
EMPTY_CONSUMER_REPORT = bytes(2)

# Keyboard/Keypad usages (HID usage page 0x07).
KEY_USAGES = {
    "A": 0x04, "B": 0x05, "C": 0x06, "D": 0x07, "E": 0x08,
    "F": 0x09, "G": 0x0A, "H": 0x0B, "I": 0x0C, "J": 0x0D,
    "K": 0x0E, "L": 0x0F, "M": 0x10, "N": 0x11, "O": 0x12,
    "P": 0x13, "Q": 0x14, "R": 0x15, "S": 0x16, "T": 0x17,
    "U": 0x18, "V": 0x19, "W": 0x1A, "X": 0x1B, "Y": 0x1C,
    "Z": 0x1D,
    "1": 0x1E, "2": 0x1F, "3": 0x20, "4": 0x21, "5": 0x22,
    "6": 0x23, "7": 0x24, "8": 0x25, "9": 0x26, "0": 0x27,
    "ENTER": 0x28, "ESC": 0x29, "BACKSPACE": 0x2A, "TAB": 0x2B,
    "SPACE": 0x2C, "CAPSLOCK": 0x39,
    "F1": 0x3A, "F2": 0x3B, "F3": 0x3C, "F4": 0x3D, "F5": 0x3E,
    "F6": 0x3F, "F7": 0x40, "F8": 0x41, "F9": 0x42, "F10": 0x43,
    "F11": 0x44, "F12": 0x45,
    "PRINTSCREEN": 0x46, "SCROLLLOCK": 0x47, "PAUSE": 0x48,
    "INSERT": 0x49, "HOME": 0x4A, "PAGEUP": 0x4B, "DELETE": 0x4C,
    "END": 0x4D, "PAGEDOWN": 0x4E, "RIGHT": 0x4F, "LEFT": 0x50,
    "DOWN": 0x51, "UP": 0x52,
    "MINUS": 0x2D, "EQUAL": 0x2E, "LEFTBRACKET": 0x2F,
    "RIGHTBRACKET": 0x30, "BACKSLASH": 0x31, "SEMICOLON": 0x33,
    "APOSTROPHE": 0x34, "GRAVE": 0x35, "COMMA": 0x36,
    "PERIOD": 0x37, "SLASH": 0x38,
}

# Punctuation typed without Shift on a US layout.  Shift+PERIOD is `>` and
# Shift+COMMA is `<`, which is how YouTube's speed shortcuts are documented.
PUNCT_USAGES = {
    "-": "MINUS", "=": "EQUAL", "[": "LEFTBRACKET", "]": "RIGHTBRACKET",
    "\\": "BACKSLASH", ";": "SEMICOLON", "'": "APOSTROPHE", "`": "GRAVE",
    ",": "COMMA", ".": "PERIOD", "/": "SLASH",
}

MODIFIER_USAGES = {
    "CTRL": MOD_LCTRL, "LCTRL": MOD_LCTRL, "RCTRL": MOD_RCTRL,
    "SHIFT": MOD_LSHIFT, "LSHIFT": MOD_LSHIFT, "RSHIFT": MOD_RSHIFT,
    "ALT": MOD_LALT, "LALT": MOD_LALT, "RALT": MOD_RALT,
    "GUI": MOD_LGUI, "CMD": MOD_LGUI, "META": MOD_LGUI,
    "LGUI": MOD_LGUI, "WIN": MOD_LGUI, "SUPER": MOD_LGUI,
    "RGUI": MOD_RGUI,
}

# Consumer page (0x0C) usages.  Accept a few aliases so a profiles.json
# override is easy to write without hunting for the constant names.
CONSUMER_USAGES = {
    "CONSUMER_PLAY_PAUSE": 0x00CD,
    "PLAY_PAUSE": 0x00CD,
    "MEDIA_PLAY_PAUSE": 0x00CD,
    "CONSUMER_NEXT": 0x00B5,
    "CONSUMER_SCAN_NEXT": 0x00B5,
    "CONSUMER_PREV": 0x00B6,
    "CONSUMER_SCAN_PREVIOUS": 0x00B6,
    "CONSUMER_VOLUME_UP": 0x00E9,
    "VOLUME_UP": 0x00E9,
    "CONSUMER_VOLUME_DOWN": 0x00EA,
    "VOLUME_DOWN": 0x00EA,
    "CONSUMER_MUTE": 0x00E2,
    "MUTE": 0x00E2,
}

_CONSUMER_REVERSE = {
    0x00CD: "Play/Pause",
    0x00B5: "Next",
    0x00B6: "Prev",
    0x00E9: "Vol+",
    0x00EA: "Vol-",
    0x00E2: "Mute",
}

_KEY_REVERSE = {
    usage: name for name, usage in KEY_USAGES.items()
}
_KEY_DISPLAY = {KEY_USAGES[name]: symbol for symbol, name in PUNCT_USAGES.items()}


@dataclass(frozen=True)
class HidTap:
    """One key tap: press, hold briefly, release (the BLE layer adds timing)."""

    kind: str                 # "key" or "consumer"
    usage: int
    modifiers: int = 0

    def __post_init__(self) -> None:
        if self.kind not in ("key", "consumer"):
            raise ValueError(f"unknown HID tap kind: {self.kind!r}")
        if not 0 <= self.usage <= (0xFFFF if self.kind == "consumer" else 0xFF):
            raise ValueError(f"HID usage out of range: {self.usage!r}")
        if self.kind == "consumer" and self.modifiers:
            raise ValueError("Consumer Control taps cannot carry keyboard modifiers")

    def keyboard_report(self) -> bytes:
        if self.kind != "key":
            raise ValueError("not a keyboard tap")
        return bytes([self.modifiers, 0x00, self.usage, 0, 0, 0, 0, 0])

    def consumer_report(self) -> bytes:
        if self.kind != "consumer":
            raise ValueError("not a Consumer Control tap")
        return int(self.usage).to_bytes(2, "little")


def _key_usage(token: str) -> Optional[int]:
    token = token.strip().upper()
    if token.startswith("KEY_"):
        token = token[4:]
    if token in KEY_USAGES:
        return KEY_USAGES[token]
    if token in PUNCT_USAGES:
        return KEY_USAGES[PUNCT_USAGES[token]]
    if len(token) == 1 and token.isalnum():
        return KEY_USAGES.get(token)
    return None


def parse_tap(spec: Optional[str]) -> Optional[HidTap]:
    """Parse a binding such as ``UP``, ``Shift+N``, ``Q`` or ``PLAY_PAUSE``.

    ``None``, an empty string and ``NONE`` all mean "no binding".  Invalid
    bindings raise ``ValueError``; callers loading a user override can report
    the message without crashing the remote.
    """

    if spec is None:
        return None
    text = str(spec).strip()
    if not text or text.upper() in ("NONE", "-"):
        return None
    upper = text.upper()
    if upper in CONSUMER_USAGES:
        return HidTap("consumer", CONSUMER_USAGES[upper])
    parts = [part.strip().upper() for part in text.split("+")]
    if any(not part for part in parts):
        raise ValueError(f"empty key in binding {spec!r}")
    mods = 0
    for token in parts[:-1]:
        if token not in MODIFIER_USAGES:
            raise ValueError(f"unknown modifier {token!r} in binding {spec!r}")
        mods |= MODIFIER_USAGES[token]
    last = parts[-1]
    usage = _key_usage(last)
    if usage is None:
        raise ValueError(f"unknown key {last!r} in binding {spec!r}")
    return HidTap("key", usage, mods)


def humanize_tap(tap: Optional[HidTap]) -> str:
    """Short human-readable label for UI, e.g. ``Z`` / ``Shift+N`` / ``Play/Pause``."""

    if tap is None:
        return "—"
    if tap.kind == "consumer":
        return _CONSUMER_REVERSE.get(tap.usage, f"Consumer 0x{tap.usage:04X}")
    names = []
    for token, bit in (("Ctrl", MOD_LCTRL), ("Shift", MOD_LSHIFT),
                       ("Alt", MOD_LALT), ("Cmd", MOD_LGUI)):
        if tap.modifiers & bit:
            names.append(token)
    key = _KEY_REVERSE.get(tap.usage)
    if key is None:
        key = f"0x{tap.usage:02X}"
    elif tap.usage in _KEY_DISPLAY:
        key = _KEY_DISPLAY[tap.usage]
    elif len(key) > 1:
        key = key.title().replace("Page", "Pg")
    return "+".join(names + [key])
