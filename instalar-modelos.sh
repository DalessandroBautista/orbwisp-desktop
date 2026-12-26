#!/usr/bin/env bash
# Baja los modelos de voz locales (~730 MB) si faltan. La app también lo ofrece al abrirla.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
exec uv run -q python -m claude_live.models
