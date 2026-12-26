#!/usr/bin/env bash
# Arma los paquetes de Linux dentro de Ubuntu 22.04, sin instalar nada en esta PC.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
docker build -q -t claude-live-paquetes - <<'D'
FROM ubuntu:22.04
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -yqq --no-install-recommends rpm binutils ca-certificates curl \
  libgl1 libegl1 libglib2.0-0 libdbus-1-3 libfontconfig1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
  libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 >/dev/null
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
D
mkdir -p dist
docker run --rm -v "$PWD:/src:ro" -v "$PWD/dist:/salida" -v claude-live-uv:/root/.cache/uv claude-live-paquetes bash -c '
  mkdir /w && cd /src && tar c --exclude=.venv --exclude=dist --exclude=build --exclude=.git . | tar x -C /w && cd /w &&
  ./empaquetar/linux.sh && cp dist/* /salida/ && chown '"$(id -u):$(id -g)"' /salida /salida/*'
