#!/bin/sh
# VoiceOps Sprite start script.
# The Sprite runs one service: FastAPI on $PORT (default 8080).
# Secrets are injected as environment variables (Sprite secrets / gateway),
# never written to disk.
set -eu
cd "$(dirname "$0")/.."
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}"
