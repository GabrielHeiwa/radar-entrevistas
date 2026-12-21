#!/usr/bin/env bash
# Sobe o Radar de Entrevistas em http://localhost:8788
# (a porta antiga 8787 só redireciona: scripts/redirecionar_porta_antiga.py)
set -euo pipefail
cd "$(dirname "$0")"
uv sync -q
exec uv run uvicorn app.main:app --host 127.0.0.1 --port "${PORTA:-8788}" "$@"
