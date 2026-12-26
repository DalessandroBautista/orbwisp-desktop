"""Atajos Qt y registro opcional de tres combinaciones en X11."""
from PySide6.QtCore import QSocketNotifier
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication

from .i18n import tr
from .system import LINUX, WAYLAND

BINDINGS = (("M", tr("Activar o silenciar el micrófono")),
            ("V", tr("Alternar automático y manual")),
            ("Space", tr("Hablar o enviar en modo manual")))


class Shortcuts:
    def __init__(self, window, callbacks):
        self.display = self.notifier = None
        self.local, self.keys = [], {}
        self.active = set()
        self.supported = LINUX and not WAYLAND and QApplication.platformName() == "xcb"
        self.callbacks = callbacks
        for (key, _), callback in zip(BINDINGS, callbacks, strict=True):
            shortcut = QShortcut(QKeySequence("Ctrl+Alt+" + key), window)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(callback)
            self.local.append(shortcut)

    def close(self):
        if self.notifier:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.display:
            self.display.close()  # X11 libera todos los registros de esta conexión.
            self.display = None
        self.active.clear()
        self.keys.clear()
        for shortcut in self.local:
            shortcut.setEnabled(True)

    def enable_global(self):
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
                code = d.keysym_to_keycode(XK.string_to_keysym(key.lower()))
                if not code:
                    self.close()
                    return False
                self.keys[code] = callback
                for locks in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                    root.grab_key(code, X.ControlMask | X.Mod1Mask | locks, False,
                                  X.GrabModeAsync, X.GrabModeAsync, onerror=failed)
            d.sync()
            if errors:
                self.close()
                return False
            self.notifier = QSocketNotifier(d.fileno(), QSocketNotifier.Read)
            self.notifier.activated.connect(self.events)
            for shortcut in self.local:
                shortcut.setEnabled(False)
            return True
        except (OSError, error.DisplayError, error.XError):
            self.close()
            return False

    def events(self):
        from Xlib import X
        d = self.display
        while d is self.display and d.pending_events():
            event = d.next_event()
            if event.type not in (X.KeyRelease, X.KeyPress) or event.detail not in self.keys:
                continue
            key = event.detail
            if event.type == X.KeyRelease:
                self.active.discard(key)
                self.last_release = (key, event.time)
            elif key not in self.active:
                self.active.add(key)
                # La repetición de X11 genera soltar y pulsar con la misma marca temporal.
                if getattr(self, "last_release", None) != (key, event.time) and not QApplication.activeModalWidget():
                    self.keys[key]()
