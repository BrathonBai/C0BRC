"""CardputerZero screen/keyboard access, kept deliberately small.

The layout numbers and framebuffer pan call follow the working apps in this
workspace (320x170 RGB565 fbdev; TCA8418 evdev keyboard).  Preview tools and
unit tests never open a device node.
"""

from __future__ import annotations

import os
import select
import struct
import time
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

try:  # Linux device only
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

W, H = 320, 170
FBIOGET_VSCREENINFO = 0x4600
FBIOPUT_VSCREENINFO = 0x4601
FBIOPAN_DISPLAY = 0x460A
FB_VAR_SIZE = 160
_EV_KEY = 1
_EVENT_FMT = "llHHi"
_EVENT_SIZE = struct.calcsize(_EVENT_FMT)
_EVIOCGRAB = 0x40044590

# Linux evdev codes used by the built-in TCA8418 keyboard.
_KEYMAP = {
    1: "esc", 14: "backspace", 15: "tab", 28: "enter", 57: " ",
    103: "up", 105: "left", 106: "right", 108: "down",
    102: "home", 107: "end", 104: "pageup", 109: "pagedown",
}
for _i, _digits in enumerate("1234567890"):
    _KEYMAP[2 + _i] = _digits
for _base, _letters in ((16, "qwertyuiop"), (30, "asdfghjkl"), (44, "zxcvbnm")):
    for _i, _ch in enumerate(_letters):
        _KEYMAP[_base + _i] = _ch


def find_fb() -> str:
    env = os.environ.get("C0_REMOTE_FB") or os.environ.get("CZ_FB")
    if env:
        return env
    for idx in range(4):
        base = Path(f"/sys/class/graphics/fb{idx}")
        try:
            size = (base / "virtual_size").read_text().strip()
            bpp = int((base / "bits_per_pixel").read_text().strip())
        except (OSError, ValueError):
            continue
        if size == f"{W},{H}" and bpp == 16:
            return f"/dev/fb{idx}"
    return "/dev/fb0"


def _numpy_packer():
    try:
        import numpy as np
    except Exception:  # noqa: BLE001 - optional performance helper
        return None

    def pack(img: Image.Image) -> bytes:
        a = np.asarray(img.convert("RGB"), dtype=np.uint16)
        v = ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)
        return v.astype("<u2").tobytes()

    return pack


def _pure_packer(img: Image.Image) -> bytes:
    src = img.convert("RGB").tobytes()
    out = bytearray((len(src) // 3) * 2)
    j = 0
    for i in range(0, len(src), 3):
        r, g, b = src[i], src[i + 1], src[i + 2]
        v = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
        out[j] = v & 0xFF
        out[j + 1] = v >> 8
        j += 2
    return bytes(out)


_pack_rgb565 = _numpy_packer() or _pure_packer


def to_rgb565(img: Image.Image) -> bytes:
    return _pack_rgb565(img)


class Screen:
    """Write full 320x170 frames to the CardputerZero framebuffer."""

    def __init__(self, path: Optional[str] = None):
        self.path = path or find_fb()
        self._var: Optional[bytes] = None
        self.fb = None
        try:
            self.fb = open(self.path, "r+b", buffering=0)
            buf = bytearray(FB_VAR_SIZE)
            fcntl.ioctl(self.fb.fileno(), FBIOGET_VSCREENINFO, buf)
            self._var = bytes(buf)
            fcntl.ioctl(self.fb.fileno(), FBIOPUT_VSCREENINFO, bytearray(self._var))
        except (OSError, AttributeError, TypeError):
            self.close()
            raise

    @property
    def ok(self) -> bool:
        return self.fb is not None

    def show(self, img: Image.Image) -> None:
        if self.fb is None:
            return
        data = to_rgb565(img)
        try:
            self.fb.seek(0)
            self.fb.write(data)
            if self._var:
                fcntl.ioctl(self.fb.fileno(), FBIOPAN_DISPLAY, bytearray(self._var))
        except OSError:
            pass

    def close(self) -> None:
        if self.fb is not None:
            try:
                self.fb.close()
            finally:
                self.fb = None


def _find_keyboard_paths() -> List[str]:
    env = os.environ.get("C0_REMOTE_KBD")
    if env:
        return [p for p in env.split(":") if p]
    preferred = "/dev/input/cardputer-zero-internal"
    if os.path.exists(preferred):
        return [preferred]
    for idx in range(0, 16):
        event = Path(f"/dev/input/event{idx}")
        try:
            name = (Path(f"/sys/class/input/event{idx}/device/name")).read_text().lower()
        except OSError:
            continue
        if "tca8418" in name:
            return [str(event)]
    return []


class Keyboard:
    """Non-blocking read of press/release events from the built-in keypad.

    Release events are needed for the hold-Esc-to-exit gesture.  The keypad is
    grabbed while the app is in front so APPLaunch does not also consume keys.
    """

    def __init__(self, paths: Optional[List[str]] = None, grab: bool = True):
        self.paths = list(paths) if paths is not None else _find_keyboard_paths()
        self.fds: List[int] = []
        self.grabbed = False
        self._pending = b""
        for path in self.paths:
            try:
                self.fds.append(os.open(path, os.O_RDONLY | os.O_NONBLOCK))
            except OSError:
                continue
        if grab:
            self.grab()

    def grab(self) -> bool:
        if self.grabbed or not self.fds:
            return self.grabbed
        try:
            fcntl.ioctl(self.fds[0], _EVIOCGRAB, 1)
            self.grabbed = True
        except (OSError, AttributeError):
            self.grabbed = False
        return self.grabbed

    def retry_grab(self) -> bool:
        return self.grab() if not self.grabbed else True

    def read_events(self, timeout: float = 0.0) -> List[Tuple[str, int]]:
        """Return [(key name, 1 press / 0 release)]; auto-repeat is ignored."""
        if not self.fds:
            if timeout:
                time.sleep(timeout)
            return []
        events: List[Tuple[str, int]] = []
        try:
            ready, _, _ = select.select(self.fds, [], [], timeout)
        except (OSError, ValueError):
            return events
        for fd in ready:
            try:
                chunk = os.read(fd, _EVENT_SIZE * 64)
            except (OSError, BlockingIOError):
                continue
            # A short read is unusual for evdev, but keeping the remainder
            # makes event parsing safe if one ever happens.
            data = self._pending + chunk
            usable = len(data) - (len(data) % _EVENT_SIZE)
            self._pending = data[usable:]
            for off in range(0, usable, _EVENT_SIZE):
                _s, _us, etype, code, value = struct.unpack_from(_EVENT_FMT, data, off)
                if etype == _EV_KEY and value in (0, 1) and code in _KEYMAP:
                    events.append((_KEYMAP[code], value))
        return events

    def close(self) -> None:
        if self.fds and self.grabbed:
            try:
                fcntl.ioctl(self.fds[0], _EVIOCGRAB, 0)
            except (OSError, AttributeError):
                pass
        for fd in self.fds:
            try:
                os.close(fd)
            except OSError:
                pass
        self.fds = []
        self.grabbed = False


# Runtime CJK and monospace fonts.  The first existing file wins.  The
# Windows entries are for the desktop preview tool, not for the device.
_CJK_REGULAR = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/APPLaunch/share/font/AlibabaPuHuiTi-3-55-Regular.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
)
_CJK_BOLD = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Bold.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/APPLaunch/share/font/AlibabaPuHuiTi-3-55-Regular.ttf",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
)
_MONO = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/consolab.ttf",
)
_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    if path.lower().endswith(".ttc"):
        for index in (2, 0, 1):  # face 2 is Simplified Chinese on Noto CJK
            try:
                return ImageFont.truetype(path, size, index=index)
            except Exception:  # noqa: BLE001
                continue
    return ImageFont.truetype(path, size)


def _first_font(paths: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    env = os.environ.get("C0_REMOTE_FONT")
    candidates = ((env,) if env and paths is not _MONO else ()) + paths
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        key = (path, size)
        if key not in _font_cache:
            try:
                _font_cache[key] = _load_font(path, size)
            except Exception:  # noqa: BLE001
                continue
        return _font_cache[key]
    return ImageFont.load_default()


def cjk(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return _first_font(_CJK_BOLD if bold else _CJK_REGULAR, size)


def mono(size: int) -> ImageFont.FreeTypeFont:
    return _first_font(_MONO, size)


def text_width(draw: ImageDraw.ImageDraw, text: str, font) -> float:
    return draw.textlength(text, font=font)


def text(draw: ImageDraw.ImageDraw, xy, value: str, font, fill) -> None:
    draw.text(xy, value, font=font, fill=fill)


def text_right(draw: ImageDraw.ImageDraw, rx: float, y: float, value: str, font, fill) -> None:
    width = draw.textlength(value, font=font)
    draw.text((rx - width, y), value, font=font, fill=fill)


def text_center(draw: ImageDraw.ImageDraw, cx: float, y: float, value: str, font, fill) -> None:
    width = draw.textlength(value, font=font)
    draw.text((cx - width / 2, y), value, font=font, fill=fill)


def ellipsize(draw: ImageDraw.ImageDraw, value: str, font, max_width: float) -> str:
    if draw.textlength(value, font=font) <= max_width:
        return value
    ell = "…"
    if draw.textlength(ell, font=font) > max_width:
        return ""
    lo, hi = 0, len(value)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if draw.textlength(value[:mid] + ell, font=font) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return value[:lo] + ell

