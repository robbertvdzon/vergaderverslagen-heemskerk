#!/bin/bash
set -eu
arch=$1
case "$arch" in
arm64) py=.venv/bin/python ;;
x86_64) py=.build-env/bin/python ;;
*) exit 1 ;;
esac
test "$("$py" -c 'import platform;print(platform.machine())')" = "$arch"
name=$("$py" identity.py)
"$py" -m PyInstaller --noconfirm --onedir --name "$name" --specpath "build/$arch" \
  --distpath "build/$arch/dist" --workpath "build/$arch/work" \
  --target-arch "$arch" --add-data "$PWD/branding:branding" --collect-data faster_whisper --collect-data reportlab \
  --collect-submodules huggingface_hub --collect-submodules tokenizers \
  --copy-metadata faster-whisper --copy-metadata huggingface_hub \
  --exclude-module torch --exclude-module tkinter --exclude-module matplotlib \
  --exclude-module scipy --exclude-module IPython --exclude-module sympy \
  --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtQml \
  gui.py
path="build/$arch/dist/$name"
cp "build/tools/codex-$arch" "$path/codex"
cp "$("$py" -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())')" "$path/ffmpeg"
codesign --force -s - "$path/ffmpeg"
