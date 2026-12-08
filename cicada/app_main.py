"""Windowed entry point for the packaged desktop app.

The PyInstaller GUI build (``python scripts/build.py --app``) starts here with
no arguments. The CLI build keeps using ``cicada/__main__.py``.
"""

from __future__ import annotations

import multiprocessing


def main() -> int:
    from cicada.config import Config
    from cicada.ui.desktop import run_app

    return run_app(Config.load())


if __name__ == "__main__":  # pragma: no cover - exercised by the packaged app
    multiprocessing.freeze_support()
    raise SystemExit(main())
