set -euo pipefail
root=$PWD
mkdir -p build/win-airplay
cd build/win-airplay
curl -fsSL --retry 4 https://codeload.github.com/FDH2/UxPlay/tar.gz/refs/tags/v1.73.7 -o ux.tgz
echo '65feb8732de666a7161a9e562aa603a7f5fe0ebb890c2a30c5e1a9c85c76309f  ux.tgz' | sha256sum -c -
tar xzf ux.tgz
cd UxPlay-1.73.7
# The Windows receiver loads dnssd.dll dynamically. Use our private header and
# ignore standalone UxPlay config files (including saved passwords).
cp "$root/scripts/win-airplay/dns_sd.h" lib/
sed -i '/target_link_libraries(airplay ${DNSSD} )/d;s@find_path(DNSSD_INCLUDE_DIR dns_sd.h HINTS .*@set(DNSSD_INCLUDE_DIR "${CMAKE_CURRENT_SOURCE_DIR}")@' lib/CMakeLists.txt
sed -i 's/config_file = find_uxplay_config_file();/config_file.clear();/' uxplay.cpp
# Pass UTF-8 arguments even with a legacy Windows ANSI code page.
cat >utf8.manifest <<'XML'
<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1">
  <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
    <activeCodePage xmlns="http://schemas.microsoft.com/SMI/2019/WindowsSettings">UTF-8</activeCodePage>
  </windowsSettings></application>
</assembly>
XML
echo '1 24 "utf8.manifest"' > utf8.rc
windres utf8.rc -O coff -o utf8.o
cmake -S . -B out -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCMAKE_EXE_LINKER_FLAGS="-s $(cygpath -m "$PWD/utf8.o")"
cmake --build out -j4
echo "UCRT_ROOT=$(cygpath -w /ucrt64)" >> "$GITHUB_ENV"
