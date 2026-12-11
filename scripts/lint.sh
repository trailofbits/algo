#!/bin/bash
set -euo pipefail

cd -- "$(git -C "$(dirname -- "$0")" rev-parse --show-toplevel)"
uv run --locked ansible-galaxy collection install -r requirements.yml
exec uv run --locked prek run --all-files "$@"
