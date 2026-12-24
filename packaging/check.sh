#!/bin/bash
set -eu
stage=$(cat build/stage)
name=$(.venv/bin/python identity.py)
mkdir -p build/emptyhome
for cpu in arm64 x86_64; do
  env HOME="$PWD/build/emptyhome" PATH=/usr/bin:/bin:/usr/sbin:/sbin QT_QPA_PLATFORM=offscreen arch -"$cpu" "$stage/$name.app/Contents/MacOS/$name" --zelftest >"build/test-$cpu" 2>&1 &
  if [[ $cpu == arm64 ]]; then arm=$!; else intel=$!; fi
done
wait "$arm"
wait "$intel"
cat build/test-arm64 build/test-x86_64
