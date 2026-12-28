"""Piezas de la ventana: estilo, íconos, botones de la barra, globos del chat y selector de zona."""
import html
import os
import re

from PySide6.QtCore import QByteArray, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient, QRegion
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .garabato import badge, symbol
from .i18n import UI, tr
from .orb import MODE_COLORS
from .system import pointer

STYLE = """
* { font-size: 13px; color: #ececf1; }
QMainWindow, QDialog { background: #0e0e11; }
QWidget#feed, QScrollArea { background: transparent; border: none; }
QFrame#panel { background: #18181d; border: 1px solid #34343e; border-radius: 14px; }
QFrame#card { background: #18181d; border: 1px solid #2a2a32; border-radius: 14px; }
QPushButton#model { background: rgba(30,30,36,190); text-align: left; padding: 7px 12px; font-weight: 600; }
QPushButton#model:hover { background: #2a2a32; }
QPushButton#cli { background: transparent; border: 1px solid transparent; border-radius: 9px; text-align: left; padding: 8px 10px; }
QPushButton#cli:hover { background: #24242b; } QPushButton#cli:checked { background: #34343e; }
QPushButton#chip { border-radius: 13px; padding: 5px 10px; } QPushButton#chip:checked { background: #ececf1; border-color: #ececf1; color: #0e0e11; font-weight: 600; }
QPushButton#link { background: transparent; border: none; color: #a9b4ff; text-align: left; padding: 6px 10px; }
QListWidget { background: #121216; border: 1px solid #2a2a32; border-radius: 10px; padding: 4px; outline: none; }
QProgressBar { background: #24242b; border: none; border-radius: 4px; max-height: 8px; } QProgressBar::chunk { background: #a9b4ff; border-radius: 4px; }
QComboBox { background: #24242b; border: 1px solid #34343e; border-radius: 17px; padding: 8px 14px; font-weight: 600; }
QComboBox:hover { background: #2a2a32; } QComboBox:focus { border-color: #6f78b8; }
QComboBox::drop-down { border: none; width: 30px; } QComboBox::down-arrow { image: url(FLECHA); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: #1e1e24; border: 1px solid #34343e; outline: none; padding: 4px; }
QComboBox QAbstractItemView::item { min-height: 34px; padding: 0 8px; border-radius: 7px; } QComboBox QAbstractItemView::item:selected { background: #34343e; }
QListWidget#plain { background: transparent; border: none; padding: 0; }
QListWidget::item { padding: 7px 9px; border-radius: 7px; } QListWidget::item:hover { background: #22222a; }
QListWidget::item:selected { background: #34343e; color: #ffffff; } QListWidget::item:disabled { color: #a3a3b0; background: transparent; padding-top: 12px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #6b6b78; border-radius: 4px; background: #121216; }
QCheckBox::indicator:checked { background: #a9b4ff; border-color: #a9b4ff; }
QLabel { background: transparent; }
QLabel#caption { font-size: 17px; font-weight: 600; }
QLabel#status, QLabel#hint { color: #a3a3b0; } QLabel#hint { font-size: 12px; } QLabel#section { font-weight: 600; }
QLabel#vos { background: #25273f; border-radius: 14px; padding: 8px 12px; }
QLabel#claude { padding: 2px 4px; }
QLabel#note { color: #9b9ba8; font-size: 12px; padding: 0 4px; }
QPushButton { background: #1e1e24; border: 1px solid #34343e; border-radius: 17px; padding: 8px 14px; min-height: 16px; }
QPushButton:hover { background: #2a2a32; }
QPushButton:focus, QToolButton:focus { border: 1px solid #a9b4ff; }
QPushButton:disabled { color: #62626e; background: #16161a; border-color: #24242b; }
QPushButton#main { background: #ececf1; border-color: #ececf1; color: #0e0e11; font-weight: 600; font-size: 14px; }
QPushButton#main:hover { background: #ffffff; }
QPushButton#main:disabled { background: #1e1e24; border-color: #1e1e24; color: #72727e; }
QPushButton#main[rec="true"] { background: #2fd49b; border-color: #2fd49b; }
QFrame#switch, QFrame#dock { background: rgba(24,24,29,210); border: 1px solid #2a2a32; border-radius: 19px; }
QFrame#switch QPushButton { background: transparent; border: none; border-radius: 15px; padding: 7px 4px; color: #a5a5b2; }
QFrame#switch QPushButton:hover { background: #26262d; } QFrame#switch QPushButton:focus { border: 1px solid #a9b4ff; }
QFrame#switch QPushButton:checked { background: #34343e; color: #ffffff; }
QFrame#dock QToolButton { background: transparent; border: 1px solid transparent; border-radius: 14px; padding: 5px 2px; font-size: 11px; color: #9b9ba8; }
QFrame#dock QToolButton:hover { background: #26262d; }
QFrame#dock QToolButton:checked { color: #ececf1; }
QFrame#dock QToolButton:disabled { color: #55555f; }
QToolButton#small { background: transparent; border: 1px solid transparent; border-radius: 12px; padding: 5px; }
QToolButton#small:hover { background: #26262d; }
QToolButton::menu-indicator, QPushButton::menu-indicator { image: none; width: 0; }
QLineEdit { background: #18181d; border: 1px solid #2a2a32; border-radius: 17px; padding: 8px 14px; }
QLineEdit:focus { border-color: #6f78b8; }
QFrame#ask { background: #2a1d10; border: 1px solid #a8712a; border-radius: 14px; }
QTextBrowser { background: #1a130c; border: none; border-radius: 8px; padding: 6px; }
QMenu { background: #1e1e24; border: 1px solid #34343e; border-radius: 8px; padding: 5px; }
QMenu::item { padding: 7px 22px; border-radius: 5px; } QMenu::item:selected { background: #34343e; }
QMenu::item:disabled { color: #9b9ba8; padding: 7px 10px 3px; } QMenu::separator { height: 1px; background: #34343e; margin: 5px 8px; }
QScrollBar:vertical { background: transparent; width: 8px; } QScrollBar::handle:vertical { background: #34343e; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; } QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QToolTip { background: #26262d; color: #ececf1; border: 1px solid #34343e; padding: 4px; }
QWidget#root QLabel#headline { font-size: 23px; font-weight: 700; letter-spacing: -0.6px; }
QWidget#root QLabel#caption { font-size: 14px; font-weight: 600; }
QLabel#liveState { font-weight: 600; font-size: 13px; }
QWidget#root QLabel#status, QWidget#root QLabel#hint { color: #b7c0bd; }
QPushButton#voiceAction { background: #63e59c; color: #131712; border: none; border-radius: 13px; min-height: 34px; font-size: 16px; font-weight: 700; }
QPushButton#voiceAction:hover { background: #8af5ba; }
QPushButton#voiceAction:focus { border: 2px solid #69bb78; padding: 6px 12px; }
QPushButton#voiceAction:disabled { background: #303a36; color: #a3b2a9; }
QPushButton#voiceAction[muted="true"]:enabled { background: #3a2226; color: #ffb3ba; border: 1px solid #ff7b88; }
QPushButton#voiceAction[muted="true"]:hover { background: #4d2a30; }
QPushButton#voiceAction[manual="true"]:enabled { background: #58afff; }
QPushButton#voiceAction[manual="true"]:hover { background: #89c9ff; }
QPushButton#voiceAction[manual="true"]:focus { border-color: #a5d8ff; }
QPushButton#voiceAction[rec="true"]:enabled { background: #a5d8ff; }
QWidget#root QFrame#switch { background: #292e30; border-radius: 13px; border: none; }
QWidget#root QFrame#switch QPushButton { border-radius: 10px; color: #c4ceca; padding: 9px 6px; }
QWidget#root QFrame#switch QPushButton:checked { background: #234838; color: #94f3bf; font-weight: 600; }
QWidget#root QFrame#switch QPushButton[manual="true"]:checked { background: #1c4060; color: #a5d8ff; }
QFrame#dock { background: transparent; border: none; border-top: 1px solid #343b39; border-radius: 0; }
QFrame#dock QToolButton:checked { background: #25312a; color: #bcf08c; border-radius: 11px; }
QFrame#dock QToolButton[manual="true"]:checked { background: #1b3349; color: #8bccff; }
QPushButton#model, QLineEdit { background: #242a2a; border-color: #383f3d; }
QLabel#titletext { color: #dfe9e3; font-size: 12px; font-weight: 700; letter-spacing: 2px; }
QToolButton#win_bubble, QToolButton#win_min, QToolButton#win_close { background: transparent; border: none; border-radius: 8px; }
QToolButton#win_bubble:hover, QToolButton#win_min:hover { background: #222a27; } QToolButton#win_close:hover { background: #4a2328; }
QPushButton#chatToggle { background: transparent; border: none; border-radius: 12px; color: #9fb0a8; font-size: 12px; padding: 4px 10px; min-height: 14px; }
QPushButton#chatToggle:hover { background: #232a28; color: #e6efe9; }
QWidget#root QLabel#hint { font-size: 12px; color: #93a19a; }
QLabel#claude { font-size: 14px; padding: 2px 6px; } QLabel#vos { font-size: 14px; } QLabel#note { font-size: 12px; }
""".replace("FLECHA", os.path.join(os.path.dirname(__file__), "logos", "flecha.svg").replace("\\", "/"))

SHAPES = {
    "screen": '<rect x="3" y="4" width="18" height="12.5" rx="2"/><path d="M8.5 20.5h7M12 16.5v4"/>',
    "pointer": '<path d="M5.5 4l13.5 6.2-5.7 2.1-2.4 5.9z"/>',
    "voice": '<path d="M4 9.5v5h3.5l4.5 4v-13l-4.5 4zM15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11"/>',
    "zone": '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/>',
    "chat": '<path d="M4 5.5h16v11H10.5L6.5 20v-3.5H4z"/>',
    "history": '<path d="M4.5 12a7.5 7.5 0 1 0 2.4-5.5M4.5 4v3.5H8M12 8v4.3l2.8 1.7"/>',
    "again": '<path d="M19 12a7 7 0 1 1-2.2-5.1M19 4v3.8h-3.8"/>',
    "close": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "gear": '<path d="M4 8h8M17 8h3M4 16h3M12 16h8"/><circle cx="14.5" cy="8" r="2.5"/><circle cx="9.5" cy="16" r="2.5"/>',
}


def icon(name, accent="#63e59c"):
    """Encendido, apagado (tachado) y deshabilitado en un mismo ícono."""
    out = QIcon()
    slash = '<path d="M4 4l16 16"/>' if name in ("mic", "screen", "pointer", "voice") else ""
    off = "#8d8d99" if slash else "#ececf1"
    for state, mode, color, extra in ((QIcon.On, QIcon.Normal, "#ececf1", ""), (QIcon.Off, QIcon.Normal, off, slash),
                                      (QIcon.On, QIcon.Disabled, "#55555f", ""), (QIcon.Off, QIcon.Disabled, "#55555f", slash)):
        if name == "mic":
            px = badge(accent if state == QIcon.On and mode == QIcon.Normal else color, 30)
            if extra:
                with QPainter(px) as p:
                    p.setRenderHint(QPainter.Antialiasing)
                    for ink, width in (("#171a1c", 5), (color, 2.5)):
                        p.setPen(QPen(QColor(ink), width, Qt.SolidLine, Qt.RoundCap))
                        p.drawLine(3, 3, 27, 27)
            out.addPixmap(px, mode, state)
            continue
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
               f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{SHAPES[name]}{extra}</svg>')
        px = QPixmap(66, 66)
        px.fill(Qt.transparent)
        p = QPainter(px)
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, 66, 66))
        p.end()
        out.addPixmap(px, mode, state)
    return out


def tool(name, tip, text="", checkable=False):
    b = QToolButton(checkable=checkable, toolTip=tip, icon=icon(name), iconSize=QSize(20, 20))
    b.setAccessibleName(text or tip)
    b.setCursor(Qt.PointingHandCursor)
    if text:
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    else:
        b.setObjectName("small")
    return b


class Feed(QScrollArea):
    """La charla en globos. show_items recibe [(quién, texto o QPixmap)] y sólo toca lo que cambió."""

    def __init__(self):
        super().__init__(widgetResizable=True, horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        box = QWidget(objectName="feed")
        self.col = QVBoxLayout(box)
        self.col.setContentsMargins(2, 6, 8, 6)
        self.col.setSpacing(9)
        self.col.addStretch()
        self.setWidget(box)
        self.items, self.rows = [], []
        self.verticalScrollBar().rangeChanged.connect(lambda _, top: self.verticalScrollBar().setValue(top))

    def show_items(self, items):
        same = 0
        while same < min(len(items), len(self.items)) and self.items[same] == items[same]:
            same += 1
        if same == len(items) - 1 == len(self.items) - 1 and items[same][0] == self.items[same][0] \
                and isinstance(items[same][1], str):
            self.rows[same].label.setText(self.text(items[same][1]))  # la respuesta que va creciendo
        else:
            for w in self.rows[same:]:
                self.col.removeWidget(w)
                w.deleteLater()
            del self.rows[same:]
            for who, body in items[same:]:
                self.rows.append(self.row(who, body))
                self.col.addWidget(self.rows[-1])
        self.items = list(items)

    @staticmethod
    def text(body):
        """El formato que usan las IA: código en bloque o en línea, negrita y enlaces."""
        out = []
        for i, part in enumerate(re.split(r"```[^\n`]*\n?", body)):
            t = html.escape(part.strip("\n") if i % 2 else part.strip())
            if i % 2:
                out.append('<table width="100%" cellpadding="8" style="margin:6px 0"><tr><td bgcolor="#1b1b22">'
                           f'<span style="font-family:monospace;font-size:12px;white-space:pre-wrap">{t}</span></td></tr></table>')
                continue
            t = re.sub(r"`([^`\n]+)`", r'<span style="font-family:monospace;background:#24242c">\1</span>', t)
            t = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", t)
            t = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s\"]+)\)", r'<a style="color:#a9b4ff" href="\2">\1</a>', t)
            out.append(t.replace("\n", "<br>"))
        return "".join(out)

    def row(self, who, body):
        w = QWidget()
        if isinstance(body, QPixmap):
            w.setMaximumHeight(140)
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        w.label = QLabel(objectName=who if who in ("vos", "claude") else "note")
        if isinstance(body, QPixmap):
            w.label.setPixmap(body)
            w.label.setToolTip(tr("Pantalla"))
        else:
            w.label.setTextFormat(Qt.RichText)
            w.label.setWordWrap(True)
            w.label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
            w.label.setOpenExternalLinks(True)
            w.label.setText(self.text(body))
        if who in ("vos", "imagen"):
            h.addStretch(1)
        h.setAlignment(w.label, Qt.AlignTop)
        w.label.setMinimumWidth(1)  # se acomoda al ancho que haya, aunque traiga renglones largos
        w.label.setMaximumWidth(720)
        h.addWidget(w.label, 0 if isinstance(body, QPixmap) else 5)
        if who not in ("vos", "imagen"):
            h.addStretch(0)
        return w


class RegionPicker(QWidget):
    """Capa sobre toda la pantalla para encerrar una zona arrastrando."""
    canceled = Signal()
    picked = Signal(int, int, int, int)  # en las coordenadas de la captura

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.CrossCursor)
        self.setGeometry(QApplication.primaryScreen().virtualGeometry())
        self.a = self.b = None

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 70))
        if self.a:
            p.setPen(QPen(QColor("#ff0050"), 3))
            p.drawRect(QRect(self.a, self.b).normalized())

    def mousePressEvent(self, e):
        self.a = self.b = e.position().toPoint()
        self.start = pointer(self)

    def mouseMoveEvent(self, e):
        if self.a:
            self.b = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, _):
        r = QRect(self.a, self.b).normalized() if self.a else QRect()
        self.close()
        if r.width() > 8 and r.height() > 8:
            (x, y), (x2, y2) = self.start, pointer(self)
            self.picked.emit(int(min(x, x2)), int(min(y, y2)), int(abs(x2 - x)), int(abs(y2 - y)))

        else:
            self.canceled.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.canceled.emit()
            self.close()


BAR = 34  # alto de la barra de título propia
EDGE = 4  # borde por donde se agranda la ventana


class Bubble(QWidget):
    """Ventana independiente para seguir escuchando con la ventana principal oculta."""
    restore = Signal()

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("OrbWisp")
        self.setFixedSize(68, 68)
        self.setMask(QRegion(self.rect(), QRegion.Ellipse))
        self.setCursor(Qt.PointingHandCursor)
        self.anchor = self.saved = None
        self.set_mode(False)

    def set_mode(self, manual):
        self.manual = manual
        self.color = QColor(MODE_COLORS[manual])
        action = "Volver a OrbWisp" if UI == "es" else "Restore OrbWisp"
        tip = action + " · " + (tr("Manual") if manual else tr("Automático"))
        self.setAccessibleName(tip)
        self.setToolTip(tip)
        self.update()

    def place(self, pos, screen):
        g = screen.availableGeometry()
        self.move(max(g.left(), min(pos.x(), g.right() + 1 - self.width())),
                  max(g.top(), min(pos.y(), g.bottom() + 1 - self.height())))

    def present(self, window):
        screen = QApplication.screenAt(self.saved + self.rect().center()) if self.saved is not None else None
        if screen:
            self.place(self.saved, screen)
        else:
            self.place(window.frameGeometry().topRight() - QPoint(self.width(), 0), window.screen())
        self.show()
        self.raise_()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QRadialGradient(29, 23, 43)
        g.setColorAt(0, self.color.lighter(135))
        g.setColorAt(0.63, self.color)
        g.setColorAt(1, self.color.darker(155))
        p.setBrush(g)
        p.setPen(QPen(self.color.lighter(145) if self.underMouse() else self.color, 2))
        p.drawEllipse(3, 3, 62, 62)
        symbol("#0e2428").render(p, QRectF(13, 13, 42, 42))
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.anchor = event.globalPosition().toPoint()
            self.offset = self.anchor - self.pos()
            self.dragged = False

    def mouseMoveEvent(self, event):
        if self.anchor is None:
            return
        pos = event.globalPosition().toPoint()
        if self.dragged or (pos - self.anchor).manhattanLength() >= QApplication.startDragDistance():
            self.dragged = True
            self.place(pos - self.offset, QApplication.screenAt(pos) or self.screen())
            self.saved = self.pos()

    def mouseReleaseEvent(self, event):
        if self.anchor is not None and event.button() == Qt.LeftButton:
            self.anchor = None
            if not self.dragged:
                self.restore.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Space, Qt.Key_Escape):
            self.restore.emit()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        event.ignore()
        self.restore.emit()


class Titlebar(QWidget):
    """Barra de título con los colores de la app: reemplaza la gris del sistema."""

    def __init__(self, window):
        super().__init__(objectName="titlebar")
        self.win = window
        self.setFixedHeight(BAR)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 6, 0)
        h.setSpacing(8)
        self.logo = QLabel()
        h.addWidget(self.logo)
        h.addWidget(QLabel("OrbWisp", objectName="titletext"))
        h.addStretch(1)
        for name, tip, action in (
            ("bubble", "Minimizar a burbuja" if UI == "es" else "Minimize to bubble", window.show_bubble),
            ("min", "Minimizar" if UI == "es" else "Minimize", window.showMinimized),
            ("close", tr("Cerrar"), window.close),
        ):
            b = QToolButton(objectName="win_" + name, toolTip=tip, cursor=Qt.PointingHandCursor, clicked=action)
            b.setFixedSize(30, 24)
            b.setAccessibleName(tip or "—")
            if name == "bubble":
                self.bubble_btn = b
            else:
                b.setIcon(self.glyph(name))
            b.setIconSize(QSize(12, 12))
            h.addWidget(b)
        self.set_mode(False)

    def set_mode(self, manual):
        self.accent = QColor(MODE_COLORS[manual])
        self.bubble_btn.setIcon(self.glyph("bubble"))
        self.update()
        self.logo.setPixmap(badge(self.accent.name(), 20))

    def glyph(self, name):
        pm = QPixmap(24, 24)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#b7c4bd"), 2.2, Qt.SolidLine, Qt.RoundCap))
        if name == "bubble":
            p.drawEllipse(4, 4, 16, 16)
            p.setBrush(self.accent)
            p.setPen(Qt.NoPen)
            p.drawEllipse(9, 9, 6, 6)
        elif name == "min":
            p.drawLine(5, 17, 19, 17)
        else:
            p.drawLine(6, 6, 18, 18)
            p.drawLine(18, 6, 6, 18)
        p.end()
        return QIcon(pm)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#101413"))
        g = QLinearGradient(0, 0, self.width(), 0)
        for at, a in ((0, 0), (0.5, 120), (1, 0)):
            c = QColor(self.accent)
            c.setAlpha(a)
            g.setColorAt(at, c)
        p.fillRect(QRect(0, self.height() - 1, self.width(), 1), g)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()


class Frame(QWidget):
    """Marco sin borde del sistema: barra propia arriba y bordes finos por donde se agranda la ventana."""

    def __init__(self, window, body):
        super().__init__(objectName="frame")
        self.win = window
        self.setMouseTracking(True)
        v = QVBoxLayout(self)
        v.setContentsMargins(EDGE, EDGE, EDGE, EDGE)
        v.setSpacing(0)
        self.titlebar = Titlebar(window)
        v.addWidget(self.titlebar)
        v.addWidget(body, 1)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#101413"))
        p.setPen(QPen(QColor("#2b3531"), 1))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def edges(self, pos):
        e = Qt.Edges()
        if pos.x() < EDGE + 2:
            e |= Qt.LeftEdge
        if pos.x() > self.width() - EDGE - 2:
            e |= Qt.RightEdge
        if pos.y() < EDGE + 2:
            e |= Qt.TopEdge
        if pos.y() > self.height() - EDGE - 2:
            e |= Qt.BottomEdge
        return e

    def mouseMoveEvent(self, ev):
        e = self.edges(ev.position().toPoint())
        diagonal = bool(e & (Qt.LeftEdge | Qt.RightEdge)) and bool(e & (Qt.TopEdge | Qt.BottomEdge))
        if diagonal:
            back = (e & Qt.LeftEdge and e & Qt.TopEdge) or (e & Qt.RightEdge and e & Qt.BottomEdge)
            self.setCursor(Qt.SizeFDiagCursor if back else Qt.SizeBDiagCursor)
        elif e & (Qt.LeftEdge | Qt.RightEdge):
            self.setCursor(Qt.SizeHorCursor)
        elif e:
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, ev):
        e = self.edges(ev.position().toPoint())
        if ev.button() == Qt.LeftButton and e and self.win.windowHandle() and not self.win.isMaximized():
            self.win.windowHandle().startSystemResize(e)
