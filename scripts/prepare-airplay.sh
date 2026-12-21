#!/bin/bash
# Only run on disposable macOS release runners. No system changes at app startup.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && $(uname -m) == arm64 && $(uname -s) == Darwin ]]
tmp=$(mktemp -d "$RUNNER_TEMP/ddtool-airplay.XXXXXX")
root=$PWD
cd "$tmp"
fetch() {
    curl -fLSs --retry 4 --retry-all-errors "$1" -o "$2"
    printf "%s  %s\n" "$3" "$2" | shasum -a 256 -c -
}
fetch https://codeload.github.com/FDH2/UxPlay/tar.gz/refs/tags/v1.73.7 ux.tgz 65feb8732de666a7161a9e562aa603a7f5fe0ebb890c2a30c5e1a9c85c76309f
tar xzf ux.tgz
gst=https://gstreamer.freedesktop.org/data/pkg/osx/1.28.10
fetch "$gst/gstreamer-1.0-1.28.10-universal.pkg" runtime.pkg aefcfc170d13fdefc88823bfd0705da5e6cf7d9e99fd4c6f97145777aa3a67b9
fetch "$gst/gstreamer-1.0-devel-1.28.10-universal.pkg" sdk.pkg 1ba986f922cf2c939b4cf43492f683cb787c4aa8ef52b43b6239c6f6dc5c6a40
# Keep headers and build-only files outside the application and system frameworks.
brew install libplist openssl@3 pkgconf
pkgutil --expand-full runtime.pkg gst
pkgutil --expand-full sdk.pkg sdk
framework=$PWD/framework
for payload in gst/*/Payload; do
    for sub in lib libexec bin; do
        if [[ -d "$payload/$sub" ]]; then ditto "$payload/$sub" "$framework/$sub"; fi
    done
done
for payload in sdk/*/Payload; do
    for sub in include lib/pkgconfig lib/glib-2.0; do
        if [[ -d "$payload/$sub" ]]; then ditto "$payload/$sub" "$framework/$sub"; fi
    done
done
export CPLUS_INCLUDE_PATH="$(xcrun --show-sdk-path)/usr/include/c++/v1"
export CMAKE_PREFIX_PATH="$framework:$(brew --prefix libplist)"
export PKG_CONFIG_LIBDIR="$framework/lib/pkgconfig"
export MACOSX_DEPLOYMENT_TARGET=14.0
cmake -S UxPlay-1.73.7 -B out -DCMAKE_BUILD_TYPE=MinSizeRel -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_EXE_LINKER_FLAGS="-Wl,-dead_strip" \
    -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON -DCMAKE_INSTALL_RPATH="@executable_path/../lib"
cmake --build out --parallel 3
strip -x out/uxplay
python3 "$root/scripts/airplay_bundle.py" out/uxplay "$framework" "$root"
