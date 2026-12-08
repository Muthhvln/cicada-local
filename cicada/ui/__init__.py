"""Optional Qt front-end (PySide6, LGPL — keeps the app Apache-2.0 compatible).

Importing this package never imports Qt. Use :func:`available` first.
"""

from __future__ import annotations

import importlib.util


def available() -> bool:
    return importlib.util.find_spec("PySide6") is not None


__all__ = ["available"]
