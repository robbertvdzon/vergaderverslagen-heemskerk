#!/bin/bash
set -eu
for arch in arm64 x86_64; do
  packaging/freeze.sh "$arch" > "build/$arch.log" 2>&1 &
  if [[ $arch == arm64 ]]; then arm=$!; else intel=$!; fi
done
wait "$arm"
wait "$intel"
