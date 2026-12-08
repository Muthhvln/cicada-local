#!/usr/bin/env python3
"""Render an animated HUD demo (docs/hud-demo.gif).

Headless: uses the Qt offscreen platform, so it works in CI and over SSH.

    QT_QPA_PLATFORM=offscreen python scripts/render_hud_demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "hud-demo.gif"

LINES = [
    ("Okay, let's start with the launch timeline.", "Speaker 1"),
    ("The beta ships Friday — docs and binaries included.", "Speaker 2"),
    ("And the model runs fully offline?", "Speaker 1"),
    ("Yes. No audio ever leaves the laptop.", "Speaker 2"),
]


def _background(width: int, height: int) -> Image.Image:
    """A soft dark desktop backdrop so the translucent HUD is readable."""
    img = Image.new("RGB", (width, height), "#0d1117")
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(13 + 18 * t)
        g = int(17 + 20 * t)
        b = int(23 + 30 * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    # Fake call window edges, purely cosmetic.
    draw.rounded_rectangle((80, 70, width - 80, 340), radius=18, outline="#30363d", width=2)
    draw.rounded_rectangle((120, 110, 420, 138), radius=6, fill="#21262d")
    draw.rounded_rectangle((120, 156, 620, 184), radius=6, fill="#161b22")
    return img


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from cicada.ui.hud import HudWindow
    from cicada.ui.subtitles import SubtitleModel

    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = HudWindow(max_lines=3, opacity=0.9, font_size=22, click_through=False, position="bottom")
    model = SubtitleModel(max_lines=3, line_ttl_s=60.0)
    window.resize(1100, 110)
    window.show()
    app.processEvents()

    frames: list[Image.Image] = []
    clock = 0.0
    for i in range(len(LINES)):
        text, speaker = LINES[i]
        model.push(text, speaker, start_s=i * 4.0, now=clock)
        window.set_captions(model.visible(now=clock))
        window.reposition()
        app.processEvents()
        pix = window.grab()
        pix.save("/tmp/opencode/hud-frame.png")
        panel = Image.open("/tmp/opencode/hud-frame.png").convert("RGBA")

        canvas = _background(1200, 640).convert("RGBA")
        x = (canvas.width - panel.width) // 2
        y = canvas.height - panel.height - 60
        canvas.alpha_composite(panel, (x, y))
        frames.append(canvas.convert("RGB"))
        clock += 1.0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=1400,
        loop=0,
        optimize=True,
    )
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
