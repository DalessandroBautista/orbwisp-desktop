"""Atajos Qt y registro opcional de tres combinaciones en X11."""
import re

from PySide6.QtCore import QEvent, QObject, QSocketNotifier
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication

from .i18n import tr
from .system import LINUX, WAYLAND

BINDINGS = (("M", tr("Activar o silenciar el micrófono")),
            ("V", tr("Alternar automático y manual")),
            ("Space", tr("Hablar o enviar en modo manual")))


SHIFT = False  # otro programa ya usa Ctrl+Alt+tecla: se agrega Mayús a todas


ALTGR = False  # teclado con AltGr en X11: AltGr con coma, punto y guion
ALTGR_KEYS = (("comma", ","), ("period", "."), ("minus", "-"))
MOD5 = 1 << 7


def label(key):
    """Combinación a mostrar para una tecla de BINDINGS."""
    if ALTGR:
        return "AltGr+" + ALTGR_KEYS[[k for k, _ in BINDINGS].index(key)][1]
    return "Ctrl+Alt+" + ("Shift+" if SHIFT else "") + (tr("Espacio") if key == "Space" else key)


def keysyms():
    return [k for k, _ in ALTGR_KEYS] if ALTGR else [k.lower() for k, _ in BINDINGS]


def modifiers():
    from Xlib import X
    if ALTGR:
        return MOD5
    return X.ControlMask | X.Mod1Mask | (X.ShiftMask if SHIFT else 0)


def tk(text):
    """Traduce un texto con atajos y le agrega Mayús si hace falta."""
    t = tr(text)
    if ALTGR:  # las traducciones nombran la barra espaciadora cada una a su modo
        return re.sub(r"Ctrl\+Alt\+(M|V|[^\s,.·:]+)",
                      lambda m: label(m[1] if m[1] in ("M", "V") else "Space"), t)
    if not SHIFT:
        return t
    return (t if "+Alt+" in t else text).replace("+Alt+", "+Alt+Shift+")


def taken(mask, syms=None):
    """Teclas que otro programa tiene registradas con estos modificadores en X11."""
    from Xlib import XK, display, error
    names = []
    try:
        d = display.Display()
        root = d.screen().root
        for key in syms or [k.lower() for k, _ in BINDINGS]:
            code = d.keysym_to_keycode(XK.string_to_keysym(key))
            errors = []
            root.grab_key(code, mask, False, 1, 1, onerror=lambda err, req: errors.append(err) or True)
            d.sync()
            if errors:
                names.append(key)
            else:
                root.ungrab_key(code, mask)
        d.sync()
        d.close()
    except (OSError, error.DisplayError, error.XError):
        return []
    return names


def has_altgr():
    """El Alt derecho del teclado actual es AltGr."""
    from Xlib import XK, display, error
    try:
        d = display.Display()
        found = d.keycode_to_keysym(108, 0) == XK.string_to_keysym("ISO_Level3_Shift") or \
            d.keycode_to_keysym(108, 0) == 0xfe03
        d.close()
        return found
    except (OSError, error.DisplayError, error.XError):
        return False


def choose_modifiers():
    """AltGr si el teclado lo tiene; si no, Ctrl+Alt, con Mayús si hay alguna tecla ocupada."""
    global SHIFT, ALTGR
    SHIFT = ALTGR = False
    if LINUX and not WAYLAND and QApplication.platformName() == "xcb":
        from Xlib import X
        ALTGR = has_altgr() and not taken(MOD5, [k for k, _ in ALTGR_KEYS])
        SHIFT = not ALTGR and bool(taken(X.ControlMask | X.Mod1Mask))
    return SHIFT


class AltGrFilter(QObject):
    """QShortcut no reconoce AltGr: con la ventana enfocada se mira la tecla física."""

    def __init__(self, window, callbacks):
        super().__init__(window)
        from Xlib import XK, display
        d = display.Display()
        self.codes = {d.keysym_to_keycode(XK.string_to_keysym(k)): c for k, c in zip(keysyms(), callbacks)}
        d.close()
        self.enabled = True

    def eventFilter(self, obj, event):
        if (self.enabled and event.type() == QEvent.KeyPress and event.nativeModifiers() & MOD5
                and event.nativeScanCode() in self.codes and not QApplication.activeModalWidget()):
            if not event.isAutoRepeat():
                self.codes[event.nativeScanCode()]()
            return True
        return False


class Shortcuts:
    def __init__(self, window, callbacks):
        self.display = self.notifier = None
        self.local, self.keys = [], {}
        self.active = set()
        self.supported = LINUX and not WAYLAND and QApplication.platformName() == "xcb"
        self.callbacks = callbacks
        choose_modifiers()
        self.altgr = None
        if ALTGR:
            self.altgr = AltGrFilter(window, callbacks)
            QApplication.instance().installEventFilter(self.altgr)
            return
        for (key, _), callback in zip(BINDINGS, callbacks, strict=True):
            shortcut = QShortcut(QKeySequence("Ctrl+Alt+" + ("Shift+" if SHIFT else "") + key), window)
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
        if self.altgr:
            self.altgr.enabled = True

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

            for key, callback in zip(keysyms(), self.callbacks, strict=True):
                code = d.keysym_to_keycode(XK.string_to_keysym(key))
                if not code:
                    self.close()
                    return False
                self.keys[code] = callback
                for locks in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                    root.grab_key(code, modifiers() | locks, False,
                                  X.GrabModeAsync, X.GrabModeAsync, onerror=failed)
            d.sync()
            if errors:
                self.close()
                return False
            self.notifier = QSocketNotifier(d.fileno(), QSocketNotifier.Read)
            self.notifier.activated.connect(self.events)
            for shortcut in self.local:
                shortcut.setEnabled(False)
            if self.altgr:
                self.altgr.enabled = False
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
