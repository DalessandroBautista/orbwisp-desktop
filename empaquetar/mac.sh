#!/usr/bin/env bash
# Arma el .dmg en ./dist. Va en una Mac con uv. Sin certificado de Apple, la primera vez hay que
# autorizar la app en Ajustes › Privacidad y seguridad.
set -euo pipefail
cd "$(dirname "$0")/.."
V=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
mkdir -p dist
uv run -q --with pyinstaller==6.22.3 pyinstaller --noconfirm --log-level WARN --distpath build/app --workpath build/tmp empaquetar/claude-live.spec
rm -rf build/dmg; mkdir -p build/dmg
cp -R "build/app/OrbWisp.app" build/dmg/
ln -s /Applications build/dmg/Applications
hdiutil create -volname "OrbWisp" -srcfolder build/dmg -ov -format UDZO "dist/claude-live-$V-mac-$(uname -m).dmg"
