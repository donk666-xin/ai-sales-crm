# -*- mode: python ; coding: utf-8 -*-


import os
import sys
from pathlib import Path
os.environ["PATH"] = os.pathsep.join([str(Path(sys.base_prefix)), str(Path(sys.base_prefix) / "DLLs"), os.environ["SystemRoot"] + "\\System32", os.environ["SystemRoot"]])
a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('config/config.example.ini', 'config'), ('resources', 'resources')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Windows 10/11 provide UCRT and API-set forwarders. Never bundle old
# redistributables accidentally discovered in third-party tools on PATH.
a.binaries = [entry for entry in a.binaries if not (
    entry[0].lower().startswith(("api-ms-win-", "ext-ms-win-"))
    or entry[0].lower() in {"ucrtbase.dll", "icuuc.dll", "icuin.dll"}
    or "codex-runtimes" in entry[1].lower()
)]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='AI_CRM',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
