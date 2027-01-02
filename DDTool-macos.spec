from PyInstaller.utils.hooks import collect_data_files, copy_metadata
# -*- mode: python ; coding: utf-8 -*-

import os
import sys
import subprocess
import re

subprocess.run(["bash", "scripts/build-iphone.sh", "build/iphone-usb"], check=True)
from pathlib import Path


version = re.match(r'^v?(\d+\.\d+\.\d+)(?:$|[-+])', os.environ.get('DDTOOL_VERSION', ''))
app_version = version.group(1) if version else '0.0.0'
version_file = Path('build/ddtool-version.txt')
version_file.parent.mkdir(exist_ok=True)
version_file.write_text(app_version, encoding='utf-8')


airplay = os.environ.get("DDTOOL_AIRPLAY_DIR")
airplay_data = [(airplay, "airplay")] if airplay else []

subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
                "--name", "DDToolUpdater", "--specpath", "build/helper",
                "--workpath", "build/helper/work", "--distpath", "build/helper/dist",
                str(Path("src/ddtool/updater.py").resolve())], check=True)

a = Analysis(
    ['src/ddtool/__main__.py'],
    pathex=['src'],
    binaries=[('build/helper/dist/DDToolUpdater', '.'), ('build/iphone-usb', '.')],
    datas=collect_data_files("uiautomator2") + copy_metadata("uiautomator2") + copy_metadata("adbutils") + airplay_data + [('vendor/scrcpy-win64-v4.1/scrcpy-server', 'vendor/scrcpy-macos'),
           ('vendor/scrcpy-win64-v4.1/LICENSE.txt', 'vendor/scrcpy-macos'),
           ('src/ddtool/av_wheels.json', 'ddtool'),
           ('assets/tray_icon.png', 'assets'), ('src/ddtool/qml', 'ddtool/qml'), ('LICENSE', '.'), (str(version_file), '.')],
    hiddenimports=['uvicorn.lifespan.on', 'uvicorn.protocols.http.h11_impl', 'CoreBluetooth', 'Vision'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='DDTool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='DDTool',
)

app = BUNDLE(
    coll,
    name='豆荚工具.app',
    icon='assets/tray_icon.png',
    bundle_identifier='com.ddtool.app',
    info_plist={
        'CFBundleDisplayName': '豆荚工具',
        'CFBundleShortVersionString': app_version,
        'CFBundleVersion': app_version,
        'LSUIElement': True,
        'NSCameraUsageDescription': '通过 USB 读取已连接 iPhone 的屏幕画面。',
        'NSAppleEventsUsageDescription': '豆荚工具需要使用系统事件执行锁屏操作。',
        'NSBluetoothAlwaysUsageDescription': '豆荚工具需要使用蓝牙，以便在 USB 或 AirPlay 镜像时反控 iPhone。',
        'NSBluetoothPeripheralUsageDescription': '豆荚工具需要使用蓝牙，以便在 USB 或 AirPlay 镜像时反控 iPhone。',
    },
)
