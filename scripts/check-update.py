"""Exercise the shipped worker with disposable application and profile copies."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time


def check(old: Path, asset: Path, version: str) -> None:
    windows = sys.platform == "win32"
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder).resolve()
        config = (home if windows else home / "Library/Application Support") / "DDTool"
        updates = config / "updates"
        job = updates / "job-test"
        job.mkdir(parents=True)
        package = updates / ("v" + version) / asset.name
        package.parent.mkdir()
        shutil.copy2(asset, package)
        settings = config / "workbench.ini"
        settings.write_text("[updates]\nautomatic=false\n[custom]\nsentinel=keep\n")
        target = home / "测试 目录" / old.name
        if "--installed" in sys.argv:
            if os.environ.get("GITHUB_ACTIONS") != "true" or not old.is_relative_to(Path(os.environ["RUNNER_TEMP"]).resolve()):
                raise ValueError("Only the temporary CI installation may be updated in place")
            target = old
        else:
            shutil.copytree(old, target, symlinks=True)
        if windows:
            exe = target / "DDTool.exe"
            worker = target / "_internal/DDToolUpdater.exe"
            legacy = "--legacy" in sys.argv
            if legacy:
                assert (worker.parent / "ddtool-version.txt").read_text().strip() == "1.25.9"
            else:
                (worker.parent / "stale.dll").touch()
        else:
            exe = target / "Contents/MacOS/DDTool"
            worker = target / "Contents/Frameworks/DDToolUpdater"
        extra = exe.parent / "keep.txt" if windows else target.parent / "keep.txt"
        extra.write_text("untouched")
        shutil.copy2(worker, job / worker.name)
        env = dict(os.environ, HOME=str(home), APPDATA=str(home), QT_QPA_PLATFORM="offscreen",
                   QT_QUICK_BACKEND="software", PYINSTALLER_RESET_ENVIRONMENT="1")
        lock = config / "workbench.lock"
        with package.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        with subprocess.Popen([exe], env=env) as parent:
            try:
                deadline = time.monotonic() + 20
                while not lock.exists():
                    if parent.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Old app did not start")
                    time.sleep(.1)
                helper_env = env.copy()
                if windows:
                    # Simulate the Qt runtime hook in a frozen parent.
                    helper_env["PATH"] = str(worker.parent) + os.pathsep + env["PATH"]
                    helper_env["QT_PLUGIN_PATH"] = str(worker.parent / "PySide6/plugins")
                    helper_env["QML2_IMPORT_PATH"] = str(worker.parent / "PySide6/qml")
                helper = subprocess.Popen([job / worker.name, str(parent.pid), package, exe, "v" + version, digest],
                                          cwd=job, env=helper_env)
                deadline = time.monotonic() + 180
                while not (job / "ready").exists():
                    if helper.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError((job / "error.log").read_text() if (job / "error.log").exists()
                                           else "Helper did not start")
                    time.sleep(.1)
                (job / "install").touch()
            finally:
                if parent.poll() is None:
                    parent.terminate()
        try:
            deadline = time.monotonic() + 150
            while helper.poll() is None:
                if (job / "error.log").exists() or time.monotonic() > deadline:
                    helper.kill()
                    raise RuntimeError((job / "error.log").read_text() if (job / "error.log").exists()
                                       else "Timeout")
                time.sleep(.1)
            assert helper.returncode == 0 and (job / "done").exists()
            assert (job / "started").exists() and not package.exists()
            assert "sentinel=keep" in settings.read_text() and extra.read_text() == "untouched"
            assert not (job / "previous.app").exists() and not (job / "previous").exists()
        finally:
            if lock.is_file() and (job / "started").is_file():
                pid = int((job / "started").read_text())
                if pid != parent.pid and str(pid).encode() == lock.read_bytes().splitlines()[0]:
                    os.kill(pid, signal.SIGTERM)
                    time.sleep(1)
        if windows:
            if not legacy:
                assert (job / "verified.txt").exists()
                assert not (worker.parent / "stale.dll").exists()
                assert not list(target.glob(".ddtool-previous-*"))
            assert "Verified " in (updates / "startup.log").read_text(encoding="utf-8")
            marker = home / "reopen.txt"
            subprocess.run([exe, "--ui-smoke-test"], cwd=home, check=True, timeout=60,
                           env=dict(env, DDTOOL_UI_SMOKE_RESULT=str(marker)))
            assert marker.read_text().strip() == "OK"
        print(f"Passed: {asset.name} -> {version}")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3])
