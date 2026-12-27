"""La marca de OrbWisp y su versión reducida para controles de la interfaz."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

LOGOS = Path(__file__).with_name("logos")


@lru_cache(maxsize=20)
def symbol(color=None):
    if color is None:
        return QSvgRenderer(str(LOGOS / "garabato.svg"))
    svg = (LOGOS / "garabato-mini.svg").read_text(encoding="utf8")
    return QSvgRenderer(QByteArray(svg.replace("currentColor", color).encode()))


def badge(color, size=18):
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        symbol(color).render(painter, QRectF(pixmap.rect()))
    pixmap.setDevicePixelRatio(2)
    return pixmap
