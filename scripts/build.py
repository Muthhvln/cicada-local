#!/usr/bin/env python3
"""Build a standalone Cicada binary with PyInstaller.

    python scripts/build.py            # console CLI (dist/cicada)
    python scripts/build.py --app      # windowed desktop app (dist/Cicada Local)

On macOS the ``--app`` build produces a ``.app`` bundle; the CLI build is a
POSIX executable. Windows produces ``.exe`` files.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    import contextlib

    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is missing: pip install -e '.[ui,build]'", file=sys.stderr)
        return 1

    windowed = "--app" in sys.argv[1:]
    env = os.environ.copy()
    if windowed:
        env["CICADA_WINDOWED"] = "1"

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
        str(ROOT / "build" / ("app" if windowed else "cli")),
    ]
    print("building:", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT, env=env)

    suffix = ".exe" if platform.system() == "Windows" else ""
    if windowed:
        candidates = [
            ROOT / "dist" / f"Cicada Local{suffix}",
            ROOT / "dist" / "Cicada Local.app",
        ]
    else:
        candidates = [ROOT / "dist" / f"cicada{suffix}"]
    artifact = next((path for path in candidates if path.exists()), None)
    if artifact is None:
        print("build finished but artifact was not found", file=sys.stderr)
        return 1
    if artifact.is_dir():
        size = sum(p.stat().st_size for p in artifact.rglob("*") if p.is_file())
    else:
        size = artifact.stat().st_size
    size_mb = size / (1024 * 1024)
    print(f"\n✔ {artifact}  ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
