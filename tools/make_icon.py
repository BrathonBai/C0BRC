#!/usr/bin/env python3
"""Generate the C0BRC icon set (256, 100, 80 px PNG)."""

from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "images"
S = 4  # draw at 1024 px and downsample for clean small icons
N = 256 * S


def px(v: float) -> int:
    return int(round(v * S))


def rounded_mask(box, radius):
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).rounded_rectangle([px(v) for v in box], radius=px(radius), fill=255)
    return mask


def gradient_background() -> Image.Image:
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32) / S
    t = np.clip(yy / 256.0, 0, 1)
    top = np.array([17, 31, 52], dtype=np.float32)
    bottom = np.array([7, 13, 24], dtype=np.float32)
    arr = top[None, None, :] * (1 - t[..., None]) + bottom[None, None, :] * t[..., None]
    # Soft teal light from the upper right and a faint coral warmth at lower left.
    glow1 = np.exp(-(((xx - 202) / 86) ** 2 + ((yy - 54) / 92) ** 2))
    glow2 = np.exp(-(((xx - 36) / 90) ** 2 + ((yy - 208) / 78) ** 2))
    arr += glow1[..., None] * np.array([15, 90, 94], dtype=np.float32)
    arr += glow2[..., None] * np.array([68, 16, 30], dtype=np.float32)
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    rgba = np.dstack([arr, np.full((N, N), 255, dtype=np.uint8)])
    return Image.fromarray(rgba, "RGBA")


def draw_icon() -> Image.Image:
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    mask = rounded_mask((10, 10, 246, 246), 56)
    img.paste(gradient_background(), (0, 0), mask)
    d = ImageDraw.Draw(img)

    # Bluetooth-ish signal arcs in the top-right corner.
    for radius, width in ((17, 4), (29, 4), (41, 3)):
        bbox = [px(192 - radius), px(70 - radius), px(192 + radius), px(70 + radius)]
        d.arc(bbox, start=-68, end=28, fill=(82, 221, 174, 170), width=px(width))
    d.ellipse([px(188), px(66), px(196), px(74)], fill=(82, 221, 174, 230))

    # Remote body, with a soft off-centre shadow.
    shadow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [px(84), px(42), px(188), px(232)], radius=px(29), fill=(0, 0, 0, 125)
    )
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(px(10))))
    d = ImageDraw.Draw(img)
    body_box = [px(78), px(34), px(182), px(224)]
    d.rounded_rectangle(body_box, radius=px(26), fill=(243, 242, 235, 255),
                        outline=(185, 201, 217, 255), width=px(2.5))
    d.rounded_rectangle([px(84), px(40), px(176), px(218)], radius=px(21),
                        outline=(255, 255, 255, 135), width=px(1.2))
    # Speaker slit.
    d.rounded_rectangle([px(115), px(49), px(145), px(53)], radius=px(2),
                        fill=(147, 163, 181, 255))

    # Big coral play button.
    cx, cy, rr = 130, 99, 31
    d.ellipse([px(cx - rr), px(cy - rr), px(cx + rr), px(cy + rr)], fill=(255, 89, 105, 255))
    # Subtle highlight inside the play circle.
    d.ellipse([px(cx - rr + 4), px(cy - rr + 4), px(cx + rr - 4), px(cy + rr - 4)],
              outline=(255, 146, 154, 120), width=px(1.5))
    d.polygon([(px(122), px(84)), (px(122), px(114)), (px(146), px(99))],
              fill=(255, 252, 247, 255))

    # Three platform-colour action bars, mirroring the on-device key rows.
    for y, colour in ((151, (255, 74, 108, 255)), (169, (71, 191, 255, 255)),
                      (187, (255, 201, 92, 255))):
        d.rounded_rectangle([px(108), px(y), px(152), px(y + 9)], radius=px(4.5), fill=colour)

    # A small mint connection dot at the bottom of the remote.
    d.ellipse([px(121), px(207), px(139), px(225)], fill=(82, 221, 174, 255))
    d.ellipse([px(126), px(212), px(134), px(220)], fill=(220, 255, 243, 255))

    out = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    out.alpha_composite(img)
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    hi = draw_icon()
    for size in (256, 100, 80):
        hi.resize((size, size), Image.Resampling.LANCZOS).save(OUT / f"icon-{size}.png")
    hi.resize((256, 256), Image.Resampling.LANCZOS).save(OUT / "icon.png")
    print(f"wrote icons to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
