#!/bin/zsh
set -euo pipefail

project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"

python_bin="${PYTHON:-python3}"
if [[ ! -d .venv ]]; then
  "$python_bin" -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
export DDTOOL_VERSION="${DDTOOL_VERSION:-${GITHUB_REF_NAME:-0.0.0}}"
.venv/bin/pyinstaller --noconfirm --clean DDTool-macos.spec

dmg_name="豆荚工具.dmg"
dmg_path="dist/${dmg_name}"
volume_name="豆荚工具"
staging="$(mktemp -d "${TMPDIR:-/tmp}/ddtool-dmg.XXXXXX")"
trap 'rm -rf "$staging"' EXIT

rm -f "$dmg_path"
# GitHub Actions 上偶发 diskimages-helper 占用，先卸残留卷再重试。
hdiutil detach "/Volumes/${volume_name}" -force >/dev/null 2>&1 || true
sleep 2

created=0
for attempt in 1 2 3 4 5; do
  candidate="${staging}/ddtool-${attempt}.dmg"
  rm -f "$candidate"
  if hdiutil create \
    -volname "$volume_name" \
    -srcfolder "dist/豆荚工具.app" \
    -ov \
    -format UDZO \
    "$candidate"
  then
    mv -f "$candidate" "$dmg_path"
    created=1
    break
  fi
  echo "hdiutil create failed (attempt ${attempt}); retrying…" >&2
  hdiutil detach "/Volumes/${volume_name}" -force >/dev/null 2>&1 || true
  sleep $((attempt * 2))
done

if [[ "$created" -ne 1 ]]; then
  echo "Failed to create ${dmg_path} after retries." >&2
  exit 1
fi

echo "Built dist/豆荚工具.app and dist/豆荚工具.dmg"
