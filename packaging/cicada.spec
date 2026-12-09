# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for a single-file console bundle.

The HUD (PySide6) and the local engines (onnxruntime, ctranslate2) are
bundled; model weights are *not* — they download into the user data dir
on first run, keeping the artifact small and the license story clean.

    python scripts/build.py            # -> dist/cicada(.exe)
"""

import os
import sys

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# ``CICADA_WINDOWED=1`` builds the click-to-run desktop app from app_main.py
# instead of the console CLI from __main__.py.
WINDOWED = os.environ.get("CICADA_WINDOWED") == "1"
ENTRY = os.path.join(ROOT, "cicada", "app_main.py" if WINDOWED else "__main__.py")
NAME = "Cicada Local" if WINDOWED else "cicada"

hiddenimports = []
for package in (
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "soundcard",
    "soundfile",
    "shiboken6",
):
    hiddenimports += collect_submodules(package)
hiddenimports += [
    "cicada.ui.hud",
    "cicada.ui.app",
    "cicada.ui.desktop",
    "cicada.ui.setup",
    "cicada.ollama_manager",
    "cicada.diarize",
    "cicada.export",
    "cicada.doctor",
]
if sys.platform.startswith("linux"):
    hiddenimports.append("zstandard")

binaries = []
for package in ("onnxruntime", "ctranslate2"):
    binaries += collect_dynamic_libs(package)

a = Analysis(
    [ENTRY],
    pathex=[],
    binaries=binaries,
    datas=[(os.path.join(ROOT, "cicada", "ui", "icon.svg"), "cicada/ui")],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=not WINDOWED,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

if WINDOWED and sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name=NAME + ".app",
        bundle_identifier="dev.cicada.local",
        info_plist={
            "CFBundleDisplayName": NAME,
            "NSHighResolutionCapable": True,
        },
    )
