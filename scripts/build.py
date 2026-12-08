#!/usr/bin/env python3
"""Build a standalone Cicada binary with PyInstaller.

    python scripts/build.py

On macOS this produces a POSIX executable in ``dist/``; wrap it in an
``.app`` with ``--windowed`` if you want a bundle icon. Windows produces
``dist/cicada.exe``.
"""

from __future__ import annotations

import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is missing: pip install -e '.[ui,build]'", file=sys.stderr)
        return 1

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        str(ROOT / "packaging" / "cicada.spec"),
        "--noconfirm",
        "--clean",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
    ]
    print("building:", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)

    suffix = ".exe" if platform.system() == "Windows" else ""
    artifact = ROOT / "dist" / f"cicada{suffix}"
    if not artifact.exists():
        print("build finished but artifact was not found", file=sys.stderr)
        return 1
    size_mb = artifact.stat().st_size / (1024 * 1024)
    print(f"\n✔ {artifact}  ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
