# PyInstaller: el mismo archivo para Linux, Windows y Mac.
import os
import re
import sys
import tomllib

from PyInstaller.utils.hooks import collect_all, collect_data_files

root = os.path.dirname(SPECPATH)
with open(os.path.join(root, "pyproject.toml"), "rb") as f:
    version = tomllib.load(f)["project"]["version"]
win, mac = sys.platform == "win32", sys.platform == "darwin"
datas = [(os.path.join(root, "claude_live", "logos"), "claude_live/logos")] + collect_data_files("certifi")
datas.append((os.path.join(root, "claude_live", "locales"), "claude_live/locales"))
binaries, hidden = [], ["edge_tts", "claude_live.check", "claude_live.portal"]
for name in ["sherpa_onnx", "faster_whisper", "ctranslate2"] + ([] if sys.platform == "linux" else ["livekit", "sounddevice", "imageio_ffmpeg", "keyring"]):
    d, b, h = collect_all(name)
    datas, binaries, hidden = datas + d, binaries + b, hidden + h
if sys.platform == "linux":
    hidden += ["jeepney.io.blocking"] + collect_all("Xlib")[2]
icon = os.path.join(root, "claude_live", "logos", "app.png")

a = Analysis([os.path.join(SPECPATH, "inicio.py")], pathex=[root], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "matplotlib", "scipy", "IPython"])
# Las traducciones y los estilos QML de Qt no se usan.
a.datas = [x for x in a.datas if "/translations/" not in x[0].replace("\\", "/")]
if sys.platform == "linux":  # éstas tienen que ser las del sistema: leen su configuración o dependen de su placa de video
    own = ("libfontconfig", "libfreetype", "libexpat", "libstdc++", "libgcc_s", "libpng", "libbrotli", "libuuid", "libGL", "libEGL", "libdrm")
    # PyAV and Pillow load private, hash-qualified libraries by their exact names.
    a.binaries = [x for x in a.binaries if not os.path.basename(x[0]).startswith(own)
                  or re.search(r"-[a-f0-9]{8,}\.so", x[0])]
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="claude-live", console=False, icon=icon, upx=False)
out = COLLECT(exe, a.binaries, a.datas, name="claude-live", upx=False)
if mac:
    BUNDLE(out, name="OrbWisp.app", icon=icon, bundle_identifier="ar.claudelive.app", version=version, info_plist={
        "NSMicrophoneUsageDescription": "Para escucharte durante la charla.",
        "NSScreenCaptureUsageDescription": "Para que la IA vea lo que le mostrás.",
        "NSHighResolutionCapable": True, "LSMinimumSystemVersion": "14.0"})
