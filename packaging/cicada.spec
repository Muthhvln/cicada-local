# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for a single-file console bundle.

The HUD (PySide6) and the local engines (onnxruntime, ctranslate2) are
bundled; model weights are *not* — they download into the user data dir
on first run, keeping the artifact small and the license story clean.

    python scripts/build.py            # -> dist/cicada(.exe)
"""

import os

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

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
    "cicada.diarize",
    "cicada.export",
    "cicada.doctor",
]

binaries = []
for package in ("onnxruntime", "ctranslate2"):
    binaries += collect_dynamic_libs(package)

a = Analysis(
    [os.path.join(ROOT, "cicada", "__main__.py")],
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
    name="cicada",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
