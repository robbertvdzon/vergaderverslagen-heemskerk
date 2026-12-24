#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
command -v ffmpeg >/dev/null || { echo "Installeer ffmpeg met brew install ffmpeg"; exit 1; }
codex login status 2>&1 | grep -q 'using ChatGPT' || { echo "Log eerst in via codex login met ChatGPT."; exit 1; }
if [[ ! -x .venv/bin/python ]]; then
    uv venv --python 3.12 .venv
fi
if ! .venv/bin/python -c "import faster_whisper, reportlab, certifi, filelock" 2>/dev/null; then
    uv pip install --python .venv/bin/python -r requirements.txt
fi
exec .venv/bin/python app.py "$@"
