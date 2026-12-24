#!/bin/bash
set -eu
mkdir -p dist
name=$(.venv/bin/python identity.py)
image="dist/${name// /-}.dmg"
hdiutil create -ov -volname "$name" -srcfolder "$(cat build/stage)" -fs HFS+ -format UDZO -imagekey zlib-level=5 "$image"
hdiutil verify "$image"
