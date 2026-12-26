"""Micrófono y parlante. En Linux, PulseAudio/PipeWire; en Windows y Mac, PortAudio con cancelación de eco propia.

Los dos ofrecen lo mismo: Mic(dispositivo, salida) con start/open/read/close, y Speaker(salida) con
play/pause/resume/kill."""
import signal
import subprocess
import threading
import time

import numpy as np

from . import system
from .echo import SOURCE, EchoCancel

RATE = 16000


class PulseMic:
    def __init__(self, device=None, sink=None):
        self.device, self.echo, self.proc = device, None, None
        self.original, self.sink = device, sink

    def start(self):
        """True si queda sin eco: así se puede escuchar mientras la IA habla."""
        self.device = self.original
        self.echo = EchoCancel(self.device, self.sink)
        ok = self.echo.start()
        if ok:
            self.device = SOURCE
        return ok

    def open(self):
        cmd = ["parec", "--rate=16000", "--channels=1", "--format=s16le", "--raw", "--latency-msec=30"]
        if self.device:
            cmd.append(f"--device={self.device}")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)

    def read(self, n):
        """n muestras en int16, o menos si se cortó."""
        return np.frombuffer(self.proc.stdout.read(n * 2), np.int16)

    def close(self):
        if self.echo:
            self.echo.stop()
        if self.proc:
            self.proc.terminate()


class PulseSpeaker:
    def __init__(self, sink=None):
        self.sink, self.proc = sink, None

    def begin(self, rate):
        cmd = ["pacat", f"--rate={rate}", "--channels=1", "--format=s16le", "--raw",
               "--latency-msec=80", "--client-name=claude-live"]
        if self.sink:
            cmd.append(f"--device={self.sink}")
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def finish(self, pcm):
        """Reproduce y vuelve al terminar de sonar, o cuando la cortan."""
        try:
            self.proc.communicate(pcm.tobytes())
        except (BrokenPipeError, ValueError):
            pass

    def pause(self):
        self.proc.send_signal(signal.SIGSTOP)

    def resume(self):
        self.proc.send_signal(signal.SIGCONT)

    def kill(self):
        self.proc.kill()


# --- Windows y Mac

OUT = 48000  # frecuencia de la salida; el micrófono va a 16 kHz
_echo = None  # la cancelación de eco es una sola para los dos lados


def apm():
    global _echo
    if _echo is None:
        from livekit.rtc import AudioFrame
        from livekit.rtc.apm import AudioProcessingModule
        _echo = (AudioProcessingModule(echo_cancellation=True, noise_suppression=False,
                                       high_pass_filter=True, auto_gain_control=False), AudioFrame)
    return _echo


def stream(kind, device, rate, block, callback):
    import sounddevice as sd
    try:
        return _open_stream(sd, kind, device, rate, block, callback)
    except sd.PortAudioError as exc:
        raise OSError(str(exc)) from exc


def _open_stream(sd, kind, device, rate, block, callback):
    extra = None
    if system.WINDOWS:  # WASAPI tarda mucho menos que lo que PortAudio usa de fábrica
        api = next((a for a in sd.query_hostapis() if "WASAPI" in a["name"]), None)
        side = "default_input_device" if kind is sd.InputStream else "default_output_device"
        if api and device is None and api[side] >= 0:
            device, extra = api[side], sd.WasapiSettings(auto_convert=True)
    opts = {"samplerate": rate, "blocksize": block, "channels": 1, "dtype": "int16", "callback": callback}
    try:
        s = kind(device=device, extra_settings=extra, latency="low", **opts)
    except sd.PortAudioError:
        s = kind(device=device if extra is None else None, **opts)
    s.start()
    return s


class PortMic:
    def __init__(self, device=None, sink=None):
        self.device, self.stream, self.clean = device, None, False
        self.buf, self.cond = bytearray(), threading.Condition()

    def start(self):
        try:
            apm()
            self.clean = True
        except (ImportError, RuntimeError, OSError, AttributeError):  # sin la biblioteca de eco se sigue, pero callándose mientras la IA habla
            self.clean = False
        return self.clean

    def open(self):
        import sounddevice as sd
        self.buf.clear()
        if self.stream:  # volver a buscar los dispositivos: puede haber cambiado el auricular
            self.stream.close()
        self.stream = stream(sd.InputStream, self.device, RATE, RATE // 100, self._in)

    def _in(self, data, n, _time, _status):
        x = data.tobytes()
        if self.clean and n == RATE // 100:
            engine, Frame = apm()
            f = Frame(bytearray(x), RATE, 1, n)
            try:
                engine.set_stream_delay_ms(60)
                engine.process_stream(f)
                x = bytes(f.data.cast("b"))
            except RuntimeError:
                pass
        with self.cond:
            self.buf += x
            self.cond.notify()

    def read(self, n):
        with self.cond:
            ok = self.cond.wait_for(lambda: len(self.buf) >= n * 2, 2)
            if not ok:
                return np.zeros(0, np.int16)
            x = np.frombuffer(bytes(self.buf[:n * 2]), np.int16)
            del self.buf[:n * 2]
        return x

    def close(self):
        if self.stream:
            self.stream.close()


def resample(x, rate, to):
    """Cambio de frecuencia de una frase entera, por Fourier."""
    if rate == to or not len(x):
        return x
    n = round(len(x) * to / rate)
    f = np.fft.rfft(np.pad(x.astype(np.float32), (0, 256)))
    m = round((len(x) + 256) * to / rate)
    y = np.fft.irfft(f, m) * (m / (len(x) + 256))
    return np.clip(y[:n], -32768, 32767).astype(np.int16)


class PortSpeaker:
    """La salida queda siempre abierta: así la cancelación de eco conoce cada muestra que suena."""

    def __init__(self, sink=None):
        self.sink, self.stream = sink, None
        self.lock, self.free = threading.Lock(), threading.Event()
        self.left, self.paused, self.rate = np.zeros(0, np.int16), False, OUT

    def begin(self, rate):
        import sounddevice as sd
        if self.stream is None or not self.stream.active:
            if self.stream:
                self.stream.close()
            self.stream = stream(sd.OutputStream, self.sink, OUT, OUT // 100, self._out)
        self.rate, self.paused = rate, False
        self.free.clear()

    def finish(self, pcm):
        with self.lock:
            if self.free.is_set():
                return  # la cortaron antes de empezar
            self.left = resample(pcm, self.rate, OUT)
        while not self.free.wait(0.5):
            if not self.stream.active:
                self.stream = None  # se desconectó la salida
                break
        else:
            time.sleep(min(0.3, self.stream.latency))

    def _out(self, data, n, _time, _status):
        data[:] = 0
        with self.lock:
            if not self.paused and len(self.left):
                x, self.left = self.left[:n], self.left[n:]
                data[:len(x), 0] = x
                if not len(self.left):
                    self.free.set()
        if _echo and n == OUT // 100:
            engine, Frame = _echo
            try:
                engine.process_reverse_stream(Frame(bytearray(data.tobytes()), OUT, 1, n))
            except RuntimeError:
                pass

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def kill(self):
        with self.lock:
            self.left = self.left[:0]
            self.free.set()


Mic, Speaker = (PulseMic, PulseSpeaker) if system.LINUX else (PortMic, PortSpeaker)
