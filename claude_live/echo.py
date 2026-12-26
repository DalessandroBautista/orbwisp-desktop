"""Micrófono sin eco: resta lo que suena en la PC (la voz de Claude y también videos o música).

Corre como un cliente aparte de PipeWire: no toca la configuración del sistema y
desaparece al cerrar la app."""
import os
import subprocess
import tempfile
import time

SOURCE = f"claude_live_mic_{os.getpid()}"  # único: dos ventanas no se cruzan los micrófonos
CONF = """
context.properties = { log.level = 1 }
context.spa-libs = { audio.convert.* = audioconvert/libspa-audioconvert support.* = support/libspa-support }
context.modules = [
  { name = libpipewire-module-rt args = { } flags = [ ifexists nofail ] }
  { name = libpipewire-module-protocol-native }
  { name = libpipewire-module-client-node }
  { name = libpipewire-module-adapter }
  { name = libpipewire-module-echo-cancel args = {
      library.name = aec/libspa-aec-webrtc
      monitor.mode = true
      audio.rate = 48000
      audio.channels = 1
      audio.position = [ MONO ]
      aec.args = { webrtc.gain_control = false webrtc.noise_suppression = false webrtc.high_pass_filter = true }
      capture.props = { node.name = "claude_live_capture" %s }
      source.props = { node.name = "SOURCE" node.description = "Claude Live (sin eco)" priority.session = 0 }
      sink.props = { node.name = "claude_live_ref" %s }
  } }
]
"""


class EchoCancel:
    def __init__(self, mic=None, sink=None):
        self.proc = None

        def target(name):
            if not name:
                return ""
            node = name.removesuffix(".monitor")  # el monitor de una salida se pide así en PipeWire
            extra = " stream.capture.sink = true" if node != name else ""
            return f'target.object = "{node}" node.dont-reconnect = true{extra}'

        fd, self.path = tempfile.mkstemp(prefix="claude-live-", suffix=".conf")
        with os.fdopen(fd, "w") as f:
            f.write((CONF % (target(mic), target(sink))).replace("SOURCE", SOURCE))

    def start(self):
        """True si el micrófono sin eco quedó disponible."""
        try:
            self.proc = subprocess.Popen(["setpriv", "--pdeathsig", "TERM", "pipewire", "-c", self.path])
            for _ in range(40):
                time.sleep(0.1)
                if self.proc.poll() is not None:
                    return False
                out = subprocess.run(["pactl", "list", "short", "sources"], capture_output=True, check=False, text=True).stdout
                if SOURCE in out:
                    return True
        except OSError:
            pass
        self.stop()
        return False

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        if os.path.exists(self.path):
            os.unlink(self.path)
