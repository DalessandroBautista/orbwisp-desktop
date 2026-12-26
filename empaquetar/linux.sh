#!/usr/bin/env bash
# Arma el .deb y el .rpm en ./dist. Hace falta uv, dpkg-deb y rpmbuild; conviene correrlo en Ubuntu 22.04
# (o con ./empaquetar/linux-docker.sh) para que el resultado sirva también en sistemas más viejos.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
V=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
B=${BUILD_DIR:-build}; rm -rf "$B/raiz"; mkdir -p "$B" dist
uv run -q --with pyinstaller==6.22.3 pyinstaller --noconfirm --log-level WARN \
  --distpath "$B/app" --workpath "$B/tmp" empaquetar/claude-live.spec
R="$PWD/$B/raiz"; [[ $B = /* ]] && R="$B/raiz"
install -d "$R/opt" "$R/usr/bin" "$R/usr/share/applications" "$R/usr/share/icons/hicolor/512x512/apps"
cp -a "$B/app/claude-live" "$R/opt/claude-live"
ln -s /opt/claude-live/claude-live "$R/usr/bin/claude-live"
install -m644 empaquetar/claude-live.desktop "$R/usr/share/applications/"
install -m644 claude_live/logos/app.png "$R/usr/share/icons/hicolor/512x512/apps/claude-live.png"
chmod -R u=rwX,go=rX "$R"
ABOUT="Hablá con Claude Code y otras IA mientras ven tu pantalla"

# --- rpm
mkdir -p "$B/rpm"
cat > "$B/claude-live.spec" <<SPEC
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
Name: claude-live
Version: $V
Release: 1
Summary: $ABOUT
License: MIT
AutoReqProv: no
Requires: pulseaudio-utils, pipewire, /usr/bin/secret-tool, /usr/bin/ffmpeg, gstreamer1, gstreamer1-plugins-base, gstreamer1-plugins-good, pipewire-gstreamer, libxkbcommon-x11, mesa-libGL, mesa-libEGL, fontconfig
%description
Charla por voz con las IA de consola que ya tengas instaladas, usando tu propia suscripción.
%install
cp -a $R/. %{buildroot}/
%files
/opt/claude-live
/usr/bin/claude-live
/usr/share/applications/claude-live.desktop
/usr/share/icons/hicolor/512x512/apps/claude-live.png
SPEC
rpmbuild --quiet -bb --define "_topdir $R/../rpm" --define "_rpmdir $PWD/dist" --define "_rpmfilename %%{NAME}-%%{VERSION}.%%{ARCH}.rpm" "$B/claude-live.spec"

# --- deb
mkdir -p "$R/DEBIAN"
cat > "$R/DEBIAN/control" <<CONTROL
Package: claude-live
Version: $V
Architecture: $(dpkg --print-architecture)
Maintainer: OrbWisp <claude-live@localhost>
Section: utils
Priority: optional
Installed-Size: $(du -sk "$R/opt" | cut -f1)
Depends: pulseaudio-utils, pipewire-bin, libspa-0.2-modules, libsecret-tools, ffmpeg, libxkbcommon-x11-0, libgl1, libegl1, libfontconfig1, libdbus-1-3
Recommends: gstreamer1.0-tools, gstreamer1.0-pipewire, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good
Description: $ABOUT
 Charla por voz con las IA de consola que ya tengas instaladas, usando tu propia suscripción.
CONTROL
dpkg-deb --root-owner-group -Zxz -z4 -b "$R" "dist/claude-live_${V}_$(dpkg --print-architecture).deb"
ls -lh dist
