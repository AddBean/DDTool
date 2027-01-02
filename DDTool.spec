from PyInstaller.utils.hooks import collect_data_files, copy_metadata
# -*- mode: python ; coding: utf-8 -*-

import os
import sys
import subprocess
from pathlib import Path

version_file = Path('build/ddtool-version.txt')
version_file.parent.mkdir(exist_ok=True)
version_file.write_text(os.environ.get('DDTOOL_VERSION', '0.0.0'), encoding='utf-8')

airplay = os.environ.get("DDTOOL_AIRPLAY_DIR")
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--paths", str(Path("src").resolve()),
                "--add-data", str(Path("scripts/prepare-upgrade.ps1").resolve()) + ";.",
                "--name", "DDToolUpdater", "--specpath", "build/helper",
                "--workpath", "build/helper/work", "--distpath", "build/helper/dist",
                str(Path("src/ddtool/updater.py").resolve())], check=True)

subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--paths", str(Path("src").resolve()),
                "--name", "ddtool", "--specpath", "build/helper",
                "--workpath", "build/helper/work", "--distpath", "build/helper/dist",
                str(Path("src/ddtool/cli.py").resolve())], check=True)

a = Analysis(
    ['src/ddtool/__main__.py'],
    pathex=['src'],
    binaries=[('build/helper/dist/ddtool.exe', 'cli'), ('build/helper/dist/DDToolUpdater.exe', '.')],
    datas=collect_data_files("uiautomator2") + copy_metadata("uiautomator2") + copy_metadata("adbutils") + ([(airplay, "airplay")] if airplay else []) + [('src/ddtool/av_wheels.json', 'ddtool'), ('vendor/scrcpy-win64-v4.1', 'vendor/scrcpy-win64-v4.1'), ('assets/tray_icon.png', 'assets'),
           ('assets/app.ico', 'assets'), ('src/ddtool/qml', 'ddtool/qml'), ('LICENSE', '.'), (str(version_file), '.')],
    hiddenimports=['uvicorn.lifespan.on', 'uvicorn.protocols.http.h11_impl',
                   'winrt.windows.devices.bluetooth',
                   'winrt.windows.devices.bluetooth.genericattributeprofile',
                   'winrt.windows.storage.streams',
                   'ddtool.iphone_usb_win', 'ddtool.qt_protocol'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

from PyInstaller.utils.win32 import winmanifest
from xml.sax.saxutils import quoteattr

publisher = quoteattr(os.environ.get("DDTOOL_MENU_PUBLISHER") or "CN=AddBean")
identity = (f'<msix xmlns="urn:schemas-microsoft-com:msix.v1" publisher={publisher} '
            'packageName="AddBean.DDTool.Menu" applicationId="DDTool"/>')
manifest = winmanifest.create_application_manifest().decode("utf-8").replace("</assembly>", identity + "</assembly>")

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='DDTool',
    manifest=manifest,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/app.ico'],
)

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='DDTool')

subprocess.run([sys.executable, "src/ddtool/win_runtime.py", str(Path(DISTPATH) / "DDTool/_internal")], check=True)
