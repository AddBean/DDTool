#!/bin/bash
set -eu
mkdir -p "$(dirname "$1")"
xcrun clang -fobjc-arc -O2 -Wno-deprecated-declarations scripts/iphone-usb.m -o "$1" \
    -framework Foundation -framework AVFoundation -framework CoreMedia -framework CoreMediaIO \
    -framework CoreImage -framework CoreVideo -framework CoreGraphics -framework ImageIO
