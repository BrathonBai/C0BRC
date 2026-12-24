"""Pure state/profiles for C0BRC.

No D-Bus, Pillow or Linux-only imports live here, so the platform profiles
and key handling can be unit-tested on any desktop.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Tuple

from hid import HidTap, humanize_tap, parse_tap

APP_ID = "c0-video-remote"
DEFAULT_CONFIG_DIR = Path.home() / ".config" / APP_ID

ACTION_ORDER = ("previous", "play_pause", "next", "like", "favorite",
                "speed_down", "speed_up")
ACTION_LABELS = {
    "previous": "上一条",
    "play_pause": "播放 / 暂停",
    "next": "下一条",
    "like": "点赞",
    "favorite": "收藏",
    "speed_down": "减速",
    "speed_up": "加速",
}
PROFILE_ORDER = ("douyin", "bilibili", "youtube", "generic")
PROFILE_NUMBERS = {"douyin": 4, "bilibili": 5, "youtube": 6, "generic": 7}
NUMBER_PROFILES = {str(n): key for key, n in PROFILE_NUMBERS.items()}

DEFAULT_SPECS = {
    "douyin": {
        "previous": "UP",
        "next": "DOWN",
        "play_pause": "SPACE",
        "like": "Z",
        "favorite": "C",
        "speed_down": "NONE",
        "speed_up": "NONE",
    },
    "bilibili": {
        "previous": "LEFT",
        "next": "RIGHT",
        "play_pause": "SPACE",
        # Q/E are desktop-web shortcuts only; the iPad HD app does not
        # reliably map them to Like/Favorite.  Keep them disabled until the
        # current iPad build is verified (or override in profiles.json).
        "like": "NONE",
        "favorite": "NONE",
        # Desktop Bilibili uses Shift+arrow for playback speed.  Test on the
        # target iPad build; override in profiles.json if it differs.
        "speed_down": "SHIFT+LEFT",
        "speed_up": "SHIFT+RIGHT",
    },
    "youtube": {
        # Official YouTube on iPad/desktop supports J/L for ±10 s.  Shift+P/N
        # (previous/next video) is a desktop-web shortcut only and is not the
        # default here because it does nothing in the iPad app.
        "previous": "J",
        "next": "L",
        "play_pause": "SPACE",
        "like": "NONE",
        "favorite": "NONE",
        "speed_down": "SHIFT+,",
        "speed_up": "SHIFT+.",
    },
    "generic": {
        "previous": "CONSUMER_PREV",
        "next": "CONSUMER_NEXT",
        "play_pause": "CONSUMER_PLAY_PAUSE",
        "like": "NONE",
        "favorite": "NONE",
        "speed_down": "NONE",
        "speed_up": "NONE",
    },
}

PROFILE_META = {
    "douyin": {
        "name": "抖音",
        "accent": (255, 74, 108),
        "labels": {
            "previous": "上一条", "next": "下一条",
            "play_pause": "播放 / 暂停", "like": "点赞", "favorite": "收藏",
            "speed_down": "减速", "speed_up": "加速",
        },
    },
    "bilibili": {
        "name": "B站",
        "accent": (71, 191, 255),
        "labels": {
            "previous": "后退 5 秒", "next": "快进 5 秒",
            "play_pause": "播放 / 暂停", "like": "点赞", "favorite": "收藏",
            "speed_down": "减速", "speed_up": "加速",
        },
    },
    "youtube": {
        "name": "YouTube",
        "accent": (255, 81, 81),
        "labels": {
            "previous": "后退 10 秒", "next": "快进 10 秒",
            "play_pause": "播放 / 暂停", "like": "点赞", "favorite": "收藏",
            "speed_down": "减速", "speed_up": "加速",
        },
    },
    "generic": {
        "name": "通用",
        "accent": (181, 162, 255),
        "labels": {
            "previous": "上一个", "next": "下一个",
            "play_pause": "播放 / 暂停", "like": "点赞", "favorite": "收藏",
            "speed_down": "减速", "speed_up": "加速",
        },
    },
}

# Physical action keys on the CardputerZero.  F/X are above/below each other;
# Space is the wide thumb key; L = Like, B = Bookmark.
ACTION_KEYS = {
    "f": "previous", "up": "previous",
    "x": "next", "down": "next",
    " ": "play_pause", "enter": "play_pause",
    "l": "like",
    "b": "favorite",
    "a": "speed_down",
    "s": "speed_up",
}


@dataclass(frozen=True)
class Profile:
    key: str
    number: int
    name: str
    accent: Tuple[int, int, int]
    labels: Mapping[str, str]
    taps: Mapping[str, Optional[HidTap]]

    def label(self, action: str) -> str:
        return self.labels.get(action, ACTION_LABELS.get(action, action))

    def tap(self, action: str) -> Optional[HidTap]:
        return self.taps.get(action)

    def supports(self, action: str) -> bool:
        return self.tap(action) is not None


def _make_profiles(specs: Mapping[str, Mapping[str, str]]) -> Dict[str, Profile]:
    result: Dict[str, Profile] = {}
    for key in PROFILE_ORDER:
        meta = PROFILE_META[key]
        taps = {action: parse_tap(specs[key].get(action)) for action in ACTION_ORDER}
        result[key] = Profile(
            key=key,
            number=PROFILE_NUMBERS[key],
            name=meta["name"],
            accent=tuple(meta["accent"]),
            labels=dict(meta["labels"]),
            taps=taps,
        )
    return result


DEFAULT_PROFILES = _make_profiles(DEFAULT_SPECS)


def load_profiles(path: Optional[Path] = None) -> Tuple[Dict[str, Profile], List[str]]:
    """Load defaults, then apply optional per-action overrides from profiles.json.

    File format: {"douyin": {"favorite": "S"}}.  Invalid entries are reported
    in the returned warnings and skipped, leaving the default in place.
    """

    warnings: List[str] = []
    profiles = {key: replace(p, labels=dict(p.labels), taps=dict(p.taps))
                for key, p in DEFAULT_PROFILES.items()}
    cfg = Path(path) if path is not None else DEFAULT_CONFIG_DIR / "profiles.json"
    if not cfg.exists():
        return profiles, warnings
    try:
        raw = json.loads(cfg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return profiles, [f"profiles.json 无法读取，使用内置映射：{exc}"]
    if not isinstance(raw, dict):
        return profiles, ["profiles.json 顶层必须是对象，已忽略"]
    for key, overrides in raw.items():
        if key not in profiles:
            warnings.append(f"未知平台 {key!r}，已忽略")
            continue
        if not isinstance(overrides, dict):
            warnings.append(f"{key}: 覆盖项必须是对象，已忽略")
            continue
        profile = profiles[key]
        taps = dict(profile.taps)
        for action, spec in overrides.items():
            if action not in ACTION_ORDER:
                warnings.append(f"{key}: 未知动作 {action!r}，已忽略")
                continue
            try:
                taps[action] = parse_tap(spec) if spec is not None else None
            except ValueError as exc:
                warnings.append(f"{key}.{action}: {exc}，保留默认值")
        profiles[key] = replace(profile, taps=taps)
    return profiles, warnings


@dataclass
class LinkSnapshot:
    connected: bool = False
    ready: bool = False
    consumer_ready: bool = False
    device_name: str = ""
    paired_count: int = 0
    pairing: bool = False
    pairing_remaining: int = 0
    passkey: Optional[int] = None
    error: str = ""


@dataclass(frozen=True)
class Effect:
    kind: str
    action: str = ""
    tap: Optional[HidTap] = None
    profile_key: str = ""
    message: str = ""


@dataclass
class UiState:
    profile_key: str
    view: str
    link: LinkSnapshot = field(default_factory=LinkSnapshot)
    toast: str = ""
    feedback: str = ""
    feedback_ok: bool = True


class RemoteModel:
    """Small state machine driving the framebuffer UI and BLE effects."""

    def __init__(
        self,
        profiles: Optional[Mapping[str, Profile]] = None,
        settings_path: Optional[Path] = None,
        config_dir: Optional[Path] = None,
    ):
        self.profiles = dict(profiles) if profiles is not None else dict(DEFAULT_PROFILES)
        self.settings_path = (Path(settings_path) if settings_path is not None else
                              (Path(config_dir) if config_dir is not None else DEFAULT_CONFIG_DIR)
                              / "settings.json")
        self.selected = self._load_selected()
        self.view = "main"
        self.link = LinkSnapshot()
        self.toast = ""
        self.toast_until = 0.0
        self.feedback = ""
        self.feedback_ok = True
        self.feedback_until = 0.0

    @property
    def profile(self) -> Profile:
        return self.profiles[self.selected]

    def _load_selected(self) -> str:
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            key = raw.get("last_profile") if isinstance(raw, dict) else None
            if key in self.profiles:
                return str(key)
        except (OSError, json.JSONDecodeError):
            pass
        return "douyin"

    def _save_selected(self) -> None:
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(
                json.dumps({"last_profile": self.selected}, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    def set_toast(self, text: str, now: float, duration: float = 1.8) -> None:
        self.toast = text
        self.toast_until = now + duration

    def set_feedback(self, action: str, now: float, ok: bool = True,
                     duration: float = 0.45) -> None:
        self.feedback = action
        self.feedback_ok = ok
        self.feedback_until = now + duration

    def delivery_failed(self, now: float) -> None:
        self.set_toast("未发送 · 蓝牙 HID 尚未就绪", now)
        self.feedback_ok = False
        self.feedback_until = now + 0.45

    def select_profile(self, key: str, now: float) -> Effect:
        if key not in self.profiles:
            return Effect("ignore")
        self.selected = key
        self.view = "main"
        self.feedback = ""
        self._save_selected()
        self.set_toast(f"已切到 {self.profile.name}", now, 1.0)
        return Effect("profile", profile_key=key, message=self.profile.name)

    def handle_key(self, key: str, now: float) -> Effect:
        key = (key or "").strip().lower() if len(key or "") > 1 else (key or "").lower()
        if key in NUMBER_PROFILES:
            return self.select_profile(NUMBER_PROFILES[key], now)
        if key == "8":
            if self.view != "pairing":
                self.view = "pairing"
                self.feedback = ""
                return Effect("open_pair")
            if not self.link.ready and not self.link.pairing:
                return Effect("start_pair", message="开始蓝牙配对")
            return Effect("ignore")
        if key in ("esc", "backspace") and self.view == "pairing":
            self.view = "main"
            return Effect("back")
        if self.view == "pairing":
            if key in ("enter", "p"):
                if self.link.ready:
                    msg = "已连接，无需重新配对"
                    self.set_toast(msg, now)
                    return Effect("already_connected", message=msg)
                return Effect("start_pair", message="开始蓝牙配对")
            if key == "r":
                return Effect("retry_ble", message="重试启动蓝牙")
            return Effect("ignore")
        action = ACTION_KEYS.get(key)
        if action is None:
            # Free single-letter shortcuts can also be pressed directly on the
            # c0 (e.g. Douyin's Z/C).  A physical remote action key always wins
            # over an alias, so YouTube's L remains "Like (unsupported)"
            # instead of silently turning into a fast-forward.
            action = self._letter_alias(key)
        if action is None:
            return Effect("ignore")
        profile = self.profile
        label = profile.label(action)
        tap = profile.tap(action)
        if tap is None:
            msg = f"{profile.name} 没有稳定的{label}快捷键"
            self.set_toast(msg, now)
            self.set_feedback(action, now, ok=False)
            return Effect("unsupported", action=action, profile_key=profile.key, message=msg)
        if not self.link.ready:
            msg = "未连接 · 按 8 配对"
            self.set_toast(msg, now)
            self.set_feedback(action, now, ok=False)
            return Effect("need_connection", action=action, profile_key=profile.key, message=msg)
        if tap.kind == "consumer" and not self.link.consumer_ready:
            msg = "媒体控制尚未就绪，请重连"
            self.set_toast(msg, now)
            self.set_feedback(action, now, ok=False)
            return Effect("need_connection", action=action, tap=tap,
                          profile_key=profile.key, message=msg)
        self.set_toast(f"已发送：{label} · {humanize_tap(tap)}", now)
        self.set_feedback(action, now, ok=True)
        return Effect("send", action=action, tap=tap, profile_key=profile.key)

    def _letter_alias(self, key: str) -> Optional[str]:
        if len(key) != 1 or not ("a" <= key <= "z"):
            return None
        if key in ACTION_KEYS:
            return None
        for action in ACTION_ORDER:
            tap = self.profile.tap(action)
            if (tap is not None and tap.kind == "key" and tap.modifiers == 0
                    and 0x04 <= tap.usage <= 0x1D
                    and chr(ord("a") + tap.usage - 0x04) == key):
                return action
        return None

    def update_link(self, snapshot: LinkSnapshot, now: float, can_pair: bool = False) -> None:
        old_ready = self.link.ready
        old_pairing = self.link.pairing
        self.link = snapshot
        if snapshot.ready and not old_ready:
            if self.view == "pairing":
                self.view = "main"
            name = snapshot.device_name or "设备"
            self.set_toast(f"已连接 {name}", now, 2.2)
        elif old_pairing and not snapshot.pairing and not snapshot.ready and not can_pair:
            self.set_toast("配对超时 · 按 8 后再按 Enter 重试", now, 2.5)

    def ui_state(self, now: float) -> UiState:
        toast = self.toast if now < self.toast_until else ""
        feedback = self.feedback if now < self.feedback_until else ""
        return UiState(
            profile_key=self.selected,
            view=self.view,
            link=replace(self.link),
            toast=toast,
            feedback=feedback,
            feedback_ok=self.feedback_ok,
        )
