# -*- mode: python ; coding: utf-8 -*-
hiddenimports = [
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
]

excludes = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetworkAuth",
    "PySide6.QtBluetooth",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "tkinter",
    "unittest",
    "numpy",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)


def _is_unused_qt_file(name: str) -> bool:
    path = name.replace("\\", "/").lower()
    if path.endswith("/opengl32sw.dll"):
        return True
    if "/translations/" in path and path.endswith(".qm"):
        return True
    unused_plugins = (
        "/plugins/generic/",
        "/plugins/networkinformation/",
        "/plugins/tls/",
        "/plugins/platforms/qdirect2d.dll",
        "/plugins/platforms/qminimal.dll",
        "/plugins/platforms/qoffscreen.dll",
    )
    return any(item in path for item in unused_plugins)


a.binaries = [item for item in a.binaries if not _is_unused_qt_file(item[0])]
a.datas = [item for item in a.datas if not _is_unused_qt_file(item[0])]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MdReader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="mdreader/resources/app.ico",
)
