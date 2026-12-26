"""Captura de pantalla en Wayland: el sistema pregunta qué pantalla compartir y entrega el video por PipeWire."""
from .i18n import tr
import io
import itertools
import os
import subprocess
import threading

from PIL import Image

from . import system

TOKEN = os.path.join(system.CACHE, "pantalla-wayland")  # permiso ya dado: evita que pregunte cada vez
DEST, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
CAST = "org.freedesktop.portal.ScreenCast"


class Portal:
    def __init__(self, fps):
        from jeepney import DBusAddress, MatchRule, new_method_call
        from jeepney.bus_messages import message_bus
        from jeepney.io.blocking import open_dbus_connection
        self.call_of, self.rule_of, self.bus = new_method_call, MatchRule, message_bus
        self.conn = open_dbus_connection(bus="SESSION", enable_fds=True)  # si se cierra, termina la captura
        self.cast = DBusAddress(PATH, bus_name=DEST, interface=CAST)
        self.ids = itertools.count(os.getpid())
        self.jpeg, self.ready = None, threading.Condition()

        session = self.ask("CreateSession", "", (), {"session_handle_token": ("s", self.token())})["session_handle"][1]
        options = {"types": ("u", 1), "cursor_mode": ("u", 2), "persist_mode": ("u", 2)}
        if os.path.exists(TOKEN):
            with open(TOKEN) as f:
                options["restore_token"] = ("s", f.read())
        self.ask("SelectSources", "o", (session,), options)
        got = self.ask("Start", "os", (session, ""), {}, 600)
        if "restore_token" in got:
            os.makedirs(system.CACHE, exist_ok=True)
            with open(os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
                f.write(got["restore_token"][1])
        node, props = got["streams"][1][0]
        self.place = props.get("position", ("", (0, 0)))[1], props.get("size", ("", None))[1]
        reply = self.conn.send_and_get_reply(self.call_of(self.cast, "OpenPipeWireRemote", "oa{sv}", (session, {})))
        fd = reply.body[0].to_raw_fd()
        self.proc = subprocess.Popen(
            ["gst-launch-1.0", "-q", "pipewiresrc", f"fd={fd}", f"path={node}", "always-copy=true", "keepalive-time=1000",
             "!", "videorate", "drop-only=true", f"max-rate={fps}", "!", "videoconvert", "!", "jpegenc", "quality=90",
             "!", "multipartmux", "!", "fdsink", "fd=1"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, pass_fds=(fd,))
        os.close(fd)
        threading.Thread(target=self._read, daemon=True).start()

    def token(self):
        return f"claude_live_{next(self.ids)}"

    def ask(self, method, signature, args, options, timeout=30):
        """Los pedidos al portal contestan más tarde, con una señal."""
        token = self.token()
        me = self.conn.unique_name[1:].replace(".", "_")
        rule = self.rule_of(type="signal", interface="org.freedesktop.portal.Request", member="Response",
                            path=f"{PATH}/request/{me}/{token}")
        self.conn.send_and_get_reply(self.bus.AddMatch(rule))
        with self.conn.filter(rule) as box:
            reply = self.conn.send_and_get_reply(self.call_of(
                self.cast, method, signature + "a{sv}", (*args, {**options, "handle_token": ("s", token)})))
            if reply.header.message_type.name == "error":
                raise OSError(str(reply.body[0]) if reply.body else tr("el portal no respondió"))
            code, result = self.conn.recv_until_filtered(box, timeout=timeout).body
        if code:
            raise PermissionError(tr("no diste permiso para compartir la pantalla"))
        return result

    def _read(self):
        out = self.proc.stdout
        while line := out.readline():
            if line.lower().startswith(b"content-length:"):
                size = int(line.split(b":")[1])
                while out.readline().strip():
                    pass
                data = out.read(size)
                with self.ready:
                    self.jpeg = data
                    self.ready.notify_all()

    def grab(self, screens):
        """(imagen, x, y, escala): dónde empieza en las coordenadas del puntero y cuántos píxeles hay por unidad."""
        with self.ready:
            self.ready.wait_for(lambda: self.jpeg or self.proc.poll() is not None, 10)
        if self.proc.poll() is not None:
            why = self.proc.stderr.read().decode(errors="replace").strip().splitlines()
            raise OSError(why[0][:200] if why else tr("se cortó la captura"))
        if not self.jpeg:
            raise OSError(tr("todavía no llegó ninguna imagen"))
        img = Image.open(io.BytesIO(self.jpeg)).convert("RGB")
        (x, y), size = self.place
        if len(screens) == 1 or not size:
            return img, 0, 0, img.width / screens[0][2] if screens else 1
        return img, x, y, img.width / size[0]

    def stop(self):
        self.proc.terminate()
        self.conn.close()

