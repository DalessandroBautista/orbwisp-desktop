"""Revisión rápida de una instalación: que estén todas las piezas, sin usar micrófono, pantalla ni cuentas."""
import os
import subprocess
import tempfile

import numpy as np

from . import models, system


def pieces():
    from . import sound
    from .panels import LOGOS
    from .voices import _engine  # noqa: F401  carga sherpa-onnx
    yield "carpetas", lambda: [os.makedirs(d, exist_ok=True) for d in (system.DATA, system.CACHE)]
    yield "íconos", lambda: [open(os.path.join(LOGOS, n)).close() for n in ("claude.svg", "app.png", "flecha.svg")]
    yield "ffmpeg", lambda: subprocess.run([system.ffmpeg(), "-version"], check=True, capture_output=True, **system.QUIET)
    if system.LINUX:
        for exe in ("parec", "pacat", "pactl", "pipewire", "secret-tool"):
            yield exe, lambda exe=exe: system.program(exe)
        if system.WAYLAND:
            yield "gst-launch-1.0", lambda: system.program("gst-launch-1.0")
        yield "portal", lambda: __import__("jeepney")
    else:
        yield "sonido", lambda: __import__("sounddevice").query_hostapis()
        yield "cancelación de eco", echo
        yield "llavero", lambda: __import__("keyring").get_keyring()
    yield "actualizaciones", update
    if system.PACKAGE:
        yield "paquete", package
    yield "voz por internet", lambda: __import__("edge_tts")
    yield "cambio de frecuencia", lambda: sound.resample(np.zeros(100, np.int16), 24000, 48000)
    yield "ventana", window
    if not models.missing():
        yield "voz y reconocimiento", talk


def update():
    """Que la comprobación de firmas funcione y rechace lo que no firmó OrbWisp."""
    from .update import verify
    fake = '{"payload": "{}", "signature": "' + "A" * 86 + '=="}'
    try:
        verify(fake)
    except ValueError:
        return
    raise RuntimeError("aceptó una firma falsa")


def package():
    """Los programas que abre la app tienen que ver sus datos y escribir en el AppData verdadero."""
    ours = os.path.join(system.DATA, "prueba.txt")
    local = os.environ["LOCALAPPDATA"]
    moved = os.path.join(local, "Packages", system.PACKAGE, "LocalCache", "Local", "orbwisp-prueba.txt")
    outside = os.path.join(local, "orbwisp-prueba.txt")
    with open(ours, "w", encoding="utf-8") as f:
        f.write("hola")
    try:
        seen = subprocess.run(["cmd", "/c", "type", ours], check=False, capture_output=True, **system.TEXT, **system.QUIET).stdout
        if "hola" not in seen:
            raise RuntimeError("los programas externos no ven los datos de la app")
        subprocess.run(["cmd", "/c", "copy", ours, outside], check=True, capture_output=True, **system.QUIET)
        if os.path.exists(moved):
            raise RuntimeError("AppData queda redirigido para los programas externos")
    finally:
        for path in (ours, outside, moved):
            if os.path.exists(path):
                os.remove(path)


def echo():
    from . import sound
    engine, Frame = sound.apm()
    engine.process_stream(Frame(bytearray(320), 16000, 1, 160))


def window():
    from .orb import Orb
    orb = Orb()
    if orb.grab().isNull():
        raise RuntimeError("no se pudo dibujar")


def talk():
    """Dice una frase con Daniela y la vuelve a entender."""
    from .audio import Ears
    from .sound import resample
    from .voices import Voices
    x, rate = Voices().speak("daniela", "Buen día, esto es una prueba.", 1.0)
    ears = Ears(*[lambda *a: None] * 6)
    ears._load()
    text, words = ears._decode(0, resample((x * 32767).astype(np.int16), rate, 16000).astype(np.float32) / 32768, language="es")
    if "prueba" not in text.lower() or not words:
        raise RuntimeError(f"entendió «{text}»")


def check():
    bad, out = 0, []
    for name, run in pieces():
        try:
            run()
            out.append(f"bien  {name}")
        except Exception as e:  # noqa: BLE001 — ejecutar todos los diagnósticos independientes
            bad += 1
            out.append(f"MAL   {name}: {type(e).__name__}: {e}")
    text = "\n".join(out)
    if system.WINDOWS:  # el programa de Windows no tiene consola
        with open(os.path.join(system.DATA if system.PACKAGE else tempfile.gettempdir(), "claude-live-revision.txt"), "w", encoding="utf-8") as f:
            f.write(text)
    print(text, flush=True)
    return 1 if bad else 0
