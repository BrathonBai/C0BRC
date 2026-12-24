"""320x170 framebuffer interface for C0BRC."""

from __future__ import annotations

from typing import Mapping, Optional

from PIL import Image, ImageDraw

from device import W, H, cjk, mono, ellipsize, text, text_center, text_right
from hid import humanize_tap
from model import PROFILE_ORDER, Profile, UiState

BG = (10, 15, 23)
HEADER = (15, 22, 33)
PANEL = (19, 27, 40)
PANEL_HI = (25, 36, 53)
BORDER = (36, 48, 67)
INK = (242, 243, 238)
DIM = (138, 153, 174)
FAINT = (87, 102, 124)
MINT = (82, 221, 174)
GOLD = (255, 201, 92)
CORAL = (255, 104, 119)

KEY_X = {4: 49, 5: 105, 6: 161, 7: 217, 8: 273}
CARD_CENTERS = (KEY_X[4], KEY_X[5], KEY_X[6], KEY_X[7], KEY_X[8])
CARD_W = 50
CARD_Y = 137
CARD_H = 30

TILES = (
    ("previous", "F", 0, 0),
    ("play_pause", "SPACE", 1, 0),
    ("next", "X", 2, 0),
    ("like", "L", 0, 1),
    ("favorite", "B", 1, 1),
)


def mix(a, b, t: float):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def _status(state: UiState) -> tuple[str, tuple[int, int, int]]:
    link = state.link
    if link.error:
        return "蓝牙异常", CORAL
    if link.ready:
        return "已连接", MINT
    if link.connected:
        return "正在连接", GOLD
    if link.pairing:
        return "可配对", GOLD
    return "未连接", DIM


def _hint(state: UiState, profile: Profile) -> str:
    link = state.link
    if state.view == "pairing":
        if link.error:
            return "R 重试"
        if link.ready:
            return "已就绪"
        if link.pairing:
            return "等待手机确认"
        return "Enter 配对"
    if link.ready:
        return ellipsize_now(f"{link.device_name}" if link.device_name else "HID 就绪", 130)
    if link.connected:
        return "等待 HID 初始化"
    if link.pairing:
        return "等待配对"
    return "按 8 连接"


_ellipsize_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
_ellipsize_font = cjk(9)


def ellipsize_now(value: str, max_width: float) -> str:
    return ellipsize(_ellipsize_draw, value, _ellipsize_font, max_width)


def _draw_header(d: ImageDraw.ImageDraw, state: UiState, profile: Profile) -> None:
    d.rectangle([0, 0, W, 20], fill=HEADER)
    accent = profile.accent if state.view == "main" else MINT
    d.rounded_rectangle([8, 4, 22, 16], radius=4, fill=mix(BG, accent, 0.20),
                        outline=mix(BG, accent, 0.60), width=1)
    d.polygon([(13, 7), (13, 14), (19, 10.5)], fill=accent)
    text(d, (28, 3), "C0BRC", cjk(11, bold=True), INK)
    status, color = _status(state)
    font = cjk(9)
    pill_w = int(d.textlength(status, font=font)) + 24
    x0 = W - 8 - pill_w
    d.rounded_rectangle([x0, 3, W - 8, 17], radius=7, fill=mix(HEADER, color, 0.13),
                        outline=mix(HEADER, color, 0.42), width=1)
    d.ellipse([x0 + 7, 8, x0 + 12, 13], fill=color)
    text(d, (x0 + 15, 4), status, font, color)


def _draw_context(d: ImageDraw.ImageDraw, state: UiState, profile: Profile,
                  hold_text: Optional[str]) -> None:
    accent = profile.accent if state.view == "main" else MINT
    name = profile.name if state.view == "main" else "蓝牙连接"
    name_font = cjk(16, bold=True)
    title = ellipsize(d, name, name_font, 136)
    d.rounded_rectangle([9, 25, 12, 39], radius=1, fill=accent)
    text(d, (17, 21), title, name_font, accent)
    left = 17 + int(d.textlength(title, font=name_font)) + 10
    right_text = hold_text or state.toast or _hint(state, profile)
    color = INK if (state.toast or hold_text) else DIM
    font = cjk(9)
    right_text = ellipsize(d, right_text, font, W - 9 - left)
    if right_text:
        text_right(d, W - 9, 25, right_text, font, color)


def _draw_tile(d: ImageDraw.ImageDraw, profile: Profile, state: UiState,
               action: str, key_label: str, x: int, y: int, w: int, h: int,
               compact: bool = False) -> None:
    accent = profile.accent
    label = profile.label(action)
    tap = profile.tap(action)
    enabled = tap is not None
    tap_label = humanize_tap(tap) if enabled else "不支持"
    tile_accent = accent
    flashed = state.feedback == action
    flash_ok = state.feedback_ok
    if flashed:
        fill = mix(PANEL, tile_accent if flash_ok else CORAL, 0.18)
        outline = tile_accent if flash_ok else CORAL
        outline_width = 2
    else:
        fill = PANEL
        outline = BORDER
        outline_width = 1
    d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=8, fill=fill,
                        outline=outline, width=outline_width)
    # Key badge (physical key on the CardputerZero).
    key_font = mono(8)
    kw = int(d.textlength(key_label, font=key_font)) + 12
    d.rounded_rectangle([x + 7, y + 5, x + 7 + kw, y + 19], radius=4,
                        fill=PANEL_HI, outline=mix(PANEL_HI, tile_accent, 0.35), width=1)
    text_center(d, x + 7 + kw / 2, y + 6, key_label, key_font,
                INK if enabled else DIM)
    if compact:
        # No room for the "what gets transmitted" hint in the half-width
        # speed tiles; an × marks an unsupported action instead.
        if not enabled:
            text_right(d, x + w - 6, y + 6, "×", mono(8), FAINT)
        label_font = cjk(11, bold=True)
    else:
        # The HID key that will be transmitted (for checking shortcuts at
        # a glance).  The leading arrow makes clear this is an output, not a
        # physical c0 key.
        small_font = cjk(8)
        shown_tap = ("→ " + tap_label) if enabled else tap_label
        hint = ellipsize(d, shown_tap, small_font, w - (7 + kw + 10) - 7)
        if hint:
            text_right(d, x + w - 7, y + 7, hint, small_font,
                       (mix(PANEL, tile_accent, 0.8) if enabled else FAINT))
        label_font = cjk(12, bold=True)
    shown_label = ellipsize(d, label, label_font, w - 14)
    text(d, (x + 7, y + 21), shown_label, label_font, INK if enabled else FAINT)


def _draw_main_tiles(d: ImageDraw.ImageDraw, profile: Profile, state: UiState) -> None:
    for action, key_label, col, row in TILES:
        x = 8 + col * 102
        y = 45 + row * 42
        _draw_tile(d, profile, state, action, key_label, x, y, 98, 38)
    # The old third tile in row two duplicated the bottom "8 connection"
    # selector.  That space now holds two half-width speed tiles: A = slower,
    # S = faster.  The bottom selector remains the single entry to pairing.
    sx, sy = 8 + 2 * 102, 45 + 42
    _draw_tile(d, profile, state, "speed_down", "A", sx, sy, 47, 38, compact=True)
    _draw_tile(d, profile, state, "speed_up", "S", sx + 51, sy, 47, 38, compact=True)


def _draw_pairing(d: ImageDraw.ImageDraw, state: UiState, profile: Profile) -> None:
    link = state.link
    d.rounded_rectangle([8, 45, 311, 126], radius=9, fill=PANEL, outline=BORDER, width=1)
    if link.error:
        text(d, (18, 51), "蓝牙启动失败", cjk(13, bold=True), CORAL)
        msg = ellipsize(d, link.error, cjk(9), 278)
        text(d, (18, 73), msg, cjk(9), INK)
        text(d, (18, 91), "请确认系统蓝牙已开启，然后按 R 重试。", cjk(9), DIM)
        text(d, (18, 108), "Esc 返回 · 长按 Esc 退出", cjk(8), FAINT)
        return
    if link.ready:
        text(d, (18, 51), "已连接", cjk(14, bold=True), MINT)
        name = link.device_name or "iPhone / iPad"
        text_right(d, 302, 54, ellipsize(d, name, cjk(10), 172), cjk(10), INK)
        text(d, (18, 73), "现在可以在手机上打开视频 App，", cjk(10), INK)
        text(d, (18, 87), "再按 4–7 选择对应平台配置。", cjk(10), INK)
        text(d, (18, 108), "按 8 查看连接状态 · 长按 Esc 退出", cjk(8), FAINT)
        return
    if link.pairing:
        text(d, (18, 51), "等待配对", cjk(13, bold=True), GOLD)
        rem = max(0, int(link.pairing_remaining))
        text_right(d, 302, 50, f"{rem // 60:02d}:{rem % 60:02d}", mono(14), GOLD)
        name_font = mono(10)
        name = "C0 Video Remote"
        nw = int(d.textlength(name, font=name_font)) + 18
        d.rounded_rectangle([18, 70, 18 + nw, 87], radius=5, fill=PANEL_HI,
                            outline=mix(PANEL, GOLD, 0.45), width=1)
        text(d, (27, 71), name, name_font, INK)
        if link.passkey is not None:
            code = f"{int(link.passkey):06d}"
            if len(code) == 6:
                code = code[:3] + " " + code[3:]
            text_right(d, 302, 68, "配对码", cjk(8), DIM)
            text_right(d, 302, 76, code, mono(14), INK)
        else:
            text_right(d, 302, 72, "在蓝牙列表中选择它", cjk(9), DIM)
        text(d, (18, 91), "1. iPhone/iPad 打开 设置 → 蓝牙", cjk(9), INK)
        text(d, (18, 103), "2. 点选 C0 Video Remote 并确认配对", cjk(9), INK)
        text(d, (18, 115), "Esc 返回 · 长按 Esc 退出", cjk(7), FAINT)
        return
    text(d, (18, 51), "未连接", cjk(13, bold=True), INK)
    text_right(d, 302, 54, "等待 3 分钟配对窗口", cjk(8), DIM)
    text(d, (18, 73), "按 Enter 开启配对，让 iPhone / iPad 找到它。", cjk(10), INK)
    text(d, (18, 89), "配对后在手机“设置 → 蓝牙”选择 C0 Video Remote。", cjk(8), DIM)
    text(d, (18, 108), "Esc 返回 · 长按 Esc 退出", cjk(8), FAINT)


def _draw_platform_bar(d: ImageDraw.ImageDraw, profiles: Mapping[str, Profile],
                       state: UiState) -> None:
    d.rectangle([0, 131, W, H], fill=(8, 13, 20))
    d.line([(0, 131), (W, 131)], fill=(22, 32, 46), width=1)
    items = [(key, str(profiles[key].number), profiles[key].name, profiles[key].accent)
             for key in PROFILE_ORDER]
    items.append(("pair", "8", "连接", MINT))
    for cx, (key, number, name, accent) in zip(CARD_CENTERS, items):
        active = (key == state.profile_key and state.view == "main") or (
            key == "pair" and state.view == "pairing")
        x0, x1 = cx - CARD_W // 2, cx + CARD_W // 2
        if active:
            d.rounded_rectangle([x0, CARD_Y, x1, CARD_Y + CARD_H], radius=6,
                                fill=accent, outline=mix(accent, (255, 255, 255), 0.25), width=1)
            number_color, name_color = mix(accent, BG, 0.55), BG
        else:
            d.rounded_rectangle([x0, CARD_Y, x1, CARD_Y + CARD_H], radius=6,
                                fill=PANEL, outline=BORDER, width=1)
            number_color, name_color = FAINT, INK
        text_center(d, cx, CARD_Y + 3, number, mono(7), number_color)
        name_font = cjk(10, bold=True) if len(name) <= 2 else cjk(9, bold=True)
        text_center(d, cx, CARD_Y + 14, name, name_font, name_color)


def render(profiles: Mapping[str, Profile], state: UiState,
           hold_text: Optional[str] = None) -> Image.Image:
    """Render one full-screen frame at the device-native 320x170 size."""

    profile = profiles[state.profile_key]
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    _draw_header(d, state, profile)
    _draw_context(d, state, profile, hold_text)
    if state.view == "main":
        _draw_main_tiles(d, profile, state)
    else:
        _draw_pairing(d, state, profile)
    _draw_platform_bar(d, profiles, state)
    return img
