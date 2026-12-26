"""Los modelos de voz que corren en la PC: se bajan una sola vez y se verifican antes de usarlos."""
from .i18n import tr
import hashlib
import os
import shutil
import sys
import tarfile
import urllib.request

from .system import DATA

FOLDER = os.path.join(DATA, "models")
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
# (qué es, dirección, bytes, SHA-256 publicado por GitHub)
WHISPER = "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/"
FILES = (
    (tr("detección de voz"), "asr-models/silero_vad.onnx", 643854,
     "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"),
    (tr("la voz de Daniela"), "tts-models/vits-piper-es_AR-daniela-high.tar.bz2", 115562134,
     "71cbf6b7f646ab74f3c51336151abef41e6c54467ac929ffdb19ed706a07dd7b"),
    (tr("diez voces más"), "tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2", 128774318,
     "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"),
    (tr("reconocimiento de voz"), WHISPER + "config.json", 2370,
     "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    (tr("reconocimiento de voz"), WHISPER + "model.bin", 483546902,
     "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
    (tr("reconocimiento de voz"), WHISPER + "tokenizer.json", 2203239,
     "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    (tr("reconocimiento de voz"), WHISPER + "vocabulary.txt", 459861,
     "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
)


class Stopped(Exception):
    pass


def destination(path):
    folder = os.path.join(FOLDER, "whisper-small-es") if path.startswith(WHISPER) else FOLDER
    return os.path.join(folder, os.path.basename(path).removesuffix(".tar.bz2"))


def missing():
    return [f for f in FILES
            if not os.path.exists(destination(f[1]))]


def fetch(progress=lambda what, done, total: None, stop=lambda: False):
    """Baja lo que falte. Si se corta, la próxima vez sigue con lo que quedó sin bajar."""
    todo = missing()
    total, before = sum(f[2] for f in todo), 0
    os.makedirs(FOLDER, exist_ok=True)
    if shutil.disk_usage(FOLDER).free < total * 2.5:
        raise OSError(f"No alcanza el espacio: hacen falta {total * 2.5 / 1e9:.1f} GB libres.")
    for what, path, size, sha in todo:
        name = os.path.basename(path)
        target = destination(path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        part = target + ".part"
        h, got = hashlib.sha256(), 0
        try:
            with urllib.request.urlopen(path if path.startswith(WHISPER) else BASE + path, timeout=60) as r, open(part, "wb") as f:
                while chunk := r.read(1 << 18):
                    if stop():
                        raise Stopped
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    progress(what, before + got, total)
            if h.hexdigest() != sha:
                raise OSError(f"La descarga de {what} llegó dañada. Probá de nuevo.")
            if name.endswith(".tar.bz2"):
                progress(f"{what} (descomprimiendo)", before + got, total)
                tmp = os.path.join(FOLDER, ".nuevo")  # recién al final toma su nombre: nunca queda a medias
                shutil.rmtree(tmp, ignore_errors=True)
                with tarfile.open(part) as t:
                    t.extractall(tmp, filter="data")
                folder = name.removesuffix(".tar.bz2")
                os.replace(os.path.join(tmp, folder), os.path.join(FOLDER, folder))
                shutil.rmtree(tmp, ignore_errors=True)
            else:
                os.replace(part, target)
        finally:
            if os.path.exists(part):
                os.unlink(part)
        before += size


if __name__ == "__main__":
    fetch(lambda what, done, total: print(f"\r{done / total:4.0%}  {what:45}", end="", file=sys.stderr, flush=True))
    print(tr("Listo: están todos los modelos."))
