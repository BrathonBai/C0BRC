import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageChops

from device import H, W, to_rgb565
from model import DEFAULT_PROFILES, LinkSnapshot, UiState
from ui import render


def state(profile="douyin", view="main", toast="", feedback="", feedback_ok=True, **link_kwargs):
    link = LinkSnapshot(**link_kwargs) if link_kwargs else LinkSnapshot(
        connected=True, ready=True, consumer_ready=True, device_name="iPad", paired_count=1
    )
    return UiState(profile_key=profile, view=view, link=link, toast=toast,
                   feedback=feedback, feedback_ok=feedback_ok)


class UiTests(unittest.TestCase):
    def test_every_profile_renders_at_device_size(self):
        images = []
        for key in DEFAULT_PROFILES:
            img = render(DEFAULT_PROFILES, state(key))
            self.assertEqual(img.size, (W, H))
            self.assertEqual(img.mode, "RGB")
            images.append(img)
        for i in range(len(images)):
            for j in range(i + 1, len(images)):
                self.assertIsNotNone(ImageChops.difference(images[i], images[j]).getbbox())

    def test_connected_and_disconnected_frames_differ(self):
        a = render(DEFAULT_PROFILES, state("douyin"))
        b = render(DEFAULT_PROFILES, state(
            "douyin", connected=False, ready=False, consumer_ready=False,
            device_name="", paired_count=0, pairing=False,
        ))
        self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_pairing_states(self):
        frames = [
            state("douyin", "pairing", pairing=True, pairing_remaining=167, passkey=482913),
            state("douyin", "pairing", pairing=True, pairing_remaining=120),
            state("douyin", "pairing", connected=False, ready=False),
            state("douyin", "pairing", connected=True, ready=True, device_name="iPad"),
            state("douyin", "pairing", error="GATT register: NotPermitted"),
        ]
        for frame in frames:
            img = render(DEFAULT_PROFILES, frame)
            self.assertEqual(img.size, (W, H))

    def test_long_text_does_not_crash(self):
        st = state("youtube")
        st.link.device_name = "A very long iPad name " * 12
        st.toast = "A very long toast message " * 12
        st.link.error = "A very long BlueZ error " * 20
        img = render(DEFAULT_PROFILES, st)
        self.assertEqual(img.size, (W, H))
        self.assertEqual(render(DEFAULT_PROFILES, st).size, (W, H))

    def test_feedback_and_hold_text(self):
        st = state("bilibili", feedback="like", feedback_ok=True)
        a = render(DEFAULT_PROFILES, st)
        st.feedback = ""
        b = render(DEFAULT_PROFILES, st)
        self.assertIsNotNone(ImageChops.difference(a, b).getbbox())
        c = render(DEFAULT_PROFILES, st, hold_text="继续长按退出 1.0s")
        self.assertIsNotNone(ImageChops.difference(b, c).getbbox())

    def test_rgb565_packing(self):
        img = Image.new("RGB", (W, H), (255, 0, 0))
        raw = to_rgb565(img)
        self.assertEqual(len(raw), W * H * 2)
        self.assertEqual(raw[:2], b"\x00\xf8")  # RGB565 red, little endian
        img2 = Image.new("RGB", (W, H), (0, 0, 0))
        self.assertEqual(to_rgb565(img2), bytes(W * H * 2))


if __name__ == "__main__":
    unittest.main()
