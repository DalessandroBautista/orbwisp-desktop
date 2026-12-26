"""Ojos: graba la pantalla y el puntero, y arma las imágenes que ve Claude."""
from .i18n import SPEECH, spoken, tr
import base64
import io
import threading
import time
import unicodedata
from collections import deque

import mss
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .system import WAYLAND

FPS = 3
KEEP_S = 120
MAX_BYTES = 64 * 1024 * 1024
POINTING = {"esto", "este", "esta", "estos", "estas", "eso", "ese", "esa", "esos", "esas",
            "aquel", "aquello", "aquella", "aca", "aqui", "ahi", "alla", "alli"}
OVERVIEW_W = 1280
CROP = (560, 360)
MAX_POINTS = 4


def is_pointing(word):
    if SPEECH != "es":
        w = word.casefold().strip(".,;:!?。！？、؟… ")
        terms = {spoken(x).casefold().strip(".,;:!?。！？、؟… ") for x in ("esto", "eso", "aquí", "ahí", "allí")}
        terms.update({
            "en": "this that these those here there", "pt": "isto isso aquilo aqui ali esse essa este esta",
            "fr": "ceci cela ça ici là", "ru": "это здесь тут там этот эта", "de": "das hier dort dieses da",
            "ja": "これ それ あれ ここ そこ この", "ko": "이거 이것 여기 저기 그거", "zh": "这 这里 那个 这个 那里",
            "zh-TW": "這 這裡 那個 這個 那裡",
        }.get(SPEECH, "").split())
        return bool(w) and (w in terms or (SPEECH in ("ja", "ko", "zh", "zh-TW") and any(t and t in w for t in terms)))
    w = word.lower().strip(".,;:!?¡¿\"'()…")
    if w in ("está", "estás"):  # verbo, no señala
        return False
    plain = "".join(c for c in unicodedata.normalize("NFD", w) if unicodedata.category(c) != "Mn")
    return plain in POINTING


def pick_point(trail, t, before=0.35, after=0.6):
    """Dónde apuntaba el mouse al decir la palabra: la muestra más quieta cerca de t."""
    near = [p for p in trail if t - before <= p[0] <= t + after]
    if not near:
        return min(trail, key=lambda p: abs(p[0] - t), default=None)
    best, score = near[-1], None
    for i, p in enumerate(near):
        a, b = near[max(0, i - 2)], near[min(len(near) - 1, i + 2)]
        speed = ((a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5 / max(b[0] - a[0], 0.02)
        s = speed + 150 * abs(p[0] - t)
        if score is None or s < score:
            best, score = p, s
    return best


def thumb(img):
    return np.asarray(img.convert("L").resize((96, 54), Image.BOX), dtype=np.int16)


def changed(a, b, limit=10):
    return a is None or b is None or a.shape != b.shape or int(np.abs(a - b).max()) > limit


class Frame:
    """origin y scale llevan las coordenadas del puntero a píxeles de esta imagen."""
    __slots__ = ("jpeg", "origin", "scale", "t", "thumb")

    def __init__(self, t, jpeg, th, origin, scale=1):
        self.t, self.jpeg, self.thumb, self.origin, self.scale = t, jpeg, th, origin, scale

    def at(self, x, y):
        return (x - self.origin[0]) * self.scale, (y - self.origin[1]) * self.scale

    def image(self):
        return Image.open(io.BytesIO(self.jpeg)).convert("RGB")


class Screens:
    """Captura directa: X11, Windows y Mac."""

    def __init__(self):
        self.sct = mss.mss()

    def grab(self, _):
        mon = self.sct.monitors[0]
        s = self.sct.grab(mon)
        return Image.frombytes("RGB", s.size, s.bgra, "raw", "BGRX"), mon["left"], mon["top"], s.width / mon["width"]


class Eyes(threading.Thread):
    def __init__(self, on_error):
        super().__init__(daemon=True)
        self.on_error = on_error
        self._enabled = True
        self.generation = self.retained = 0
        self.source = None
        self.own_rect = None  # la ventana de la app se tapa: no es contenido
        self.frames, self.trail = deque(), deque()
        self.lock = threading.Lock()
        self.last_sent = self.pending_thumb = None
        self.screens = []  # (x, y, ancho, alto) de cada pantalla
        self.blind = WAYLAND  # ahí el sistema no dice dónde está el puntero: sólo sale dibujado

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, on):
        with self.lock:
            if self._enabled == on:
                return
            self._enabled = on
            self._reset()
            source, self.source = self.source, None
        if source and self.blind:
            source.stop()

    def _reset(self):
        self.frames.clear()
        self.trail.clear()
        self.retained = 0
        self.generation += 1
        self.last_sent = self.pending_thumb = None

    def reset(self):
        with self.lock:
            self._reset()

    def remember(self, f):
        self.frames.append(f)
        self.retained += len(f.jpeg) + f.thumb.nbytes
        while len(self.frames) > 1 and (self.retained > MAX_BYTES or self.frames[0].t < f.t - KEEP_S):
            old = self.frames.popleft()
            self.retained -= len(old.jpeg) + old.thumb.nbytes

    def track(self, x, y):
        if not self.enabled:
            return
        with self.lock:
            now = time.monotonic()
            self.trail.append((now, x, y))
            while self.trail and self.trail[0][0] < now - KEEP_S:
                self.trail.popleft()

    def grab(self, source):
        t = time.monotonic()
        img, left, top, k = source.grab(self.screens)
        if self.own_rect:
            x, y, w, h = self.own_rect
            x, y = (x - left) * k, (y - top) * k
            ImageDraw.Draw(img).rectangle((x, y, x + w * k, y + h * k), fill=(70, 70, 70))
        th = thumb(img)
        with self.lock:
            prev = self.frames[-1] if self.frames else None
        if prev and np.array_equal(prev.thumb, th) and t - prev.t < 2:
            jpeg = prev.jpeg  # nada cambió: no se recodifica
        else:
            b = io.BytesIO()
            img.save(b, "JPEG", quality=88)
            jpeg = b.getvalue()
        return Frame(t, jpeg, th, (left, top), k)

    def run(self):
        warned = None
        while True:
            t = time.monotonic()
            with self.lock:
                gen, source, active = self.generation, self.source, self.enabled
            if active:
                try:
                    if source is None:
                        source = self.open()
                        with self.lock:
                            if gen != self.generation:
                                if self.blind:
                                    source.stop()
                                continue
                            self.source = source
                    f = self.grab(source)
                    with self.lock:
                        if gen == self.generation:
                            self.remember(f)
                    warned = None
                except Exception as e:  # noqa: BLE001 — cada backend usa excepciones propias
                    if gen != self.generation:
                        continue
                    if warned != gen:
                        warned = gen
                        self.on_error(f"No pude capturar la pantalla: {e}")
                    if isinstance(e, PermissionError):
                        while gen == self.generation:
                            time.sleep(0.3)
                    elif self.blind:
                        with self.lock:
                            if source and self.source is source:
                                self.source = None
                                source.stop()
                        time.sleep(3)
            time.sleep(max(0.02, 1 / FPS - (time.monotonic() - t)))

    def open(self):
        if WAYLAND:
            from .portal import Portal
            return Portal(FPS)
        return Screens()

    def on_own_window(self, p):
        r = self.own_rect
        return bool(r) and r[0] <= p[1] < r[0] + r[2] and r[1] <= p[2] < r[1] + r[3]

    def look(self, words, use_pointer=True, regions=()):
        """Devuelve (nota, [jpeg]) para acompañar lo que dijo el usuario."""
        with self.lock:
            frames, trail = list(self.frames), list(self.trail)
        if self.enabled and regions:
            return "Sólo las zonas marcadas a mano.", list(regions)
        if not self.enabled or not frames:
            return "", []
        end = words[-1][1] if words else time.monotonic()
        points = []
        for w, t in words if use_pointer and not self.blind else ():
            if len(points) >= MAX_POINTS or not is_pointing(w):
                continue
            p = pick_point(trail, t)
            if p and not self.on_own_window(p) and all(abs(p[1] - q[1]) + abs(p[2] - q[2]) > 50 for q in points):
                f = min(frames, key=lambda f: abs(f.t - p[0]))
                points.append((w.strip(".,;:!?¡¿"), *f.at(p[1], p[2]), f))
        notes, images = [], []
        # Una vista general por cada pantalla distinta que se señaló.
        views = []
        for i, (_, x, y, f) in enumerate(points, 1):
            for v in views:
                if not changed(v[0].thumb, f.thumb, 40):
                    v[1].append((i, x, y))
                    break
            else:
                views.append((f, [(i, x, y)]))
        said = [(w.strip(".,;:!?¡¿"), t) for w, t in words if is_pointing(w)][:2] if use_pointer and self.blind else []
        if said:
            f = min(frames, key=lambda f: abs(f.t - said[0][1]))
            views = [(f, [])]
            notes.append("Al decir " + " y ".join(f"«{w}»" for w, _ in said)
                         + " señalaba con el puntero, que se ve dibujado en la imagen.")
        if not views:
            f = min(frames, key=lambda f: abs(f.t - end))
            if changed(self.last_sent, f.thumb):
                views = [(f, [])]
            elif not regions:
                notes.append(tr("La pantalla no cambió desde la última imagen."))
        for f, marks in views[:2]:
            images.append(overview(f.image(), marks))
            self.pending_thumb = f.thumb
            nums = ", ".join(str(m[0]) for m in marks)
            notes.append(f"Imagen {len(images)}: pantalla completa" + (f", con los puntos {nums} marcados." if nums else "."))
        for i, (w, x, y, f) in enumerate(points, 1):
            images.append(crop(f.image(), i, x, y))
            notes.append(f"Imagen {len(images)}: punto {i}, donde estaba el puntero al decir «{w}» (x={int(x)}, y={int(y)}).")
        return " ".join(notes), images

    def acknowledge(self, success):
        if success and self.pending_thumb is not None:
            self.last_sent = self.pending_thumb
        self.pending_thumb = None

    def region(self, x, y, w, h):
        with self.lock:
            f = self.frames[-1] if self.frames else None
        if not self.enabled or not f:
            return None
        im = f.image().crop(tuple(int(n) for n in (*f.at(x, y), *f.at(x + w, y + h))))
        im.thumbnail((OVERVIEW_W, OVERVIEW_W))
        return encode(im)


def encode(img, q=80):
    b = io.BytesIO()
    img.save(b, "JPEG", quality=q)
    return b.getvalue()


def ring(d, x, y, n, r):
    d.ellipse((x - r, y - r, x + r, y + r), outline="white", width=6)
    d.ellipse((x - r, y - r, x + r, y + r), outline=(255, 0, 80), width=3)
    lx = x + r + 2 if x + r + 26 < d.im.size[0] else x - r - 26
    ly = max(0, y - r - 10)
    d.rectangle((lx, ly, lx + 22, ly + 24), fill=(255, 0, 80))
    d.text((lx + 6, ly + 1), str(n), fill="white", font=ImageFont.load_default(18))


def overview(img, marks):
    k = min(1, OVERVIEW_W / img.width)
    img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    for n, x, y in marks:
        ring(d, x * k, y * k, n, 20)
    return encode(img)


def crop(img, n, x, y):
    w, h = min(CROP[0], img.width), min(CROP[1], img.height)
    left = int(min(max(0, x - w / 2), img.width - w))
    top = int(min(max(0, y - h / 2), img.height - h))
    out = img.crop((left, top, left + w, top + h))
    ring(ImageDraw.Draw(out), x - left, y - top, n, 26)
    return encode(out, 85)


def image_block(jpeg):
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(jpeg).decode()}}
