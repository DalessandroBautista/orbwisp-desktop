"""Actualizaciones de la versión de Windows: busca la última, comprueba la firma, la baja y abre el instalador.

latest.json lo arma y firma empaquetar/firmar.py al publicar. La firma cubre la versión, el tamaño y el
SHA-256 del instalador: si algo no coincide, no se ejecuta nada."""
import base64
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request

from . import __version__
from .system import CACHE, FROZEN, PACKAGE, WINDOWS

KEY = "HPbHlI9wdhiX+pFUcmntjAMJMZQdLei45lHJFYnrnQQ="
REPO = "https://github.com/DalessandroBautista/orbwisp-desktop/releases/"
LATEST = REPO + "latest/download/latest.json"
MAX_SIZE = 1 << 30


def supported():
    """Sólo lo instalado con el instalador de Windows. La Store actualiza la suya, y Linux y Mac van aparte."""
    return WINDOWS and FROZEN and not PACKAGE and os.path.exists(os.path.join(os.path.dirname(sys.executable), "unins000.exe"))


def number(version):
    if not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version, re.ASCII):
        raise ValueError("versión inválida")
    return tuple(map(int, version.split(".")))


def filename(version):
    return f"orbwisp-{version}-windows.exe"


def verify(raw, key=KEY):
    """Los datos de latest.json, sólo si los firmó OrbWisp."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        signed = json.loads(raw)
        payload = signed["payload"].encode()
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(base64.b64decode(signed["signature"]), payload)
        info = json.loads(payload)
        number(info["version"])
        if not re.fullmatch(r"[0-9a-f]{64}", info["sha256"]) or not 0 < info["size"] <= MAX_SIZE:
            raise ValueError("datos inválidos")
        return info
    except (InvalidSignature, KeyError, TypeError, AttributeError, ValueError) as e:
        raise ValueError("La firma de la actualización no es válida.") from e


def check():
    """La versión nueva, o None si ésta es la última."""
    with urllib.request.urlopen(LATEST, timeout=20) as r:
        info = verify(r.read(1 << 16))
    return info if number(info["version"]) > number(__version__) else None


def clean():
    """Borra los instaladores que ya se usaron o quedaron a medias."""
    for path in glob.glob(os.path.join(glob.escape(CACHE), "orbwisp-*-windows.exe*")):
        try:
            os.unlink(path)
        except OSError:
            pass  # todavía en uso: se borra la próxima vez


def download(info, progress=lambda percent: None):
    """Baja el instalador y devuelve su ruta. Si no es exactamente el firmado, lo borra."""
    os.makedirs(CACHE, exist_ok=True)
    target = os.path.join(CACHE, filename(info["version"]))
    part = target + ".part"
    h, got, shown = hashlib.sha256(), 0, -1
    try:
        with urllib.request.urlopen(f"{REPO}download/v{info['version']}/{filename(info['version'])}", timeout=60) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 18):
                got += len(chunk)
                if got > info["size"]:
                    break
                f.write(chunk)
                h.update(chunk)
                if (percent := got * 100 // info["size"]) != shown:
                    shown = percent
                    progress(percent)
        if got != info["size"] or h.hexdigest() != info["sha256"]:
            raise OSError("La descarga llegó dañada.")
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.unlink(part)
    return target


def install(path):
    """Abre el instalador, que espera a que se cierre esta app, la reemplaza y la vuelve a abrir."""
    import ctypes
    ctypes.windll.kernel32.SetDllDirectoryW(None)  # PyInstaller la cambia y el instalador la heredaría
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI_")}
    subprocess.Popen([path, "/SILENT", "/NORESTART", f"/PID={os.getpid()}"], env=env, close_fds=True)
