"""Las voces. En la PC: Daniela (Piper), Supertonic y Pocket TTS, que además clona. Por internet: Microsoft y ElevenLabs."""
from .i18n import INFO, SPEECH, tr
import glob
import hashlib
import io
import json
import os
import platform
import re
import subprocess
import tarfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile

import numpy as np
import sherpa_onnx as so

from .system import DATA, MAC, QUIET, TEXT, WINDOWS, ffmpeg, secret
from .system import save_secret as _save

MODELS = os.path.join(DATA, "models")
CLONES = os.path.join(DATA, "voces")
POCKET = os.path.join(DATA, "pocket")
DEFAULT = "daniela" if SPEECH == "es" else "super:0" if INFO["local"] else "text"
SPEEDS = ((tr("Tranquila"), 0.95), (tr("Normal"), 1.08), (tr("Rápida"), 1.25))
NEAR, LOCAL, CLOUD, ELEVEN, MINE = tr("Rioplatenses"), tr("En tu PC"), tr("Microsoft, por internet"), tr("ElevenLabs, tu cuenta"), tr("Tus voces clonadas")
COUNTRIES = {"AR": "Argentina", "UY": "Uruguay", "BO": "Bolivia", "CL": "Chile", "CO": "Colombia", "CR": "Costa Rica",
             "CU": "Cuba", "DO": "Rep. Dominicana", "EC": "Ecuador", "SV": "El Salvador", "ES": "España",
             "GQ": "Guinea Ecuatorial", "GT": "Guatemala", "HN": "Honduras", "MX": "México", "NI": "Nicaragua",
             "PA": "Panamá", "PY": "Paraguay", "PE": "Perú", "PR": "Puerto Rico", "US": "Estados Unidos", "VE": "Venezuela"}
EDGE = ["AR-Elena", "AR-Tomas", "UY-Valentina", "UY-Mateo", "PY-Tania", "PY-Mario", "CL-Catalina", "CL-Lorenzo", "BO-Sofia", "BO-Marcelo", "PE-Camila", "PE-Alex", "CO-Salome", "CO-Gonzalo", "VE-Paola", "VE-Sebastian", "EC-Andrea", "EC-Luis", "MX-Dalia", "MX-Jorge", "ES-Ximena", "ES-Elvira", "ES-Alvaro", "US-Paloma", "US-Alonso", "CR-Maria", "CR-Juan", "CU-Belkys", "CU-Manuel", "DO-Ramona", "DO-Emilio", "SV-Lorena", "SV-Rodrigo", "GT-Marta", "GT-Andres", "HN-Karla", "HN-Carlos", "NI-Yolanda", "NI-Federico", "PA-Margarita", "PA-Roberto", "PR-Karina", "PR-Victor", "GQ-Teresa", "GQ-Javier"]
ACCENTS = {"Tomas": "Tomás", "Sofia": "Sofía", "Salome": "Salomé", "Sebastian": "Sebastián", "Alvaro": "Álvaro",
           "Maria": "María", "Andres": "Andrés", "Victor": "Víctor"}
# Pocket TTS en español: Lola es la nativa; las demás conservan algo del acento de su idioma.
POCKET_VOICES = ["lola:español", "alba:inglés", "anna:inglés", "azelma:inglés", "caro_davy:inglés", "cosette:inglés", "eponine:inglés", "eve:inglés", "fantine:inglés", "jane:inglés", "mary:inglés", "vera:inglés", "estelle:francés", "giovanni:italiano", "rafael:portugués", "juergen:alemán", "daan:neerlandés", "bill_boerst:inglés", "charles:inglés", "george:inglés", "javert:inglés", "jean:inglés", "marius:inglés", "michael:inglés", "paul:inglés", "peter_yearsley:inglés", "stuart_bell:inglés"]
POCKET_BASE = "https://github.com/kyutai-labs/pocket-tts/releases/download/v4.0.1/pocket-tts-3.3.0-"
POCKET_BUILDS = {  # sistema y procesador: (archivo, SHA-256)
    "linux-x86_64": ("x86_64-unknown-linux-gnu.tar.gz", "9abff0aa138a804e44052952d8c3bdaae247fb267ca8f4b83fe178897d1a0559"),
    "linux-arm64": ("aarch64-unknown-linux-gnu.tar.gz", "2b9a727bffd86ea6d73370d675cbd91a7db118f11b7f5a60343c2d5da12b187a"),
    "win-x86_64": ("x86_64-pc-windows-msvc.zip", "98753041f2e65744b989776f87bccb93f1f574a08afe1890c5427ec94cd6309c"),
    "mac-arm64": ("aarch64-apple-darwin.tar.gz", "ee9ca6c7c000ee72c5846e3a8ba01d08f56636d94a614d2259c3f12b8fd69afa"),
    "mac-x86_64": ("x86_64-apple-darwin.tar.gz", "f04baa94d4fc47a689cc9f11ca2b0ba869dc002f9e78e15d387c6ecaeb1d654b"),
}

class VoiceError(Exception):
    """Motivo entendible para el usuario."""


def save_secret(name, value):
    if not _save(name, value):
        raise VoiceError(tr("No pude guardar la clave en el llavero del sistema."))


def one(pattern):
    found = glob.glob(os.path.join(MODELS, pattern))
    if not found:
        raise FileNotFoundError(f"Falta el modelo {pattern} en {MODELS}.")
    return found[0]  # las carpetas se piden con «/» al final


def pocket_bin():
    exe = "pocket-tts.exe" if WINDOWS else "pocket-tts"
    found = glob.glob(os.path.join(POCKET, "pocket-tts-*", exe)) + glob.glob(os.path.join(POCKET, exe))
    return found[0] if found else None


def clones():
    return sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(CLONES, "*.wav")))


def catalog(eleven=()):
    """[(clave, nombre, detalle, grupo)] de todo lo que se puede elegir hoy."""
    if SPEECH != "es":
        out = [(f"super:{i}", f"Supertonic {i+1}", INFO["name"], LOCAL) for i in range(10)] if INFO["local"] else []
        if not out:
            out.append(("text", tr("Solo texto"), INFO["name"], LOCAL))
        return out + [("edge:" + v, v.split("-")[-1].removesuffix("Neural"), INFO["name"], CLOUD)
                      for v in INFO["edge"]]
    out = [("clone:" + n, n, tr("clonada en tu PC"), MINE) for n in clones()]
    edge = [("edge:" + v, ACCENTS.get(v[3:], v[3:]), COUNTRIES[v[:2]], CLOUD) for v in EDGE]
    out.append((DEFAULT, "Daniela", tr("Argentina, en tu PC"), NEAR))
    out += [(k, n, d + tr(", por internet"), NEAR) for k, n, d, _ in edge[:4]]
    out += [(f"super:{i}", f"Mujer {i + 1}" if i < 5 else f"Hombre {i - 4}", tr("español neutro"), LOCAL) for i in range(10)]
    if pocket_bin():
        for v in POCKET_VOICES:
            who, lang = v.split(":")
            out.append(("pocket:" + who, who.replace("_", " ").title(),
                        "español" if lang == "español" else f"acento {lang}", LOCAL))
    out += [("eleven:" + v["id"], v["name"], v["detail"], ELEVEN) for v in eleven]
    return out + edge[4:]


def online(voice):
    return voice.startswith(("edge:", "eleven:"))


# --- ElevenLabs

ELEVEN_API = "https://api.elevenlabs.io"


def _eleven(path, key, body=None):
    req = urllib.request.Request(ELEVEN_API + path, None if body is None else json.dumps(body).encode(),
                                 {"xi-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        if e.code == 401 and "quota" not in text:
            raise VoiceError(tr("ElevenLabs no aceptó la clave.")) from e
        if "quota" in text or e.code == 429:
            raise VoiceError(tr("Se terminó el cupo de ElevenLabs, o hay demasiados pedidos juntos.")) from e
        if e.code in (402, 403):
            raise VoiceError(tr("Tu plan de ElevenLabs no permite usar esa voz por fuera de su web.")) from e
        raise VoiceError(f"ElevenLabs contestó con el error {e.code}.") from e
    except OSError as e:
        raise VoiceError(tr("ElevenLabs no responde.")) from e


def eleven_voices(key):
    out = []
    for v in json.loads(_eleven("/v2/voices?page_size=100", key))["voices"]:
        labels = v.get("labels") or {}
        detail = ", ".join(filter(None, (labels.get("accent"), labels.get("gender")))) or v.get("category") or ""
        out.append({"id": v["voice_id"], "name": v["name"], "detail": "clonada" if v.get("category") == "cloned" else detail})
    return out


# --- Pocket TTS: un servidor local propio, sólo en 127.0.0.1

def install_pocket():
    """Baja el programa (8 MB) y verifica su huella; el modelo (~220 MB) lo baja él la primera vez."""
    cpu = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"
    build = POCKET_BUILDS.get(f"{'win' if WINDOWS else 'mac' if MAC else 'linux'}-{cpu}")
    if not build:
        raise VoiceError(tr("Pocket TTS no tiene versión para este procesador."))
    os.makedirs(POCKET, exist_ok=True)
    with urllib.request.urlopen(POCKET_BASE + build[0], timeout=60) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != build[1]:
        raise VoiceError(tr("La descarga de Pocket TTS no coincide con la original; no la instalé."))
    if build[0].endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(POCKET)
    else:
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            t.extractall(POCKET, filter="data")


def pocket_env():
    env = {**os.environ, "HF_HOME": os.path.join(POCKET, "hf"), "HF_HUB_DISABLE_TELEMETRY": "1"}
    token = secret("huggingface")
    if token:
        env["HF_TOKEN"] = token
    return env


def add_clone(name, audio):
    """Prepara una voz a partir de un audio: 30 s como mucho, y la prueba antes de darla por buena."""
    name = re.sub(r"[^\w -]", "", name).strip()[:40]
    if not name:
        raise VoiceError(tr("Poné un nombre para la voz."))
    os.makedirs(CLONES, mode=0o700, exist_ok=True)
    wav, state = (os.path.join(CLONES, name + ext) for ext in (".wav", ".safetensors"))
    if os.path.exists(wav):
        raise VoiceError(tr("Ya hay una voz con ese nombre."))
    r = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", audio, "-t", "30", "-ac", "1", "-ar", "24000", wav],
                       check=False, capture_output=True, **TEXT, **QUIET)
    try:
        if r.returncode:
            raise VoiceError(tr("No pude leer ese audio."))
        if os.path.getsize(wav) < 24000 * 2 * 5:
            raise VoiceError(tr("El audio es muy corto: hacen falta al menos 5 segundos."))
        r = subprocess.run([pocket_bin(), "export-voice", wav, state, "--language", "spanish"],
                           check=False, capture_output=True, env=pocket_env(), timeout=600, **TEXT, **QUIET)
        if r.returncode or not os.path.exists(state):
            text = r.stdout + r.stderr
            if "accept the terms" in text or "voice cloning" in text:
                raise VoiceError(tr("Falta aceptar las condiciones de Kyutai o la clave de Hugging Face no sirve."))
            raise VoiceError(tr("No pude clonar la voz: ") + (text.strip().splitlines() or [tr("sin detalle")])[-1][:200])
    except (VoiceError, OSError, subprocess.TimeoutExpired):
        for p in (wav, state):
            if os.path.exists(p):
                os.unlink(p)
        raise
    return name


def remove_clone(name):
    for ext in (".wav", ".safetensors"):
        p = os.path.join(CLONES, name + ext)
        if os.path.exists(p):
            os.unlink(p)


class Pocket:
    """Un proceso por voz clonada en uso, o uno para todas las de fábrica."""

    def __init__(self):
        self.proc, self.default, self.port = None, None, 0
        self.lock = threading.Lock()

    def speak(self, text, voice="", default=""):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None or default and default != self.default:
                self._start(default)
            mark = uuid.uuid4().hex
            parts = [("text", text)] + ([("voice_url", voice)] if voice else [])
            body = "".join(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in parts)
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}/tts", (body + f"--{mark}--\r\n").encode(),
                                         {"Content-Type": f"multipart/form-data; boundary={mark}"})
            with urllib.request.urlopen(req, timeout=60) as r:
                wav = r.read()
        at = wav.index(b"data") + 8
        raw = wav[at:at + (len(wav) - at) // 2 * 2]
        return np.frombuffer(raw, np.int16).astype(np.float32) / 32768, int.from_bytes(wav[24:28], "little")

    def _start(self, default):
        self.stop()
        exe = pocket_bin()
        if not exe:
            raise VoiceError(tr("Falta instalar las voces extra."))
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        cmd = [exe, "serve", "--host", "127.0.0.1", "--port", str(self.port), "--language", "spanish"]
        if default:
            cmd += ["--default-voice", default]
        self.default = default
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=pocket_env(), **QUIET)
        end = time.monotonic() + 300  # la primera vez baja el modelo
        while time.monotonic() < end and self.proc.poll() is None:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=2).close()
                return
            except OSError:
                time.sleep(0.2)
        self.stop()
        raise VoiceError(tr("Pocket TTS no arrancó."))

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc = None


def _engine(**kind):
    return so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(num_threads=4, **kind)))


def trim(x, rate, level=0.01):
    """Saca el silencio de las puntas y deja un respiro corto."""
    loud = np.flatnonzero(np.abs(x) > level)
    if not len(loud):
        return x[:0]
    return x[max(0, loud[0] - int(0.03 * rate)):loud[-1] + int(0.18 * rate)]


def faster(x, rate, speed):
    """Cambia la velocidad sin cambiar el tono, para los motores que no lo traen."""
    if abs(speed - 1) < 0.03:
        return x
    raw = subprocess.run([ffmpeg(), "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-",
                          "-af", f"atempo={speed}", "-f", "f32le", "-"], input=x.astype(np.float32).tobytes(),
                         capture_output=True, check=True, timeout=10, **QUIET).stdout
    return np.frombuffer(raw, np.float32)


class Voices:
    def __init__(self):
        self.loaded, self.pocket = {}, Pocket()
        self.eleven_key = None

    def speak(self, voice, text, speed):
        """(muestras float32, frecuencia). Puede tardar o fallar si es por internet."""
        kind, _, who = voice.partition(":")
        if kind == "edge":
            x, rate = self._edge(who, text, speed)
        elif kind == "eleven":
            if self.eleven_key is None:
                self.eleven_key = secret("elevenlabs")
            raw = _eleven(f"/v1/text-to-speech/{who}/stream?output_format=pcm_24000", self.eleven_key, {
                "text": text, "model_id": "eleven_flash_v2_5", "language_code": "es",
                "voice_settings": {"speed": min(1.2, max(0.7, speed))}})
            x, rate = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32) / 32768, 24000
        elif kind == "pocket":
            x, rate = self.pocket.speak(text, voice=who)
            x = faster(x, rate, speed)
        elif kind == "clone":
            state = os.path.join(CLONES, who + ".safetensors")
            if not os.path.exists(state):
                raise VoiceError(tr("Esa voz clonada ya no está."))
            x, rate = self.pocket.speak(text, default=state)
            x = faster(x, rate, speed)
        else:
            x, rate = self._sherpa(kind, who, text, speed)
        return trim(x, rate), rate

    def _sherpa(self, kind, who, text, speed):
        if kind not in self.loaded:
            self.loaded[kind] = self._super() if kind == "super" else self._daniela()
        tts = self.loaded[kind]
        if kind == "super":
            g = so.GenerationConfig()
            g.sid, g.num_steps, g.speed, g.extra = int(who), 5, speed, {"lang": SPEECH}
            a = tts.generate(text, g)
        else:
            a = tts.generate(text, speed=speed)
        return np.array(a.samples, np.float32), a.sample_rate

    @staticmethod
    def _daniela():
        d = one("vits-piper-es_AR-daniela*/")
        return _engine(vits=so.OfflineTtsVitsModelConfig(
            model=glob.glob(d + "*.onnx")[0], tokens=d + "tokens.txt", data_dir=d + "espeak-ng-data"))

    @staticmethod
    def _super():
        d = one("sherpa-onnx-supertonic-3*/")
        return _engine(supertonic=so.OfflineTtsSupertonicModelConfig(
            *(d + f + ".int8.onnx" for f in ("duration_predictor", "text_encoder", "vector_estimator", "vocoder")),
            d + "tts.json", d + "unicode_indexer.bin", d + "voice.bin"))

    @staticmethod
    def _edge(who, text, speed):
        import edge_tts
        talk = edge_tts.Communicate(text, who if who in INFO["edge"] else f"es-{who}Neural", rate=f"{round((speed - 1) * 100):+d}%",
                                    connect_timeout=4, receive_timeout=6)
        mp3 = b"".join(c["data"] for c in talk.stream_sync() if c["type"] == "audio")
        raw = subprocess.run([ffmpeg(), "-v", "error", "-i", "-", "-f", "f32le", "-ac", "1", "-ar", "24000", "-"],
                             input=mp3, capture_output=True, check=True, timeout=10, **QUIET).stdout
        return np.frombuffer(raw, np.float32), 24000
