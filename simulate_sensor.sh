#!/usr/bin/env bash
# Launch the sensor simulator from any working directory.
# Example: ./simulate_sensor.sh --interval 3 --scenario flash_flood
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ -x "$script_dir/backend/.venv/bin/python" ]]; then
    python_bin="$script_dir/backend/.venv/bin/python"
else
    python_bin="python3"
fi

if ! command -v "$python_bin" >/dev/null 2>&1; then
    printf 'Python 3 is required to run the simulator.\n' >&2
    exit 1
fi

if ! "$python_bin" -c 'import requests' >/dev/null 2>&1; then
    printf 'Missing requests dependency. Install it with: "%s" -m pip install requests\n' "$python_bin" >&2
    exit 1
fi

exec "$python_bin" -u "$script_dir/scripts/simulate_sensor.py" "$@"
