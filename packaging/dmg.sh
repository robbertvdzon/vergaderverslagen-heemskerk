#!/bin/bash
set -eu
mkdir -p dist
hdiutil create -ov -volname Raadsmap -srcfolder "$(cat build/stage)" -fs HFS+ -format UDZO -imagekey zlib-level=5 dist/Raadsmap.dmg
hdiutil verify dist/Raadsmap.dmg
