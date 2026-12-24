#!/usr/bin/env python3
"""Render deterministic 320x170 UI frames (no framebuffer or BlueZ needed)."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from model import DEFAULT_PROFILES, LinkSnapshot, UiState
from ui import render

OUT = ROOT / "screenshots"


def ready(name="iPad"):
    return LinkSnapshot(connected=True, ready=True, consumer_ready=True,
                        device_name=name, paired_count=1)


def main() -> int:
    OUT.mkdir(exist_ok=True)
    frames = {
        "01-douyin.png": UiState(
            "douyin", "main", ready("iPad"), "已发送：点赞 · Z", "like", True),
        "02-bilibili.png": UiState(
            "bilibili", "main", ready("iPad"),
            "已发送：加速 · Shift+Right", "speed_up", True),
        "03-youtube.png": UiState(
            "youtube", "main", ready("iPad"),
            "YouTube 没有稳定的点赞快捷键", "like", False),
        "04-pairing.png": UiState(
            "douyin", "pairing",
            LinkSnapshot(connected=False, ready=False, consumer_ready=False,
                         paired_count=0, pairing=True, pairing_remaining=167,
                         passkey=482913),
        ),
    }
    for name, state in frames.items():
        render(DEFAULT_PROFILES, state).save(OUT / name)
        print("wrote", OUT / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
