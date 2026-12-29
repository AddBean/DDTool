"""Reuse a verified release archive until the receiver or its dependencies change."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

VERSION = "v1.24.1"
PACKAGES = {
    "darwin": ("DDTool-macOS-arm64.airplay.zip", "64fa4be078a4c7a267bc75a639c7e9d8a5b41bc2900617b45f7f2dc2d8761fa9"),
    "win32": ("DDTool-Windows-x64.airplay.zip", "c609d7fc51415a2fd2378277234651a6a11327c5d32d4a106811f90a86f2af0d"),
}


def prepare(platform):
    name, digest = PACKAGES[platform]
    archive = Path("dist") / name
    subprocess.run(["gh", "release", "download", VERSION, "--repo", "AddBean/DDTool",
                    "--pattern", name, "--dir", "dist", "--clobber"], check=True)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("AirPlay archive checksum mismatch")
    windows = platform == "win32"
    directory = Path("build/win-airplay/manifest" if windows else "build/airplay")
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as package:
        files = {item.filename: hashlib.sha256(package.read(item)).hexdigest()
                 for item in package.infolist() if not item.is_dir()}
    metadata = dict(embedded=False, registrationSignal=windows, size=archive.stat().st_size,
                    sha256=digest, files=files,
                    directory=("airplay-win-" if windows else "airplay-") + digest[:16])
    (directory / "runtime.json").write_text(json.dumps(metadata), encoding="utf8")
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf8") as output:
        print(f"DDTOOL_AIRPLAY_DIR={directory.resolve()}", file=output)


if __name__ == "__main__":
    prepare(sys.platform)
