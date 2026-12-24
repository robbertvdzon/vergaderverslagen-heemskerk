#!/bin/bash
set -eu
mkdir -p build/tools dist
uv python install --no-bin --install-dir "$PWD/build/tools" cpython-3.12.13-macos-x86_64-none
test -x .build-env/bin/python || uv venv --python "$PWD/build/tools/cpython-3.12.13-macos-x86_64-none/bin/python3" .build-env
test -x .venv/bin/python || uv venv --python 3.12 .venv
for py in .venv/bin/python .build-env/bin/python; do
    uv pip install --python "$py" --only-binary=:all: -r requirements.txt pyinstaller==6.22.3
    "$py" -m unittest -q
done
.venv/bin/python packaging/tools.py
.venv/bin/python packaging/icon.py
.venv/bin/python packaging/model.py
curl -fsSL https://raw.githubusercontent.com/openai/codex/main/LICENSE -o build/tools/Codex-LICENSE.txt
curl -fsSL https://raw.githubusercontent.com/openai/whisper/main/LICENSE -o build/tools/Whisper-LICENSE.txt
curl -fsSL https://raw.githubusercontent.com/FFmpeg/FFmpeg/n9.0/COPYING.GPLv3 -o build/tools/FFmpeg-GPLv3.txt
packaging/rebuild.sh
.venv/bin/python packaging/bundle.py
packaging/check.sh
packaging/dmg.sh
.venv/bin/python packaging/pkg.py
