#!/usr/bin/python3
"""C0BRC: a small manual-profile BLE HID video remote for CardputerZero."""

from __future__ import annotations

import fcntl
import logging
from pathlib import Path
import signal
import threading
import time

from gi.repository import GLib

from ble_hid import BleHidManager
from bt_tune import request_after_ready as tune_ble_after_ready
from device import Keyboard, Screen
from model import LinkSnapshot, RemoteModel, load_profiles
from ui import render

LOG = logging.getLogger("c0-video-remote.app")
LOG_PATH = Path("/tmp/c0-video-remote.log")
LOCK_PATH = Path("/tmp/c0-video-remote.lock")

ESC_HOLD_EXIT_S = 1.8
ESC_HOLD_SHOW_S = 0.25
INPUT_POLL_MS = 15
BLE_POLL_MS = 250
DRAW_TICK_MS = 100


def setup_logging() -> None:
    try:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8")],
            force=True,
        )
    except OSError:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", force=True)


class RemoteApp:
    def __init__(self, screen: Screen, keyboard: Keyboard, ble: BleHidManager,
                 profiles, warnings):
        self.screen = screen
        self.keyboard = keyboard
        self.ble = ble
        self.profiles = profiles
        self.model = RemoteModel(profiles)
        for warning in warnings:
            LOG.warning("profiles.json: %s", warning)
        self.loop = GLib.MainLoop()
        self.hold_start: float | None = None
        self._last_sig = None
        self._exiting = False
        self._quit_requested = False
        self._last_grab_try = 0.0
        self._was_ready = False
        self._tune_started_for_connection = False

    # ---------------------------------------------------------------- startup
    def startup(self) -> None:
        # Paint something useful immediately while BlueZ registration runs.
        now = time.monotonic()
        self.model.set_toast("正在启动蓝牙…", now, 30.0)
        self._draw(now, force=True)
        if not self.keyboard.grabbed:
            LOG.warning("keyboard not grabbed yet; will retry")
        self._init_ble(auto_pair=True)
        self._draw(time.monotonic(), force=True)

    def _init_ble(self, auto_pair: bool) -> None:
        ok = self.ble.start()
        now = time.monotonic()
        self.model.toast = ""
        if not ok:
            self.model.link = LinkSnapshot(error=self.ble.last_error or "蓝牙启动失败")
            self.model.view = "pairing"
            LOG.error("BLE init failed: %s", self.model.link.error)
            return
        snap = self.ble.poll()
        self.model.update_link(snap, now, can_pair=self.ble.can_pair())
        if auto_pair and snap.paired_count == 0:
            self.model.view = "pairing"
            self.ble.start_pairing()
            snap = self.ble.poll()
            self.model.update_link(snap, now, can_pair=self.ble.can_pair())
            LOG.info("no bonded host: pairing window opened automatically")
        elif self.model.link.error:
            self.model.view = "pairing"

    def _retry_ble(self, now: float) -> None:
        LOG.info("retrying BLE init")
        self.model.set_toast("正在重启蓝牙…", now, 10.0)
        self._draw(now, force=True)
        try:
            self.ble.stop()
        except Exception:
            LOG.exception("BLE stop before retry failed")
        self._init_ble(auto_pair=True)
        self.model.view = "pairing" if not self.model.link.ready else "main"

    # ---------------------------------------------------------------- input
    def on_key(self, name: str, value: int, now: float) -> None:
        if self._exiting:
            return
        if name == "esc":
            if value == 1:
                if self.hold_start is None:
                    self.hold_start = now
                    LOG.info("ESC down")
            elif value == 0 and self.hold_start is not None:
                held = now - self.hold_start
                self.hold_start = None
                effect = self.model.handle_key("esc", now)
                LOG.info("ESC up after %.2fs (effect=%s)", held, effect.kind)
                if effect.kind == "ignore" and held >= 0.25:
                    self.model.set_toast("已取消退出", now, 1.0)
            self._draw(now, force=True)
            return
        if value != 1:
            return
        if self.hold_start is not None:
            self.hold_start = None
        effect = self.model.handle_key(name, now)
        LOG.info("key=%r effect=%s action=%s", name, effect.kind, effect.action)
        self._handle_effect(effect, now)
        self._draw(now, force=True)

    def _handle_effect(self, effect, now: float) -> None:
        kind = effect.kind
        if kind == "send":
            if effect.tap is None or not self.ble.send_tap(effect.tap):
                LOG.warning("HID send failed for action %s", effect.action)
                self.model.delivery_failed(now)
            return
        if kind == "start_pair":
            if self.ble.start_pairing():
                LOG.info("pairing window opened by user")
                snap = self.ble.poll()
                self.model.update_link(snap, now, can_pair=self.ble.can_pair())
                self.model.set_toast("配对窗口已开启 · 3 分钟", now, 2.0)
            else:
                if self.ble.keyboard_ready:
                    self.model.set_toast("已连接，无需重新配对", now)
                else:
                    self.model.set_toast("无法开启配对 · 请重试", now)
            return
        if kind == "retry_ble":
            self._retry_ble(now)
            return
        if kind in ("unsupported", "need_connection", "already_connected") and effect.message:
            LOG.info("local message: %s", effect.message)

    def _hold_text(self, now: float) -> str | None:
        if self.hold_start is None:
            return None
        elapsed = now - self.hold_start
        if elapsed < ESC_HOLD_SHOW_S:
            return None
        remaining = max(0.0, ESC_HOLD_EXIT_S - elapsed)
        return f"继续长按退出 {remaining:.1f}s"

    # ---------------------------------------------------------------- loops
    def _poll_input(self) -> bool:
        if self._exiting:
            return False
        now = time.monotonic()
        if self._quit_requested:
            self.shutdown("signal")
            return False
        if not self.keyboard.grabbed and now - self._last_grab_try >= 0.5:
            self._last_grab_try = now
            self.keyboard.retry_grab()
        for name, value in self.keyboard.read_events(0.0):
            if self._exiting:
                return False
            self.on_key(name, value, time.monotonic())
        if self.hold_start is not None:
            now = time.monotonic()
            if now - self.hold_start >= ESC_HOLD_EXIT_S:
                LOG.info("hold ESC %.1fs -> exit", now - self.hold_start)
                self.shutdown("hold esc")
                return False
        return True

    def _poll_ble(self) -> bool:
        if self._exiting:
            return False
        if self.ble.enabled:
            try:
                snap = self.ble.poll()
                self.model.update_link(snap, time.monotonic(), can_pair=self.ble.can_pair())
                if snap.ready and not self._was_ready:
                    self._start_latency_tuning()
                elif not snap.ready:
                    self._tune_started_for_connection = False
                self._was_ready = snap.ready
            except Exception:
                LOG.exception("BLE poll failed")
        return True

    def _start_latency_tuning(self) -> None:
        if self._tune_started_for_connection:
            return
        self._tune_started_for_connection = True
        # Never block the GLib input loop: the central may take seconds to
        # answer the connection-update request.
        threading.Thread(
            target=self._tune_worker, name="c0brc-ble-tune", daemon=True
        ).start()

    @staticmethod
    def _tune_worker() -> None:
        try:
            tune_ble_after_ready(LOG)
        except Exception:
            LOG.exception("BLE latency tuning worker failed")

    def _tick_draw(self) -> bool:
        if self._exiting:
            return False
        if self._quit_requested:
            self.shutdown("signal")
            return False
        self._draw(time.monotonic())
        return True

    def _draw(self, now: float, force: bool = False) -> None:
        state = self.model.ui_state(now)
        hold_text = self._hold_text(now)
        signature = (
            state.profile_key, state.view,
            state.link.connected, state.link.ready, state.link.consumer_ready,
            state.link.device_name, state.link.paired_count, state.link.pairing,
            state.link.pairing_remaining, state.link.passkey, state.link.error,
            state.toast, state.feedback, state.feedback_ok, hold_text,
        )
        if not force and signature == self._last_sig:
            return
        try:
            image = render(self.profiles, state, hold_text=hold_text)
            self.screen.show(image)
            self._last_sig = signature
        except Exception:
            LOG.exception("framebuffer render failed")

    # ---------------------------------------------------------------- shutdown
    def request_quit(self, *_args) -> None:
        self._quit_requested = True

    def shutdown(self, reason: str = "") -> None:
        if self._exiting:
            return
        self._exiting = True
        LOG.info("shutdown: %s", reason)
        self.hold_start = None
        try:
            self.ble.stop()
        except Exception:
            LOG.exception("BLE stop failed")
        try:
            self.keyboard.close()
        except Exception:
            LOG.exception("keyboard close failed")
        try:
            self.screen.close()
        except Exception:
            LOG.exception("screen close failed")
        if self.loop.is_running():
            self.loop.quit()

    def run(self) -> int:
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            try:
                signal.signal(sig, self.request_quit)
            except (ValueError, OSError):
                pass
        GLib.timeout_add(INPUT_POLL_MS, self._poll_input)
        GLib.timeout_add(BLE_POLL_MS, self._poll_ble)
        GLib.timeout_add(DRAW_TICK_MS, self._tick_draw)
        try:
            self.loop.run()
        finally:
            self.shutdown("finally")
        return 0


def _acquire_lock():
    lock = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def main() -> int:
    setup_logging()
    lock = _acquire_lock()
    if lock is None:
        LOG.error("another c0-video-remote instance is already running")
        return 1
    LOG.info("starting c0-video-remote")
    try:
        profiles, warnings = load_profiles()
        try:
            screen = Screen()
        except Exception:
            LOG.exception("cannot open CardputerZero framebuffer")
            return 1
        try:
            keyboard = Keyboard()
        except Exception as exc:
            LOG.exception("cannot open CardputerZero keyboard")
            screen.close()
            return 1
        ble = BleHidManager()
        app = RemoteApp(screen, keyboard, ble, profiles, warnings)
        app.startup()
        return app.run()
    finally:
        try:
            lock.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
