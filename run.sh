#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# Reuse packages already available on the Pi (for example, system-installed Flask).
python3 -m venv --system-site-packages .venv
source .venv/bin/activate

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

python -m pip install -r requirements.txt
exec python app.py
