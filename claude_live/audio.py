"""Oídos y boca: micrófono -> texto con tiempos, y texto -> parlantes. Todo local."""
import collections
import os
import queue
import re
import threading
import time

import numpy as np
import sherpa_onnx as so

from .i18n import SPEECH, STT, spoken, tr
from .models import FOLDER
from .sound import Mic, Speaker, resample
from .voices import DEFAULT, VoiceError, Voices, one, online

RATE = 16000
CHUNK = 512  # ventana de Silero a 16 kHz (32 ms)
WARMUP_S = 0.12  # al abrir el micrófono hay un golpe de continua: se descarta


HIST_S = 90  # audio crudo guardado, para no comerse los bordes de las frases
PRE_S, POST_S = 0.45, 0.2
TAIL_S = 25
# Lo que el reconocedor inventa con ruiditos: muletillas y retazos en inglés.
NOISE = {"mm", "mmm", "mhm", "hm", "hmm", "uh", "um", "ah", "eh", "oh", "yeah", "yes", "the", "you", "thank",
         "thanks", "it", "is", "and", "so", "i", "what", "bye"}


def plain_words(text):
    return re.findall(r"\w+", text.lower())


# Un «no» nunca se descarta como ruido: puede estar frenando un permiso.
STOP = {"no", "pará", "cancelar", "cancelá", "negar", "nunca", "tampoco"}


def is_noise(text):
    w = plain_words(text)
    if SPEECH != "es":
        return not w
    if STOP & set(w):
        return False
    return not w or len("".join(w)) < 2 or w == ["the", "owners"] or all(x in NOISE for x in w)


def is_echo(text, said):
    """¿Es la propia voz de Claude que volvió por el micrófono?"""
    w = plain_words(text)
    if len(w) < 3 or STOP.intersection(w):
        return False
    return " " + " ".join(w) + " " in " " + " ".join(plain_words(said)) + " "


def playback_echo(x, at, reference):
    """Correlación normalizada con el audio local, tolerando latencia del parlante y del mic."""
    if reference is None:
        return False
    started, samples = reference
    end = round((at - started) * RATE)
    # Se busca sólo cerca del instante capturado, nunca en frases futuras.
    ref = samples[max(0, end - len(x) - int(0.65 * RATE)):max(0, end)]
    power = float(x @ x)
    if len(ref) < len(x) or power < len(x) * 1e-7:
        return False
    cross = np.correlate(ref, x, mode="valid")
    energy = np.cumsum(np.r_[0., ref * ref], dtype=np.float64)
    windows = energy[len(x):] - energy[:-len(x)]
    # Un segundo hablante reduce la similitud. Dejarlo pasar para poder interrumpir.
    return bool(np.any(cross ** 2 > 0.72 ** 2 * power * np.maximum(windows, 1e-6)))


# Si la frase quedó colgada de una de éstas, falta algo: se espera más.
HANGING = {"y", "e", "o", "u", "que", "porque", "pero", "entonces", "con", "de", "del", "la", "el", "los", "las",
           "un", "una", "en", "a", "al", "para", "por", "si", "como", "cuando", "este", "eh", "mi", "tu", "su"}


def unfinished(text):
    w = plain_words(text)
    return bool(w) and ((SPEECH == "es" and w[-1] in HANGING) or text.rstrip().endswith((",", "...", "…")))


def words_with_times(tokens, stamps, t0):
    """Une los tokens del reconocedor en palabras: [(palabra, instante)]."""
    out = []
    for tok, ts in zip(tokens, stamps):
        if tok.startswith((" ", "▁")) or not out:
            out.append([tok.strip(" ▁"), t0 + ts])
        else:
            out[-1][0] += tok
    return [(w, t) for w, t in out if w]


now0 = time.monotonic


STANDBY_S = 6.0  # en pausa, los tramos más largos que esto no son una orden


class Ears(threading.Thread):
    """on_partial(texto) por tramo; on_text(texto, palabras) al cerrar el turno.

    Automático: el turno lo cierra el silencio. Manual: va de begin() a finish(), con todas las pausas adentro."""

    def __init__(self, on_text, on_partial, on_state, on_level, on_barge, on_error, device=None, sink=None):
        super().__init__(daemon=True)
        self.on_text, self.on_state, self.on_level = on_text, on_state, on_level
        self.on_barge, self.on_error = on_barge, on_error
        self.on_partial = on_partial
        self.pause = 2.0  # silencio que cierra el turno
        self.manual = False
        self.brand = False  # con palabra de activación: el reconocedor aprende el nombre «OrbWisp»
        self.standby = False  # pausada por voz: sólo importan las frases cortas
        self.recording = False  # sólo en manual
        self._end_at = None  # cierre pedido con el botón
        self._drop = False
        self._extra = 0.0
        self._live = False  # hay habla o un turno abierto
        self._undone = 0  # tramos sin transcribir
        self.reference = lambda: None
        self.said = lambda: ""  # lo último que dijo Claude
        self.mic = Mic(device, sink)
        self.open_mic = False  # con cancelación de eco se escucha aunque la IA hable
        self._muted = self.headphones = False
        self.epoch = self._capture_epoch = self._decode_epoch = 0
        self.speaking = lambda: False
        self._stop = threading.Event()
        self._jobs = queue.Queue()

    @property
    def muted(self):
        return self._muted

    @muted.setter
    def muted(self, value):
        if self._muted != value:
            self._muted = value
            self.invalidate()

    def invalidate(self):
        self.epoch += 1
        self._live = self.recording = self._drop = False
        self._end_at = None
        self._extra = 0.0

    def begin(self):
        self._end_at, self._drop = None, False
        self.recording = True

    def finish(self, discard=False):
        """Cierra el turno ya; deja un instante para que llegue la última sílaba."""
        self._drop = discard
        self._end_at = time.monotonic() + (0 if discard else 0.35)

    def engaged(self):
        return self._live or self._undone > 0

    def _put(self, job):
        self._undone += 1
        self._jobs.put((self._capture_epoch, job))

    def _load(self):
        from faster_whisper import WhisperModel
        self.stt = WhisperModel(os.path.join(FOLDER, "whisper-small-es"), device="cpu",
                                compute_type="int8", cpu_threads=4, local_files_only=True)
        cfg = so.VadModelConfig()
        cfg.silero_vad.model = one("silero_vad.onnx")
        cfg.silero_vad.threshold = 0.4
        cfg.silero_vad.min_silence_duration = 0.6
        cfg.silero_vad.min_speech_duration = 0.2
        cfg.silero_vad.max_speech_duration = 25
        cfg.sample_rate = RATE
        self.vad = so.VoiceActivityDetector(cfg, buffer_size_in_seconds=60)

    def run(self):
        try:
            self._load()
        except (RuntimeError, OSError, ValueError, IndexError) as e:
            self.on_error(str(e))
            return
        threading.Thread(target=self._transcribe, daemon=True).start()
        told = started = False
        while not self._stop.is_set():
            if self.muted:
                if started:
                    self.mic.close()
                    started = False
                self._stop.wait(0.08)
                continue
            if not started:
                self.open_mic = self.mic.start()
                started = True
                if not self.open_mic:
                    self.on_error(tr("Sin cancelación de eco: no te escucho mientras hablo."))
                if self.muted or self._stop.is_set():
                    self.mic.close()
                    started = False
                    continue
            self._capture_epoch = self.epoch
            why, t = tr("Se cortó el micrófono o no hay ninguno conectado. Sigo probando."), time.monotonic()
            try:
                self._listen()
            except (OSError, RuntimeError, ValueError) as e:  # sin micrófono, sin permiso, o el sistema de sonido no responde
                why = f"No pude abrir el micrófono; reintento. ({e})"
            if self._capture_epoch != self.epoch:
                self.mic.close()
                started = False
                continue
            if not self._stop.is_set():
                if time.monotonic() - t > 5:
                    told = False  # venía andando: es un corte nuevo
                if not told:  # una sola vez, aunque siga sin haber micrófono
                    self.on_error(why)
                told = True
                time.sleep(1.5)

    def silent(self, manual, recording):
        if self.muted or manual:
            return self.muted or not recording
        return self.speaking() and not (self.open_mic or self.headphones)

    def _listen(self):
        self.mic.open()
        self.vad.reset()
        skip, fed, base, dc = int(WARMUP_S * RATE), 0, None, 0.0
        talking, barged, n, over = False, False, 0, 0.0
        hist = np.zeros(HIST_S * RATE, np.float32)
        cut_at, quiet, open_turn, was_rec = 0, now0(), False, False
        seg0, mode = 0, self.manual  # seg0: muestra en la que el detector empezó a contar

        def restart_vad(at):
            nonlocal seg0
            self.vad.reset()
            while not self.vad.empty():
                self.vad.pop()
            seg0 = at

        while not self._stop.is_set():
            raw = self.mic.read(CHUNK)
            now = time.monotonic()
            if self.epoch != self._capture_epoch or len(raw) < CHUNK:
                return
            if skip > 0 and not self.recording:
                skip -= CHUNK
                continue
            x = raw.astype(np.float32) / 32768
            if not self.open_mic:  # el cancelador ya filtra la continua
                dc += 0.02 * (float(x.mean()) - dc)
                x = x - dc
            fed += CHUNK
            # Instante real de la muestra 0: la menor demora observada.
            start = now - fed / RATE
            base = start if base is None else min(base + 1e-5, start)
            if self.manual != mode:  # cambio de modo: lo que estaba a medias se descarta
                mode = self.manual
                if open_turn:
                    self._put(("drop", None))
                open_turn = was_rec = False
                restart_vad(fed - CHUNK)
                cut_at = fed - CHUNK
            rec = mode and self.recording
            silent = self.silent(mode, rec)
            if rec and not was_rec:  # arranca un turno manual: nada de lo anterior entra
                restart_vad(fed - CHUNK)
                cut_at = fed - CHUNK
                open_turn = True
            was_rec = rec
            if silent or (not mode and not self.headphones and playback_echo(x, now, self.reference())):
                x = np.zeros_like(x)  # se mantiene la cuenta de muestras
            hist[np.arange(fed - CHUNK, fed) % len(hist)] = x
            n += 1
            if n % 3 == 0:
                self.on_level(float(np.sqrt((x ** 2).mean())))
            self.vad.accept_waveform(x)
            active = self.vad.is_speech_detected() and not silent
            if active != talking:
                talking = active
                self.on_state(talking)
            # Con 0,16 s de voz, aunque sea entrecortada, Claude se calla o ni arranca.
            over = over + CHUNK / RATE if talking else max(0.0, over - CHUNK / RATE / 4)
            if talking and over > 0.16 and not barged:
                self.on_barge()
                barged = True
            if not talking and barged:
                over, barged = 0.0, False
            ending = self._end_at is not None and now >= self._end_at
            if ending:
                self.vad.flush()
            while not self.vad.empty():
                seg = self.vad.front
                at = seg.start + seg0
                # En manual se incluye también lo que el detector no tomó como voz.
                lo = max(cut_at, at - int((3 if mode else PRE_S) * RATE), fed - len(hist), 0)
                hi = min(fed, at + len(seg.samples) + int(POST_S * RATE))
                self.vad.pop()
                cut_at = hi
                if not open_turn:
                    open_turn = True
                if hi > lo:
                    self._put((base + lo / RATE, hist[np.arange(lo, hi) % len(hist)]))
            if ending and mode and open_turn and not self._drop:
                lo = max(cut_at, fed - TAIL_S * RATE)
                if fed - lo > 0.4 * RATE and np.max(np.abs(hist[np.arange(lo, fed) % len(hist)])) > 0.012:  # la cola, por si quedó algo dicho bajito
                    self._put((base + lo / RATE, hist[np.arange(lo, fed) % len(hist)]))
                cut_at = fed
            if talking:
                quiet = now
            if open_turn and (ending or not mode and not talking and not self._undone
                              and now - quiet > max(0.0, self.pause + self._extra - 0.6)):
                # Los fragmentos se decodifican una sola vez y se conservan en orden.
                self._put(("drop", None) if self._drop else (None, None))
                open_turn = False
            if ending:
                restart_vad(fed)
                self._end_at, self._drop, self.recording = None, False, False
            self._live = talking or open_turn

    def _prompt(self, language):
        base = "Conversación en español rioplatense de Argentina. Che, mirá, fijate, podés, avisame, pará, dale." \
            if language == "es" else ""
        if self.brand:
            base += " Oye OrbWisp. OrbWisp, abrí la carpeta." if language == "es" else " Hey OrbWisp. OrbWisp."
        return base.strip() or None

    def _decode(self, t0, samples, language=STT):
        if not language:
            return "", []
        if not len(samples) or np.max(np.abs(samples)) < 0.003:
            return "", []
        segments, _ = self.stt.transcribe(
            samples, language=language, task="transcribe", beam_size=3, word_timestamps=True,
            condition_on_previous_text=False, temperature=0.0, vad_filter=False,
            initial_prompt=self._prompt(language))
        parts, marks = [], []
        for seg in segments:
            if seg.no_speech_prob > 0.65 and seg.avg_logprob < -0.65:
                continue
            parts.append(seg.text.strip())
            marks.extend((w.word.strip(), t0 + w.start) for w in seg.words or [] if w.word.strip())
        return " ".join(parts), marks

    def _transcribe(self):
        self._said_now = ([], [])
        while True:
            epoch, job = self._jobs.get()
            try:
                if epoch == self.epoch:
                    if self._decode_epoch != epoch:
                        self._said_now = ([], [])
                        self._decode_epoch = epoch
                    self._job(*job)
            except (RuntimeError, ValueError, OSError) as e:
                self.on_error(f"No pude transcribir: {e}")
            finally:
                self._undone -= 1

    def _job(self, t0, samples):
        text, words = self._said_now
        if t0 is None or t0 == "drop":
            self._said_now, self._extra = ([], []), 0.0
            full = " ".join(text)
            bad = t0 == "drop" or is_noise(full) or (not self.manual and is_echo(full, self.said()))
            if self.epoch != self._decode_epoch:
                return
            self.on_text("" if bad else full, None if t0 == "drop" else words)
            return
        if self.standby and len(samples) > STANDBY_S * RATE:
            return  # una charla larga (un video, por ejemplo) no se descifra: ahorra batería
        # La referencia puede vencer durante una transcripción lenta.
        said = "" if self.manual else self.said()
        got, marks = self._decode(t0, samples)
        if self.epoch != self._decode_epoch:
            return
        if not got or is_noise(got) and (not text or all(w in NOISE for w in plain_words(got))):
            return
        if said and is_echo(got, said):
            return  # no sumar el eco a una intervención real que venga después
        text.append(got)
        words.extend(marks)
        full = " ".join(text)
        self._extra = 1.5 if unfinished(full) else 0.0
        if self.manual or not is_echo(full, self.said()):
            self.on_partial(full)

    def stop(self):
        self._stop.set()
        self.mic.close()


class SentenceSplitter:
    """Recibe la respuesta en pedazos y devuelve frases listas para decir."""

    def __init__(self):
        self.buf, self.code = "", False

    def feed(self, piece, final=False):
        self.buf += piece
        out = []
        while True:
            m = re.search(r"```|`[^`\n]+`|[。！？؟।]|[.!?…:;](?=\s)|\n", self.buf)
            if not m:
                break
            if not self.code and m.group().startswith("`") and m.group() != "```":
                value = m.group()[1:-1]
                if not re.fullmatch(r"[\w.-]+", value):
                    value = "el código en pantalla" if SPEECH == "es" else "code"
                self.buf = self.buf[:m.start()] + value + self.buf[m.end():]
                continue
            if not self.code and not final and "`" in self.buf[:m.start()] and m.group() != "\n":
                break  # el código en línea puede llegar partido entre dos eventos
            head, self.buf = self.buf[:m.end()], self.buf[m.end():]
            if m.group() == "```":
                if not self.code:
                    out += [head[:-3], spoken("Te dejé el código en pantalla.")]
                self.code = not self.code
            elif not self.code:
                out.append(head)
        if final:
            if not self.code:
                out.append(self.buf)
            self.buf, self.code = "", False
        return [s for s in map(speakable, out) if s]


def speakable(s):
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"https?://\S+", "el enlace" if SPEECH == "es" else "URL", s)
    s = re.sub(r"^\s*(#+|[-*]|\d+\.)\s+", "", s)
    s = re.sub(r"[*`_|#]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s if re.search(r"\w", s) else ""


class Mouth:
    """Cola de frases -> síntesis -> parlante. stop() corta en el acto."""

    def __init__(self, on_state, on_error, sink=None, on_say=lambda text: None):
        self.on_state, self.on_error, self.on_say = on_state, on_error, on_say
        self.out, self._sounding = Speaker(sink), False
        self._env, self._t0 = [], 0.0
        self.enabled = True
        self.voice, self.speed = DEFAULT, 1.08
        self.voices, self._offline = Voices(), 0.0
        self._failed = None  # la voz que falló hace poco: no se insiste con cada frase
        self.paused = False
        self.recent = collections.deque(maxlen=6)
        self.reference = None
        self._gen = 0
        self._lock = threading.Lock()
        self._pending = 0
        self._until = 0.0
        self._text, self._audio = queue.Queue(), queue.Queue()
        threading.Thread(target=self._synth, daemon=True).start()
        threading.Thread(target=self._play, daemon=True).start()

    def say(self, text):
        if self.enabled and text:
            with self._lock:
                self._pending += 1
                self._text.put((self._gen, text))

    def speaking(self):
        return self._pending > 0 or time.monotonic() < self._until

    def recent_text(self):
        # Silero necesita 600 ms de silencio y Whisper termina después de la reproducción.
        with self._lock:
            if self._sounding or time.monotonic() < self._until + 3:
                return " ".join(self.recent)
            return ""

    def audible(self):
        return (self._sounding and not self.paused) or time.monotonic() < self._until

    def pause(self):
        """Silencio inmediato, recuperable: por si era sólo un ruido. Tampoco arranca nada nuevo."""
        with self._lock:
            if self._sounding and not self.paused:
                self._paused_at = time.monotonic()
                self.out.pause()
            self.paused = True

    def level(self):
        """Volumen de lo que está sonando, para dibujarlo."""
        i = int((time.monotonic() - self._t0 - 0.08) * 50)
        return self._env[i] if not self.paused and 0 <= i < len(self._env) else 0.0

    def resume(self):
        with self._lock:
            if self.paused and self._sounding:
                if self.reference is not None:
                    start, samples = self.reference
                    self.reference = (start + time.monotonic() - self._paused_at, samples)
                self.out.resume()
            self.paused = False

    def retry(self):
        """Se eligió una voz a propósito: se prueba aunque recién haya fallado."""
        self._offline = 0.0

    def stop(self):
        with self._lock:
            self._gen += 1
            self._pending = 0
            self._until = 0.0
            self.reference = None
            self.recent.clear()
            self.paused = False
            if self._sounding:
                self.out.kill()

    def _make(self, text):
        """Si la voz elegida falla, sigue con Daniela en vez de quedarse muda."""
        voice = self.voice
        if voice == self._failed and time.monotonic() < self._offline:
            voice = DEFAULT
        for v in dict.fromkeys((voice, DEFAULT)):
            if v == "text":
                return None
            try:
                return self.voices.speak(v, text, self.speed)
            except Exception as e:  # noqa: BLE001 — aislar fallas de plugins de voz y usar la voz local
                if v != DEFAULT:
                    self._failed, self._offline = v, time.monotonic() + 60
                why = str(e) if isinstance(e, VoiceError) else tr("La voz por internet no responde.") if online(v) \
                    else f"No pude usar esa voz: {e}"
                self.on_error(why + (tr(" Sigo con Daniela.") if v != DEFAULT and SPEECH == "es" else ""))
        return None

    def _done(self, gen):
        with self._lock:
            if gen == self._gen:
                self._pending -= 1

    def _synth(self):
        while True:
            gen, text = self._text.get()
            if gen != self._gen:
                self._done(gen)
                continue
            made = self._make(text)
            if made is None:
                self._done(gen)
                continue
            x, rate = made
            pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
            step = rate // 50
            env = [float(np.sqrt(np.mean(b.astype(np.float32) ** 2))) / 32768
                   for b in np.split(pcm, range(step, len(pcm), step)) if len(b)]
            self._audio.put((gen, rate, pcm, text, env))

    def _play(self):
        while True:
            item = self._audio.get()
            while item:
                gen, rate, pcm, text, env = item
                ref = resample(pcm, rate, RATE).astype(np.float32) / 32768 if gen == self._gen and len(pcm) else None
                while self.paused and gen == self._gen:
                    time.sleep(0.03)
                if gen == self._gen:
                    self.on_state(True)
                    with self._lock:
                        if self.paused or gen != self._gen:
                            continue  # justo te pusiste a hablar: vuelve a esperar
                        try:
                            self.out.begin(rate)
                            if ref is not None:
                                self.reference = (time.monotonic(), ref)
                            self._sounding = True
                            self.recent.append(text)
                        except (RuntimeError, OSError, ValueError) as e:
                            self.on_error(f"No pude usar el parlante: {e}")
                    if self._sounding:
                        self._env, self._t0 = env, time.monotonic()
                        self.on_say(text)
                        self.out.finish(pcm)  # vuelve al terminar de sonar
                        with self._lock:
                            self._sounding = False
                            if gen == self._gen:
                                self._until = time.monotonic() + 0.25
                    self._env = []
                self._done(gen)
                try:
                    item = self._audio.get(timeout=0.05 if self._pending == 0 else 3)
                except queue.Empty:
                    item = None
            self.on_state(False)
