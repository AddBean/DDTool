"""Stage a private, relocatable arm64 runtime. No dependency discovery on the user's Mac."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

LIMIT = 100_000_000
ASSET = "DDTool-macOS-arm64.airplay.zip"
PLUGINS = ("coreelements rtp videoparsersbad playback videoconvertscale jpeg tcp autodetect "
           "libav typefindfunctions app audioconvert audioresample volume audioparsers").split()


def collect(framework, stage):
    pending = [Path("libexec/gstreamer-1.0/gst-plugin-scanner")]
    pending.extend(Path(f"lib/gstreamer-1.0/libgst{name}.dylib") for name in PLUGINS)
    pending.append(Path("bin/uxplay"))
    seen = set()
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        dst = stage / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        if path != Path("bin/uxplay"):
            subprocess.run(["lipo", framework / path, "-thin", "arm64", "-output", dst], check=True)
        deps = subprocess.check_output(["otool", "-L", dst], text=True)
        for line in deps.splitlines()[1:]:
            dep = line.strip().split(" (compatibility")[0]
            if dep.startswith(("/usr/lib/", "/System/Library/")):
                continue
            if not dep.startswith("@rpath/"):
                raise RuntimeError(f"Non-portable dependency in {path}: {dep}")
            if Path(dep).name != dst.name:
                pending.append(Path("lib") / Path(dep).name)
        subprocess.run(["codesign", "--force", "--sign", "-", dst], check=True)


def publish(archive, root, *, embedded=True):
    size = archive.stat().st_size
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    metadata = dict(size=size, sha256=digest, embedded=embedded, directory="airplay-" + digest[:16])
    resources = root / "build/airplay"
    resources.mkdir(parents=True, exist_ok=True)
    external = root / "dist" / ASSET
    internal = resources / ASSET
    external.parent.mkdir(exist_ok=True)
    destination = internal if metadata["embedded"] else external
    if archive != destination:
        shutil.copyfile(archive, destination)
    (external if embedded else internal).unlink(missing_ok=True)
    (resources / "runtime.json").write_text(json.dumps(metadata), encoding="utf8")
    print(f"AirPlay runtime: {size} bytes -> {destination}")
    if embedded and "GITHUB_ENV" in os.environ:
        with open(os.environ["GITHUB_ENV"], "a") as env:
            print(f"DDTOOL_AIRPLAY_DIR={resources}", file=env)


def check_installers(root):
    sizes = [(root / "dist" / name).stat().st_size for name in
             ("豆荚工具.dmg", "DDTool-macOS-arm64.pkg")]
    print(f"DMG {sizes[0]} bytes, PKG {sizes[1]} bytes, limit {LIMIT} bytes")
    if max(sizes) <= LIMIT:
        return
    resources = root / "build/airplay"
    if not (resources / ASSET).is_file():
        raise RuntimeError("Mac 安装包去掉投屏组件后仍超过 100 MB")
    publish(resources / ASSET, root, embedded=False)


def main(binary, framework, root):
    stage = Path("private-runtime").resolve()
    (stage / "bin").mkdir(parents=True)
    shutil.copy2(binary, stage / "bin/uxplay")
    # UxPlay adds link-time paths to its install rpath. Only search the private runtime.
    exe = stage / "bin/uxplay"
    lines = subprocess.check_output(["otool", "-l", exe], text=True).splitlines()
    for index, line in enumerate(lines):
        if line.strip() == "cmd LC_RPATH":
            path = lines[index + 2].strip().split(" (offset")[0].removeprefix("path ")
            if path != "@executable_path/../lib":
                subprocess.run(["install_name_tool", "-delete_rpath", path, exe], check=True)
    collect(framework, stage)
    shutil.copyfile("UxPlay-1.73.7/LICENSE", stage / "UxPlay-LICENSE")
    shutil.copyfile("UxPlay-1.73.7/lib/llhttp/LICENSE-MIT", stage / "llhttp-LICENSE")
    shutil.copyfile("gst/Resources/license.txt", stage / "GStreamer-LICENSE")
    shutil.copyfile("ux.tgz", stage / "UxPlay-source.tar.gz")
    (stage / "sources.txt").write_text(
        "https://github.com/FDH2/UxPlay/tree/v1.73.7\n"
        "https://gstreamer.freedesktop.org/src/gstreamer/gstreamer-1.28.10.tar.xz\n"
        "https://github.com/libimobiledevice/libplist\nhttps://github.com/openssl/openssl\n")
    env = dict(os.environ, GST_PLUGIN_SYSTEM_PATH_1_0=str(stage / "lib/gstreamer-1.0"),
               GST_PLUGIN_PATH_1_0="", GST_REGISTRY_1_0=str(stage.parent / "test-registry.bin"),
               GST_PLUGIN_SCANNER_1_0=str(stage / "libexec/gstreamer-1.0/gst-plugin-scanner"))
    # Check the selected plugins without advertising a receiver on the runner's LAN.
    for name in PLUGINS + ["avdec_h264", "jpegenc", "rtph264pay", "rtph264depay", "tcpclientsink"]:
        subprocess.run([framework / "bin/gst-inspect-1.0", name], env=env,
                       stdout=subprocess.DEVNULL, timeout=25, check=True)
    subprocess.run([stage / "bin/uxplay", "-h"], env=env, check=True, timeout=15)
    archive = Path(ASSET)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for src in sorted(stage.rglob("*")):
            if src.is_file():
                out.write(src, src.relative_to(stage))
    publish(archive, root)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-installers"]:
        check_installers(Path.cwd())
    else:
        main(*map(Path, sys.argv[1:]))
