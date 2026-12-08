"""Windowed entry point for the packaged desktop app.

The PyInstaller GUI build (``python scripts/build.py --app``) starts here with
no arguments. The CLI build keeps using ``cicada/__main__.py``.
"""

from __future__ import annotations

import multiprocessing


def main() -> int:
    import sys

    # The packaged desktop binary is also used as a helper: the app launches it
    # with ``hud`` (or another command) to show live captions. Only start the
    # GUI when no command was given.
    if len(sys.argv) > 1:
        from cicada.cli import main as cli_main

        return cli_main()

    from cicada.config import Config
    from cicada.ui.desktop import run_app

    return run_app(Config.load())


if __name__ == "__main__":  # pragma: no cover - exercised by the packaged app
    multiprocessing.freeze_support()
    raise SystemExit(main())
