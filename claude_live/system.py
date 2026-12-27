"""Lo que cambia de un sistema a otro: carpetas, programas externos, llavero y puntero."""
import glob
import os
import re
import shutil
import subprocess
import sys

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
LINUX = not WINDOWS and not MAC
WAYLAND = LINUX and bool(os.environ.get("WAYLAND_DISPLAY"))
FROZEN = getattr(sys, "frozen", False)
NAME = "claude-live"
HOME = os.path.expanduser("~")


def package_family():
    """El nombre de familia si se instaló desde Microsoft Store; vacío en los demás casos."""
    if not WINDOWS:
        return ""
    import ctypes
    size, ask = ctypes.c_uint32(0), ctypes.windll.kernel32.GetCurrentPackageFamilyName
    if ask(ctypes.byref(size), None) != 122:  # ERROR_INSUFFICIENT_BUFFER: hay paquete
        return ""
    name = ctypes.create_unicode_buffer(size.value)
    return name.value if ask(ctypes.byref(size), name) == 0 else ""


PACKAGE = package_family()

if PACKAGE:
    # Lo que un paquete escribe en AppData queda redirigido y las IA de consola no lo verían. Esta carpeta es real.
    DATA = os.path.join(os.environ["LOCALAPPDATA"], "Packages", PACKAGE, "LocalState")
    CONFIG, CACHE = os.path.join(DATA, "config.json"), os.path.join(DATA, "cache")
elif WINDOWS:
    CONFIG = os.path.join(os.environ.get("APPDATA") or HOME, NAME, "config.json")
    DATA = os.path.join(os.environ.get("LOCALAPPDATA") or HOME, NAME)
    CACHE = os.path.join(DATA, "cache")
elif MAC:
    DATA = os.path.join(HOME, "Library", "Application Support", NAME)
    CONFIG, CACHE = os.path.join(DATA, "config.json"), os.path.join(HOME, "Library", "Caches", NAME)
else:
    CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config"), "claude-live.json")
    DATA = os.path.join(HOME, ".local", "share", NAME)
    CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(HOME, ".cache"), NAME)

QUIET = {"creationflags": 0x08000000} if WINDOWS else {}  # sin ventanitas negras
TEXT = {"text": True, "encoding": "utf-8", "errors": "replace"}


def windows_path():
    """Las carpetas de programas de Windows. El PATH heredado puede ser anterior a instalar la IA."""
    import winreg
    out = []
    for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                      (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(root, key) as k:
                out += os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]).split(os.pathsep)
        except OSError:
            pass
    roaming, local = os.environ.get("APPDATA", ""), os.environ.get("LOCALAPPDATA", "")
    winget = os.path.join(local, "Microsoft", "WinGet")
    # Links son enlaces simbólicos y Windows a veces no deja seguirlos: van también las carpetas verdaderas.
    return out + [os.path.join(roaming, "npm"), os.path.join(winget, "Links"), os.path.join(local, "pnpm"),
                  os.path.join(local, "Volta", "bin"), os.path.join(HOME, "scoop", "shims"), os.path.join(HOME, ".bun", "bin"),
                  *sorted(glob.glob(os.path.join(winget, "Packages", "*", "")))]


def prepare():
    """Va una sola vez, antes de ejecutar cualquier otro programa."""
    if FROZEN and LINUX:  # los programas del sistema no tienen que cargar las bibliotecas que trae el paquete
        old = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if old:
            os.environ["LD_LIBRARY_PATH"] = old
    # Abierta desde el menú, la app no ve los programas instalados con npm, Homebrew y demás.
    more = [os.path.join(HOME, ".local", "bin")]
    if WINDOWS:
        more += windows_path()
    elif FROZEN:
        more += ["/opt/homebrew/bin", "/usr/local/bin", os.path.join(HOME, ".npm-global", "bin"), os.path.join(HOME, ".opencode", "bin")]
        try:
            shell = os.environ.get("SHELL") or "/bin/sh"
            out = subprocess.run([shell, "-lic", 'printf "\\n@@%s@@" "$PATH"'], check=False, capture_output=True, timeout=5,
                                 stdin=subprocess.DEVNULL, start_new_session=True, **TEXT).stdout
            more += re.findall(r"@@(.*)@@", out)[-1].split(":")
        except (OSError, subprocess.TimeoutExpired, IndexError):
            pass
    now = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(p for p in now + more if p))


def program(name):
    """El comando para ejecutar una CLI, como lista. En Windows, npm deja un .cmd que no
    pasa bien los textos largos: se ejecuta directamente lo que ese archivo ejecutaría."""
    path = shutil.which(name)
    if not path:
        raise FileNotFoundError(f"No encuentro «{name}» en esta PC. Instalalo e iniciá sesión en una terminal.")
    if WINDOWS and path.lower().endswith((".cmd", ".bat")):
        here = os.path.dirname(path)
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.findall(r'"%(?:~dp0|dp0%)\\?([^"%]+\.(?:js|cjs|mjs|exe))"', f.read())
        m = [x for x in m if os.path.basename(x).lower() != "node.exe"]
        if m:
            target = os.path.normpath(os.path.join(here, m[-1].replace("\\", os.sep)))
            if target.lower().endswith(".exe"):
                return [target]
            node = os.path.join(here, "node.exe")
            return [node if os.path.exists(node) else shutil.which("node") or "node", target]
    return [path]


def ffmpeg():
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        raise FileNotFoundError("ffmpeg") from None


# --- claves: en el llavero del sistema, nunca en el archivo de configuración

def secret(name):
    if not LINUX:
        import keyring
        return keyring.get_password(NAME, name) or ""
    try:
        r = subprocess.run(["secret-tool", "lookup", "app", NAME, "clave", name], check=False, capture_output=True, **TEXT)
    except FileNotFoundError:
        return ""
    return r.stdout.strip()


def save_secret(name, value):
    """False si el llavero no la quiso guardar."""
    if not LINUX:
        import keyring
        import keyring.errors
        try:
            if value:
                keyring.set_password(NAME, name, value)
            elif keyring.get_password(NAME, name):
                keyring.delete_password(NAME, name)
            return True
        except keyring.errors.KeyringError:
            return False
    try:
        if not value:
            return subprocess.run(["secret-tool", "clear", "app", NAME, "clave", name], check=False, capture_output=True).returncode == 0
        return subprocess.run(["secret-tool", "store", f"--label=OrbWisp: {name}", "app", NAME, "clave", name],
                              input=value, check=False, capture_output=True, **TEXT).returncode == 0
    except FileNotFoundError:
        return False


# --- puntero y ventana propia, en las mismas coordenadas que la captura de pantalla

def pointer(widget):
    if WINDOWS:
        import ctypes
        import ctypes.wintypes
        p = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y
    from PySide6.QtGui import QCursor
    p, k = QCursor.pos(), 1 if MAC else widget.devicePixelRatioF()
    return p.x() * k, p.y() * k


def window_rect(widget):
    """(x, y, ancho, alto) de la ventana de la app."""
    if WINDOWS:
        import ctypes
        import ctypes.wintypes
        r = ctypes.wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(ctypes.wintypes.HWND(int(widget.winId())), ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top
    g, k = widget.frameGeometry(), 1 if MAC else widget.devicePixelRatioF()
    return tuple(int(n * k) for n in (g.x(), g.y(), g.width(), g.height()))


def first(pattern):
    return next(iter(sorted(glob.glob(pattern))), None)
