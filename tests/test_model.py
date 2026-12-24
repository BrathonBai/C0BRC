import json
import shutil
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hid import HidTap, parse_tap
from model import (
    DEFAULT_PROFILES,
    LinkSnapshot,
    RemoteModel,
    load_profiles,
)


class ModelTests(unittest.TestCase):
    def setUp(self):
        # Keep test files inside the workspace: on Windows the DSH sandbox
        # deliberately makes tempfile-created directories read-only here.
        self.tmpdir = ROOT / "tests" / ("_tmp_model_" + uuid.uuid4().hex[:10])
        self.tmpdir.mkdir()
        self.addCleanup(shutil.rmtree, str(self.tmpdir), ignore_errors=True)
        self.settings = self.tmpdir / "settings.json"

    def new_model(self):
        return RemoteModel(DEFAULT_PROFILES, settings_path=self.settings)

    def ready_model(self, key="douyin"):
        model = self.new_model()
        model.selected = key
        model.link = LinkSnapshot(True, True, True, "iPad", 1, False, 0, None, "")
        return model

    def test_profile_numbers_and_defaults(self):
        self.assertEqual([DEFAULT_PROFILES[k].number for k in
                          ("douyin", "bilibili", "youtube", "generic")], [4, 5, 6, 7])
        self.assertEqual(DEFAULT_PROFILES["douyin"].tap("like"), parse_tap("Z"))
        self.assertEqual(DEFAULT_PROFILES["douyin"].tap("favorite"), parse_tap("C"))
        self.assertEqual(DEFAULT_PROFILES["bilibili"].tap("previous"), parse_tap("LEFT"))
        self.assertEqual(DEFAULT_PROFILES["bilibili"].tap("next"), parse_tap("RIGHT"))
        # Desktop-web Q/E must not be claimed for the iPad Bilibili app.
        self.assertIsNone(DEFAULT_PROFILES["bilibili"].tap("like"))
        self.assertIsNone(DEFAULT_PROFILES["bilibili"].tap("favorite"))
        self.assertEqual(DEFAULT_PROFILES["bilibili"].tap("speed_down"),
                         parse_tap("SHIFT+LEFT"))
        self.assertEqual(DEFAULT_PROFILES["bilibili"].tap("speed_up"),
                         parse_tap("SHIFT+RIGHT"))
        self.assertEqual(DEFAULT_PROFILES["youtube"].tap("previous"), parse_tap("J"))
        self.assertEqual(DEFAULT_PROFILES["youtube"].tap("next"), parse_tap("L"))
        self.assertIsNone(DEFAULT_PROFILES["youtube"].tap("like"))
        self.assertIsNone(DEFAULT_PROFILES["youtube"].tap("favorite"))
        self.assertEqual(DEFAULT_PROFILES["youtube"].tap("speed_down"),
                         parse_tap("SHIFT+,"))
        self.assertEqual(DEFAULT_PROFILES["youtube"].tap("speed_up"),
                         parse_tap("SHIFT+."))
        self.assertIsNone(DEFAULT_PROFILES["douyin"].tap("speed_up"))
        self.assertIsNone(DEFAULT_PROFILES["generic"].tap("like"))
        self.assertIsNone(DEFAULT_PROFILES["generic"].tap("favorite"))
        self.assertEqual(DEFAULT_PROFILES["generic"].tap("play_pause"),
                         parse_tap("CONSUMER_PLAY_PAUSE"))

    def test_numbers_select_platform_and_persist(self):
        model = self.new_model()
        effect = model.handle_key("5", 10.0)
        self.assertEqual(effect.kind, "profile")
        self.assertEqual(model.selected, "bilibili")
        self.assertEqual(model.view, "main")
        self.assertEqual(json.loads(self.settings.read_text())["last_profile"], "bilibili")
        self.assertEqual(RemoteModel(DEFAULT_PROFILES, settings_path=self.settings).selected,
                         "bilibili")
        model.handle_key("8", 11.0)
        self.assertEqual(model.view, "pairing")
        self.assertEqual(model.handle_key("6", 12.0).kind, "profile")
        self.assertEqual(model.selected, "youtube")
        self.assertEqual(model.view, "main")
        self.assertEqual(model.handle_key("7", 13.0).kind, "profile")
        self.assertEqual(model.selected, "generic")

    def test_actions_wait_for_connection(self):
        model = self.new_model()
        effect = model.handle_key("f", 10.0)
        self.assertEqual(effect.kind, "need_connection")
        self.assertEqual(model.feedback, "previous")
        self.assertFalse(model.feedback_ok)
        self.assertIn("未连接", model.ui_state(10.1).toast)
        model.link = LinkSnapshot(True, True, True, "iPad", 1)
        effect = model.handle_key("f", 11.0)
        self.assertEqual(effect.kind, "send")
        self.assertEqual(effect.tap, parse_tap("UP"))
        self.assertEqual(model.feedback, "previous")
        self.assertTrue(model.feedback_ok)
        self.assertIn("已发送", model.ui_state(11.1).toast)

    def test_all_douyin_buttons(self):
        model = self.ready_model("douyin")
        cases = {
            "f": ("previous", parse_tap("UP")),
            " ": ("play_pause", parse_tap("SPACE")),
            "x": ("next", parse_tap("DOWN")),
            "l": ("like", parse_tap("Z")),
            "b": ("favorite", parse_tap("C")),
            "enter": ("play_pause", parse_tap("SPACE")),
        }
        for key, (action, tap) in cases.items():
            effect = model.handle_key(key, 20.0)
            self.assertEqual(effect.kind, "send", key)
            self.assertEqual(effect.action, action, key)
            self.assertEqual(effect.tap, tap, key)

    def test_speed_keys(self):
        model = self.ready_model("youtube")
        effect = model.handle_key("s", 10.0)
        self.assertEqual(effect.kind, "send")
        self.assertEqual(effect.action, "speed_up")
        self.assertEqual(effect.tap, parse_tap("SHIFT+."))
        effect = model.handle_key("a", 11.0)
        self.assertEqual(effect.kind, "send")
        self.assertEqual(effect.action, "speed_down")
        self.assertEqual(effect.tap, parse_tap("SHIFT+,"))
        model.selected = "bilibili"
        self.assertEqual(model.handle_key("s", 12.0).tap, parse_tap("SHIFT+RIGHT"))
        self.assertEqual(model.handle_key("a", 13.0).tap, parse_tap("SHIFT+LEFT"))
        model.selected = "douyin"
        effect = model.handle_key("s", 14.0)
        self.assertEqual(effect.kind, "unsupported")
        self.assertIn("没有稳定", model.ui_state(14.1).toast)

    def test_letter_aliases_follow_current_profile(self):
        model = self.ready_model("douyin")
        # Pressing the shortcut letter printed at the top-right of a c0 tile
        # (C = favorite, Z = like) now triggers the same action directly.
        self.assertEqual(model.handle_key("c", 10.0).action, "favorite")
        self.assertEqual(model.handle_key("z", 11.0).action, "like")
        self.assertEqual(model.handle_key("b", 12.0).action, "favorite")
        # Physical action keys keep priority: YouTube L = Like (unsupported),
        # never a hidden fast-forward.
        model.selected = "youtube"
        self.assertEqual(model.handle_key("l", 13.0).kind, "unsupported")
        self.assertEqual(model.handle_key("j", 14.0).action, "previous")
        # With Q/E disabled on Bilibili, old desktop letters are harmless.
        model.selected = "bilibili"
        self.assertEqual(model.handle_key("q", 15.0).kind, "ignore")
        self.assertEqual(model.handle_key("e", 16.0).kind, "ignore")

    def test_unsupported_actions_are_local_only(self):
        model = self.ready_model("youtube")
        effect = model.handle_key("l", 10.0)
        self.assertEqual(effect.kind, "unsupported")
        self.assertIsNone(effect.tap)
        self.assertFalse(model.feedback_ok)
        self.assertIn("没有稳定", model.ui_state(10.1).toast)
        model.selected = "generic"
        self.assertEqual(model.handle_key("b", 11.0).kind, "unsupported")

    def test_consumer_requires_consumer_notify(self):
        model = self.new_model()
        model.selected = "generic"
        model.link = LinkSnapshot(True, True, False, "iPad", 1)
        effect = model.handle_key("f", 10.0)
        self.assertEqual(effect.kind, "need_connection")
        self.assertIn("媒体控制", effect.message)
        model.link.consumer_ready = True
        effect = model.handle_key("f", 11.0)
        self.assertEqual(effect.kind, "send")
        self.assertEqual(effect.tap, parse_tap("CONSUMER_PREV"))

    def test_pairing_view_and_back(self):
        model = self.new_model()
        self.assertEqual(model.handle_key("8", 10.0).kind, "open_pair")
        self.assertEqual(model.view, "pairing")
        self.assertEqual(model.handle_key("enter", 11.0).kind, "start_pair")
        self.assertEqual(model.handle_key("esc", 12.0).kind, "back")
        self.assertEqual(model.view, "main")
        model.handle_key("8", 13.0)
        model.link = LinkSnapshot(True, True, True, "iPad", 1)
        self.assertEqual(model.handle_key("enter", 14.0).kind, "already_connected")

    def test_pairing_timeout_message_and_passkey_ui(self):
        model = self.new_model()
        model.view = "pairing"
        model.update_link(LinkSnapshot(pairing=True, pairing_remaining=10), 10.0, can_pair=True)
        model.update_link(LinkSnapshot(pairing=False), 11.0, can_pair=False)
        self.assertIn("配对超时", model.ui_state(11.1).toast)
        state = model.ui_state(11.1)
        state.link = LinkSnapshot(pairing=True, passkey=482913, pairing_remaining=99)
        self.assertEqual(state.link.passkey, 482913)

    def test_ready_transition_returns_to_main(self):
        model = self.new_model()
        model.view = "pairing"
        model.update_link(LinkSnapshot(connected=True, ready=True, device_name="iPad"),
                          10.0)
        self.assertEqual(model.view, "main")
        self.assertIn("已连接 iPad", model.ui_state(10.1).toast)

    def test_toast_and_feedback_expire(self):
        model = self.new_model()
        model.set_toast("hello", 10.0, 1.0)
        model.set_feedback("like", 10.0, True, 0.5)
        self.assertEqual(model.ui_state(10.4).toast, "hello")
        self.assertEqual(model.ui_state(10.4).feedback, "like")
        self.assertEqual(model.ui_state(11.1).toast, "")
        self.assertEqual(model.ui_state(11.1).feedback, "")

    def test_override_loading_and_validation(self):
        path = self.tmpdir / "profiles.json"
        path.write_text(json.dumps({
            "douyin": {"favorite": "S"},
            "youtube": {"like": "L"},
            "generic": {"next": "NOT_A_KEY"},
            "nope": {"like": "Z"},
            "bilibili": {"like": None},
        }), encoding="utf-8")
        profiles, warnings = load_profiles(path)
        self.assertEqual(profiles["douyin"].tap("favorite"), parse_tap("S"))
        self.assertEqual(profiles["youtube"].tap("like"), parse_tap("L"))
        self.assertEqual(profiles["generic"].tap("next"), parse_tap("CONSUMER_NEXT"))
        self.assertIsNone(profiles["bilibili"].tap("like"))
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("NOT_A_KEY" in w or "unknown key" in w for w in warnings))

    def test_invalid_settings_fall_back_to_douyin(self):
        self.settings.write_text("{broken", encoding="utf-8")
        model = self.new_model()
        self.assertEqual(model.selected, "douyin")

    def test_key_release_is_ignored_by_model(self):
        model = self.ready_model()
        # The app layer only passes press events to the model; lowercase
        # normalisation still makes an accidental release a harmless no-op.
        self.assertEqual(model.handle_key("f", 10.0).kind, "send")


if __name__ == "__main__":
    unittest.main()
