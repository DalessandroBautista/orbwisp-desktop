"""La bola: muestra de un vistazo si Claude escucha, piensa, hace algo o habla."""
import math
import time

import numpy as np
from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

# estado: (tres colores de onda, color del vidrio, amplitud, velocidad, brillo)
LOOKS = {
    "idle": (("#bcf08c", "#8bd69d", "#b7f28b"), "#233b32", 0.24, 0.85, 0.95),
    "listening": (("#bcf08c", "#8bd69d", "#c5ff99"), "#244434", 0.16, 1.3, 1.0),
    "thinking": (("#f0b45a", "#a45cf0", "#f07ab8"), "#33204d", 0.26, 1.9, 0.9),
    "acting": (("#ff4fa0", "#ff7a5c", "#d04bff"), "#4a1440", 0.24, 1.6, 1.0),
    "speaking": (("#7f8cff", "#a86bff", "#6fc3ff"), "#271c5c", 0.20, 1.4, 1.0),
    "asking": (("#ffb547", "#ff8a3d", "#ffd98a"), "#45290e", 0.18, 1.0, 1.0),
    "off": (("#8a8a94", "#6d6d78", "#9a9aa6"), "#1d1d22", 0.03, 0.2, 0.35),
}


def _rgb(h):
    c = QColor(h)
    return [c.redF(), c.greenF(), c.blueF()]


def _params(state):
    waves, glass, amp, speed, light = LOOKS[state]
    return np.array([*(v for w in waves for v in _rgb(w)), *_rgb(glass), amp, speed, light], np.float32)


class Orb(QWidget):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(64, 64)
        self.setMouseTracking(True)
        self.state, self.level = "idle", 0.0
        self.now, self.vol, self.phase = _params("idle"), 0.0, 0.0
        self.last = time.monotonic()
        self.timer = QTimer(self, interval=33, timeout=self.step)
        self.timer.start()

    def side(self):
        return min(self.width(), self.height())

    def set_state(self, state):
        if state != self.state:
            self.state = state
            self.setAccessibleName(state)

    def step(self):
        now = time.monotonic()
        dt, self.last = min(0.1, now - self.last), now
        self.now += (_params(self.state) - self.now) * min(1, dt * 7)
        self.vol += (min(1.0, self.level) - self.vol) * min(1, dt * (22 if self.level > self.vol else 7))
        self.phase += dt * self.now[13]
        self.timer.setInterval(33 if self.state not in ("idle", "off") else 66)
        if self.isVisible():
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        c = QPointF(self.width() / 2, self.height() / 2)
        k = self.side() / 232  # todo crece parejo
        r = 91 * k * (1 + 0.035 * self.vol + 0.008 * math.sin(self.phase * 1.7))
        cols, light = self.now[:9].reshape(3, 3), float(self.now[14])
        rim = [QColor.fromRgbF(*(float(v) for v in np.clip(k, 0, 1))) for k in cols]
        p.setBrush(Qt.NoBrush)
        for i in range(14):  # halo
            q = QColor(rim[0])
            q.setAlphaF(min(1, (0.105 + 0.07 * self.vol) * light * (1 - i / 14) ** 2))
            p.setPen(QPen(q, 4.5 * k))
            p.drawEllipse(c, r + 1.8 * k * i, r + 1.8 * k * i)
        glass = QRadialGradient(c, r)
        glass.setColorAt(0, QColor.fromRgbF(*map(float, self.now[9:12])))
        glass.setColorAt(0.73, QColor("#101916"))
        edge = QColor(rim[1])
        edge.setAlphaF(0.32 * light)
        glass.setColorAt(0.9, QColor("#17231f"))
        glass.setColorAt(1, edge)
        p.setPen(Qt.NoPen)
        p.setBrush(glass)
        p.drawEllipse(c, r, r)

        # El nivel de la entrada o salida controla la altura de las barras.
        p.setPen(QPen(rim[0], max(1.2, r * 0.033), Qt.SolidLine, Qt.RoundCap))
        for i in range(-12, 13):
            x = c.x() + i * r * 0.059
            pulse = abs(math.cos(i * 0.47 + self.phase * 2.8) * math.cos(i * 0.83 - self.phase))
            amp = self.now[12] + 0.45 * self.vol
            h = r * (0.021 + amp * (0.18 + pulse) * (1 - (i / 14) ** 2))
            if self.state == "off":
                h = r * 0.012
            p.drawLine(QPointF(x, c.y() - h), QPointF(x, c.y() + h))
        p.setBrush(Qt.NoBrush)
        g = QConicalGradient(c, 60 + 25 * math.sin(self.phase * 0.6))
        for at, col, lift in ((0, 0, 150), (0.25, 1, 105), (0.5, 2, 135), (0.75, 1, 95), (1, 0, 150)):
            q = rim[col].lighter(lift)
            q.setAlphaF(0.35 + 0.65 * light)
            g.setColorAt(at, q)
        p.setPen(QPen(g, 1.8 * k))
        p.drawEllipse(c, r, r)

    def on_ball(self, e):
        d = e.position() - QPointF(self.width() / 2, self.height() / 2)
        return math.hypot(d.x(), d.y()) <= self.side() * 0.4

    def mouseMoveEvent(self, e):
        self.setCursor(Qt.PointingHandCursor if self.on_ball(e) else Qt.ArrowCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.on_ball(e):
            self.clicked.emit()
