#!/usr/bin/env python3
"""Render docs/app.png — the desktop window with sample meetings.

    QT_QPA_PLATFORM=offscreen python scripts/render_app_screenshot.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "app.png"
DB = Path("/tmp/cicada-appshot.db")

MEETINGS = [
    (
        "Product sync — launch readiness",
        [
            (0.0, 4.2, "Okay, let's start with launch readiness. The beta ships Friday.", "Speaker 1"),
            (4.4, 9.1, "Docs and binaries are ready. I'm finishing the release notes today.", "Speaker 2"),
            (9.3, 14.2, "Does the model run fully offline? We can't send audio anywhere.", "Speaker 1"),
            (14.4, 19.0, "Yes — everything is local. No audio leaves the laptop.", "Speaker 2"),
        ],
        "## Summary\n- Beta launches Friday with docs and binaries.\n- The pipeline is fully offline; no audio leaves the machine.\n\n## Decisions\n- Ship the beta on Friday.\n\n## Action items\n- [ ] Finish release notes (Speaker 2)\n- [ ] Prepare demo environment (Speaker 1)",
    ),
    (
        "Customer call — Acme",
        [
            (0.0, 5.0, "We need captions in Hindi and English during the call.", "Speaker 1"),
            (5.2, 10.1, "Cicada can transcribe Hindi and show English captions live.", "Speaker 2"),
        ],
        "## Summary\n- Acme wants bilingual live captions.\n\n## Action items\n- [ ] Share the desktop build (Speaker 2)",
    ),
    ("Standup", [(0.0, 3.0, "Yesterday I finished search; today I'm on exports.", "Speaker 1")], ""),
]


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from cicada.config import Config
    from cicada.store import Store
    from cicada.ui.desktop import MainWindow

    DB.unlink(missing_ok=True)
    with Store(DB) as store:
        for title, segments, note in MEETINGS:
            mid = store.create_meeting(title, source="file")
            for start, end, text, speaker in segments:
                store.add_segment(mid, start, end, text, speaker=speaker)
            store.end_meeting(mid, language="en")
            if note:
                store.set_note(mid, "summary", note)

    cfg = Config()
    cfg.store.path = str(DB)
    cfg.llm.translate_to = None

    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = MainWindow(cfg)
    window.resize(1180, 760)
    window.show()
    app.processEvents()
    window.load_meeting(1)
    app.processEvents()
    for _ in range(3):
        app.processEvents()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    ok = window.grab().save(str(OUT))
    window.close()
    print(OUT)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
