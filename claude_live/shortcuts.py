"""Atajos Qt y registro opcional de tres combinaciones en X11."""

from PySide6.QtCore import QSocketNotifier
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication

from .i18n import tr
from .system import LINUX, WAYLAND

BINDINGS = (("M", tr("Activar o silenciar el micrófono")),
            ("N", tr("Alternar automático y manual")),
            ("Shift+M", tr("Hablar o enviar en modo manual")))


def label(key):
    return "Alt+" + key


class Shortcuts:
    def __init__(self, window, callbacks):
        self.display = self.notifier = None
        self.local, self.keys = [], {}
        self.active = set()
        self.temporary = False
        self.supported = LINUX and not WAYLAND and QApplication.platformName() == "xcb"
        self.callbacks = callbacks
        for (key, _), callback in zip(BINDINGS, callbacks, strict=True):
            shortcut = QShortcut(QKeySequence(label(key)), window)
            if key == "N":
                bubble_key = QShortcut(QKeySequence(label(key)), window.bubble)
                bubble_key.setAutoRepeat(False)
                bubble_key.activated.connect(callback)
                self.bubble_key = bubble_key
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(callback)
            self.local.append(shortcut)

    def bubble_mode(self, visible):
        """La burbuja sólo reserva Alt+N si no se registraron ya todos los atajos."""
        if visible and self.display is None:
            self.temporary = self.enable_global(mode_only=True)
        elif not visible and self.temporary:
            self.close()

    def close(self):
        self.temporary = False
        if self.notifier:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.display:
            self.display.close()  # X11 libera todos los registros de esta conexión.
            self.display = None
        self.bubble_key.setEnabled(True)
        self.active.clear()
        self.keys.clear()
        for shortcut in self.local:
            shortcut.setEnabled(True)

    def enable_global(self, mode_only=False):
        if not self.supported:
            return False
        from Xlib import XK, X, display, error
        try:
            self.display = d = display.Display()
            root = d.screen().root
            errors = []

            def failed(err, request):
                errors.append(err)
                return True

            for (key, _), callback in zip(BINDINGS, self.callbacks, strict=True):
                if mode_only and key != "N":
                    continue
                code = d.keysym_to_keycode(XK.string_to_keysym(key.split("+")[-1].lower()))
                if not code:
                    self.close()
                    return False
                self.keys[code, key.startswith("Shift+")] = callback
                mask = X.Mod1Mask | (X.ShiftMask if key.startswith("Shift+") else 0)
                for locks in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                    root.grab_key(code, mask | locks, False,
                                  X.GrabModeAsync, X.GrabModeAsync, onerror=failed)
            d.sync()
            if errors:
                self.close()
                return False
            self.notifier = QSocketNotifier(d.fileno(), QSocketNotifier.Read)
            self.notifier.activated.connect(self.events)
            self.bubble_key.setEnabled(False)
            for (key, _), shortcut in zip(BINDINGS, self.local, strict=True):
                shortcut.setEnabled(mode_only and key != "N")
            return True
        except (OSError, error.DisplayError, error.XError):
            self.close()
            return False

    def events(self):
        from Xlib import X
        d = self.display
        while d is self.display and d.pending_events():
            event = d.next_event()
            if event.type not in (X.KeyRelease, X.KeyPress):
                continue
            key = event.detail
            if event.type == X.KeyRelease:
                self.active.discard(key)
                self.last_release = (key, event.time)
            elif key not in self.active:
                callback = self.keys.get((key, bool(event.state & X.ShiftMask)))
                if callback is None or event.state & (X.ControlMask | X.Mod4Mask | X.Mod5Mask):
                    continue
                self.active.add(key)
                # La repetición de X11 genera soltar y pulsar con la misma marca temporal.
                if getattr(self, "last_release", None) != (key, event.time) and not QApplication.activeModalWidget():
                    callback()
