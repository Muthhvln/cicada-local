#!/usr/bin/env python3
"""Render a representative HUD frame to docs/hud.png (headless-friendly).

    QT_QPA_PLATFORM=offscreen python scripts/render_hud.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from cicada.ui.hud import HudWindow  # noqa: E402
from cicada.ui.subtitles import Caption  # noqa: E402

LINES = [
    ("Speaker 1", "We need to lock the release date before Friday."),
    ("Speaker 2", "Agreed — I'll own the launch checklist and CI bundles."),
    ("Speaker 1", "Perfect. Let's move the budget review to Thursday."),
]


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = HudWindow()
    captions = [
        Caption(text=text, speaker=speaker, start_s=i * 4.0, created_at=0, expires_at=1e9)
        for i, (speaker, text) in enumerate(LINES)
    ]
    window.resize(980, 110)
    window.set_captions(captions)  # auto-grows to fit wrapped lines
    window.show()
    app.processEvents()

    out = Path(__file__).resolve().parent.parent / "docs" / "hud.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    ok = window.grab().save(str(out))
    window.close()
    print(out if ok else "render failed")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
