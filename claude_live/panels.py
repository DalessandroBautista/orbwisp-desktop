"""Selector de IA, modelo y esfuerzo; sesiones de otras IA; y voces."""
import datetime
import os
import threading
import time
from typing import ClassVar

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from . import models, voices
from .engines import ALWAYS_ASK, CLIS, EFFORTS, installed
from .i18n import SPEECH, tr
from .system import PACKAGE
from .widgets import Feed, tool

LOGOS = os.path.join(os.path.dirname(__file__), "logos")
ROLE = Qt.UserRole


def logo(cli, size=20):
    name = CLIS[cli][3]
    path = os.path.join(LOGOS, name + ".svg")
    if name == "antigravity" and os.path.exists("/usr/share/pixmaps/antigravity.png"):
        path = "/usr/share/pixmaps/antigravity.png"
    if os.path.exists(path):
        return QIcon(path)
    px = QPixmap(size * 3, size * 3)  # sin logo: la inicial
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setPen(Qt.white)
    f = p.font()
    f.setPixelSize(size * 2)
    f.setBold(True)
    p.setFont(f)
    p.drawText(px.rect(), Qt.AlignCenter, CLIS[cli][0][0])
    p.end()
    return QIcon(px)


class Job(QObject):
    """Corre algo lento en un hilo y devuelve el resultado en el de la ventana: done(resultado, error)."""
    done = Signal(object, object)
    alive: ClassVar[set] = set()

    def __init__(self, work, done):
        super().__init__()

        def safe(result, error):
            try:
                done(result, error)
            except RuntimeError:
                pass  # cerraron la ventana antes de que terminara
        self.done.connect(safe)
        self.done.connect(lambda *_: Job.alive.discard(self))
        Job.alive.add(self)
        threading.Thread(target=self._run, args=(work,), daemon=True).start()

    def _run(self, work):
        try:
            out = (work(), None)
        except Exception as e:  # noqa: BLE001 — comunicar fallas de cualquier tarea al hilo Qt
            out = (None, str(e) or type(e).__name__)
        self.done.emit(*out)


def label(text="", name="hint", wrap=True):
    w = QLabel(text, objectName=name, wordWrap=wrap)
    w.setTextFormat(Qt.PlainText)
    return w


def header(lst, text):
    it = QListWidgetItem(text, lst)
    it.setFlags(Qt.NoItemFlags)
    it.setData(ROLE, None)
    return it


def narrow(lst, text):
    """Deja a la vista lo que coincide, y los títulos que todavía tienen algo abajo."""
    words = text.lower().split()
    title, any_left = None, False
    for i in range(lst.count()):
        it = lst.item(i)
        if it.data(ROLE) is None:
            if title:
                title.setHidden(not any_left)
            title, any_left = it, False
        else:
            hide = not all(w in (it.text() + " " + (it.data(ROLE + 1) or "")).lower() for w in words)
            it.setHidden(hide)
            any_left |= not hide
    if title:
        title.setHidden(not any_left)


class FirstRun(QDialog):
    """La primera vez faltan los modelos de voz: se bajan sólo si decís que sí."""
    step = Signal(str, object, object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("OrbWisp")
        self.setFixedWidth(400)
        self.halt = False
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 22, 22, 22)
        v.setSpacing(14)
        size = sum(f[2] for f in models.missing()) / 1e6
        v.addWidget(label(tr("Falta bajar las voces"), "caption"))
        self.text = label(tr("Descarga los modelos de voz para procesar el audio localmente.") + f" ({size:.0f} MB)")
        v.addWidget(self.text)
        self.bar = QProgressBar(textVisible=False, maximum=1000, visible=False)
        v.addWidget(self.bar)
        row = QHBoxLayout()
        self.go = QPushButton(tr("Descargar"), objectName="main", clicked=self.fetch)
        row.addWidget(self.go, 2)
        row.addWidget(QPushButton(tr("Salir"), clicked=self.reject), 1)
        v.addLayout(row)
        self.step.connect(self.show_step)

    def show_step(self, what, done, total):
        self.bar.setValue(int(1000 * done / total))
        self.text.setText(f"{what} · {done / 1e6:.0f} / {total / 1e6:.0f} MB")

    def fetch(self):
        self.go.setEnabled(False)
        self.bar.show()
        seen = [0.0]

        def progress(*a):
            if time.monotonic() - seen[0] > 0.1 or "(" in a[0]:
                seen[0] = time.monotonic()
                self.step.emit(*a)

        def done(_, error):
            if self.halt:
                return
            if error:
                self.text.setText(tr("No se pudo completar:") + f" {error}")
                self.go.setText(tr("Reintentar"))
                self.go.setEnabled(True)
            else:
                self.accept()
        Job(lambda: models.fetch(progress, lambda: self.halt), done)

    def done(self, code):
        self.halt = True
        super().done(code)


class ModelPicker(QWidget):
    """Se despliega dentro de la ventana, debajo del botón del modelo. Nada cambia hasta tocar «Usar»."""
    chosen = Signal(str, str, str, str)  # IA, id del modelo, nombre, esfuerzo
    closed = Signal()

    def __init__(self, parent, catalog, current, top):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.catalog, self.before, self.top = catalog, dict(current), top
        self.pick = dict(current)  # cli, model, name, effort
        self.panel = QFrame(self, objectName="panel")
        v = QVBoxLayout(self.panel)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(9)
        self.clis = QComboBox(iconSize=QSize(20, 20), toolTip=tr("Elegir IA"))
        self.clis.setAccessibleName("IA")
        self.clis.setItemDelegate(QStyledItemDelegate(self.clis))  # si no, la lista ignora el estilo
        for cli in installed():
            self.clis.addItem(logo(cli), CLIS[cli][0], cli)
        self.clis.setCurrentIndex(self.clis.findData(self.pick["cli"]))
        self.clis.currentIndexChanged.connect(lambda _: self.show_cli(self.clis.currentData()))
        v.addWidget(self.clis)
        self.search = QLineEdit(placeholderText=tr("Buscar modelo"), clearButtonEnabled=True)
        self.search.textChanged.connect(lambda t: narrow(self.list, t))
        self.list = QListWidget(objectName="plain", horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        self.list.setMinimumHeight(70)
        self.list.itemClicked.connect(self.pick_model)
        self.list.itemActivated.connect(self.pick_model)
        self.note = label()
        again = tool("again", tr("Volver a pedirle a esta IA su lista de modelos"))
        again.clicked.connect(lambda: self.load(force=True))
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(self.search)
        row.addWidget(again)
        v.addLayout(row)
        v.addWidget(self.list, 1)
        v.addWidget(self.note)
        self.effort_title = label(tr("Esfuerzo"))
        v.addWidget(self.effort_title)
        self.effort_box = QFrame(objectName="switch")
        self.effort_row = QGridLayout(self.effort_box)
        self.effort_row.setContentsMargins(3, 3, 3, 3)
        self.effort_row.setSpacing(2)
        v.addWidget(self.effort_box)
        self.ok = QPushButton(tr("Usar"), objectName="main", clicked=self.accept)
        v.addWidget(self.ok)
        if self.clis.currentIndex() < 0:
            self.clis.setCurrentIndex(0)
        else:
            self.show_cli(self.pick["cli"])
        parent.installEventFilter(self)
        self.place()
        self.show()
        self.raise_()
        self.search.setFocus()

    def place(self):
        """Siempre adentro de la ventana, del tamaño que tenga."""
        area = self.parentWidget().rect().adjusted(0, self.top, 0, 0)
        self.setGeometry(area)
        self.panel.setGeometry(10, 0, min(area.width() - 20, 520), min(area.height() - 10, 600))

    def eventFilter(self, _, e):
        if e.type() == QEvent.Resize:
            self.place()
        return False

    def closeEvent(self, e):
        super().closeEvent(e)
        self.closed.emit()

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), QColor(14, 14, 17, 190))

    def mousePressEvent(self, e):
        if not self.panel.geometry().contains(e.position().toPoint()):
            self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close()

    def focusNextPrevChild(self, forward):
        """El tabulador no se escapa a los controles tapados."""
        w = at = self.focusWidget() or self
        while True:
            w = w.nextInFocusChain() if forward else w.previousInFocusChain()
            if w is at:
                return True
            if self.isAncestorOf(w) and w.isVisible() and w.isEnabled() and w.focusPolicy() & Qt.TabFocus:
                w.setFocus(Qt.TabFocusReason if forward else Qt.BacktabFocusReason)
                return True

    def show_cli(self, cli):
        if cli != self.pick["cli"]:
            self.pick = {"cli": cli, "model": "", "name": "", "effort": ""}
        self.search.clear()
        self.load()

    def load(self, force=False):
        cli = self.pick["cli"]
        self.fill()
        if force or not self.catalog.fresh(cli):
            self.note.setText(tr("Consultando sus modelos…"))
            Job(lambda: self.catalog.refresh(cli), lambda *_: self.pick["cli"] == cli and self.fill())

    def fill(self):
        cli = self.pick["cli"]
        data = self.catalog.data.get(cli, {})
        self.list.clear()
        groups = {}
        for m in data.get("models", []):
            groups.setdefault(m["group"], []).append(m)
        # En OpenCode primero lo que no se cobra por uso.
        rank = {"": 0, "OpenCode Go": 1, "OpenCode Zen": 2, "OpenAI": 3, "GitHub Copilot": 4, "Anteriores": 9}
        for g in sorted(groups, key=lambda g: (rank.get(g, 5), g)):
            if g:
                header(self.list, g)
            for m in groups[g]:
                it = QListWidgetItem(m["name"], self.list)
                it.setData(ROLE, m["id"])
                it.setData(ROLE + 1, g)
                it.setToolTip(m["id"])
                if m["id"] == self.pick["model"]:
                    self.list.setCurrentItem(it)
        notes = []
        if data.get("error"):
            login = "auth" in data["error"].lower()
            notes.append(tr("Falta iniciar sesión: abrí una terminal y ejecutá «") + CLIS[cli][1] + "»" if login
                         else tr("No está disponible:") + " " + data["error"][:220])
        elif cli == "opencode":
            notes.append(tr("Los grupos con clave propia, como OpenRouter o Google, pueden cobrar aparte de tu suscripción."))
        if cli not in ALWAYS_ASK and not data.get("error"):
            notes.append(tr("Usa los permisos que ya le diste en su configuración: puede actuar sin preguntarte."))
        self.note.setText("\n".join(notes))
        self.note.setVisible(bool(notes))
        self.show_efforts(self.catalog_efforts())
        self.show_pick()

    def catalog_efforts(self):
        models = self.catalog.data.get(self.pick["cli"], {}).get("models", [])
        return next((m["efforts"] for m in models if m["id"] == self.pick["model"]), [])

    def pick_model(self, item):
        if item.data(ROLE) is None:
            return
        self.pick.update(model=item.data(ROLE), name=item.text())
        found = self.catalog_efforts()
        self.show_efforts(found)
        self.show_pick()
        if found is None:
            cli, model = self.pick["cli"], self.pick["model"]
            Job(lambda: self.catalog.efforts(cli, model),
                lambda r, e: (self.pick["cli"], self.pick["model"]) == (cli, model) and self.show_efforts(r or []))

    def show_pick(self):
        self.ok.setEnabled(bool(self.pick["model"]))
        self.ok.setText(tr("Usar") + " " + self.pick["name"] if self.pick["model"] else tr("Elegí un modelo"))

    def show_efforts(self, levels):
        while self.effort_row.count():
            old = self.effort_row.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.efforts = QButtonGroup(self)
        self.effort_box.setVisible(bool(levels))
        if not levels:
            self.effort_title.setText(tr("Consultando esfuerzos…") if levels is None else tr("Esfuerzo") if not self.pick["model"]
                                      else tr("Este modelo no permite elegir el esfuerzo"))
            if levels is not None and self.pick["model"]:
                self.pick["effort"] = ""
            return
        if self.pick["effort"] not in levels:  # para charlar conviene lo más ágil
            self.pick["effort"] = next((x for x in ("low", "minimal", "default") if x in levels), levels[0])
        self.effort_title.setText(tr("Esfuerzo: más alto piensa mejor, pero tarda y gasta más"))
        cols = len(levels) if len(levels) <= 5 else 4
        for i, x in enumerate(levels):
            b = QPushButton(EFFORTS.get(x, x).capitalize(), checkable=True, checked=x == self.pick["effort"])
            b.clicked.connect(lambda _=False, x=x: self.pick.update(effort=x))
            self.efforts.addButton(b)
            self.effort_row.addWidget(b, i // cols, i % cols)

    def accept(self):
        p = self.pick
        self.close()
        if p["model"] and p != self.before:
            self.chosen.emit(p["cli"], p["model"], p["name"], p["effort"])


def ago(t):
    if not t:
        return ""
    mins = (time.time() - t) / 60
    if mins < 60:
        return f"{max(1, int(mins))} min"
    if mins < 60 * 24:
        return f"{int(mins / 60)} h"
    return datetime.datetime.fromtimestamp(t).strftime("%d/%m/%Y")


class SessionsDialog(QDialog):
    """Leer charlas de cualquier IA instalada, seguirlas acá, o pasárselas a la que está hablando."""
    resume = Signal(str, str, str)  # IA, id, carpeta
    attach = Signal(str, str)  # título, texto

    def __init__(self, parent, catalog, cli, who):
        super().__init__(parent)
        self.setWindowTitle(tr("Sesiones de tus IA"))
        self.resize(900, 640)
        self.catalog, self.cli, self.row, self.talk, self.who = catalog, cli, None, [], who
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)
        tabs = QHBoxLayout()
        self.tabs = QButtonGroup(self)
        for c in installed():
            b = QPushButton(logo(c), CLIS[c][0], objectName="cli", checkable=True, checked=c == cli)
            b.clicked.connect(lambda _=False, c=c: self.load(c))
            self.tabs.addButton(b)
            tabs.addWidget(b)
        tabs.addStretch()
        v.addLayout(tabs)
        body = QHBoxLayout()
        left = QVBoxLayout()
        self.search = QLineEdit(placeholderText=tr("Buscar por título o carpeta"), clearButtonEnabled=True)
        self.search.textChanged.connect(lambda t: narrow(self.list, t))
        self.list = QListWidget(wordWrap=True, horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        self.list.setFixedWidth(310)
        self.search.setFixedWidth(310)
        self.list.currentItemChanged.connect(self.open)
        left.addWidget(self.search)
        left.addWidget(self.list, 1)
        body.addLayout(left)
        right = QVBoxLayout()
        self.title = label(tr("Elegí una sesión para leerla"), "caption")
        self.where = label()
        self.feed = Feed()
        right.addWidget(self.title)
        right.addWidget(self.where)
        right.addWidget(self.feed, 1)
        row = QHBoxLayout()
        self.follow = QPushButton(tr("Seguirla acá"), objectName="main", clicked=self.on_follow, enabled=False)
        self.follow.setToolTip(tr("Abre esta charla en OrbWisp, con la misma IA y en su carpeta"))
        self.give = QPushButton(tr("Pasársela a") + " " + who, clicked=self.on_give, enabled=False)
        self.give.setToolTip(tr("Va como contexto con lo próximo que digas"))
        row.addWidget(self.follow)
        row.addWidget(self.give)
        row.addStretch()
        right.addLayout(row)
        body.addLayout(right, 1)
        v.addLayout(body, 1)
        self.load(cli)

    def load(self, cli):
        self.cli = cli
        self.list.clear()
        self.show_talk(None, [])
        self.title.setText(tr("Buscando las sesiones de") + " " + CLIS[cli][0] + "…")

        def got(rows, error):
            if self.cli != cli:
                return
            self.title.setText(tr("No pude leerlas:") + " " + error[:200] if error else
                               tr("Elegí una sesión para leerla") if rows else tr("No hay sesiones guardadas"))
            for r in rows or []:
                it = QListWidgetItem(self.list)
                it.setText(" ".join(r["title"].split())[:90] or tr("Sin título"))
                it.setData(ROLE, r)
                folder = os.path.basename(r["cwd"].rstrip("/")) or "/"
                it.setData(ROLE + 1, r["cwd"])
                it.setText(f"{it.text()}\n{folder} · {ago(r['when'])}")
        Job(lambda: self.catalog.consult(cli).sessions(), got)

    def open(self, item, _=None):
        r = item.data(ROLE) if item else None
        if not r:
            return
        self.show_talk(r, [])
        self.title.setText(tr("Leyendo…"))
        # Pasar rápido por la lista no tiene que abrirlas todas.
        QTimer.singleShot(250, lambda: self.row is r and self.fetch(r))

    def fetch(self, r):
        cli = self.cli

        def got(talk, error):
            if self.row is not r:
                return
            self.show_talk(r, talk or [])
            if error:
                self.where.setText(tr("No pude leerla:") + " " + error[:300])
            elif not talk:
                self.where.setText(tr("Esta sesión no tiene mensajes."))
        Job(lambda: self.catalog.consult(cli).read(r), got)

    def show_talk(self, r, talk):
        self.row, self.talk = r, talk
        self.title.setText(" ".join(r["title"].split())[:110] if r else "")
        self.where.setText(f"{r['cwd']}  ·  {ago(r['when'])}" if r else "")
        self.feed.show_items([(w, t if len(t) < 6000 else t[:6000] + " […]") for w, t in talk[-120:]])
        here = bool(r) and os.path.isdir(r["cwd"])
        self.follow.setEnabled(bool(talk) and here and r["resumable"])
        self.give.setEnabled(bool(talk))

    def on_follow(self):
        self.resume.emit(self.cli, self.row["id"], self.row["cwd"])
        self.close()

    def on_give(self):
        self.attach.emit(" ".join(self.row["title"].split())[:80], transcript(self.talk))
        self.close()


def transcript(talk, limit=16000):
    """El final de una charla como texto, para pasársela a otra IA."""
    text = "\n\n".join(f"{tr('Usuario') if w == 'vos' else 'IA'}: {t}" for w, t in talk if w in ("vos", "claude"))
    return text if len(text) <= limit else "[…]" + text[-limit:]


class VoicesDialog(QDialog):
    """Tocás una voz y se presenta. Abajo, cómo sumar más."""
    chosen = Signal(str, str)
    eleven: ClassVar[list] = []

    def __init__(self, parent, current, forget_key):
        super().__init__(parent)
        self.setWindowTitle(tr("Voces"))
        self.resize(480, 700)
        self.current, self.forget_key = current, forget_key
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)
        self.search = QLineEdit(placeholderText=tr("Buscar por nombre, país o acento"), clearButtonEnabled=True)
        self.search.textChanged.connect(lambda t: narrow(self.list, t))
        v.addWidget(self.search)
        self.list = QListWidget()
        self.list.itemClicked.connect(self.pick)
        self.list.itemActivated.connect(self.pick)
        v.addWidget(self.list, 1)
        self.note = label(tr("Las voces por internet mandan a ese servicio el texto de lo que dice la IA. Las de tu PC, no."))
        v.addWidget(self.note)
        row = QHBoxLayout()
        self.clone_btn = QPushButton(tr("Clonar desde un audio"), clicked=self.on_clone)
        self.eleven_btn = QPushButton(tr("Conectar ElevenLabs"), clicked=self.on_eleven)
        row.addWidget(self.clone_btn, 1)
        row.addWidget(self.eleven_btn, 1)
        v.addLayout(row)
        self.more = QPushButton(tr("Instalar 27 voces más en tu PC (230 MB)"), clicked=self.on_install)
        self.more.setVisible(not PACKAGE and not voices.pocket_bin())  # la Store no admite bajar programas
        v.addWidget(self.more)
        self.form = QFrame(objectName="card", visible=False)
        v.addWidget(self.form)
        self.fill()
        if SPEECH != "es":
            for button in (self.clone_btn, self.eleven_btn, self.more):
                button.hide()
        elif not VoicesDialog.eleven:
            Job(self.fetch_eleven, self.got_eleven)

    def fill(self):
        self.list.clear()
        group = None
        for key, name, detail, g in voices.catalog(VoicesDialog.eleven):
            if g != group:
                header(self.list, g)
                group = g
            it = QListWidgetItem(f"{name}  ·  {detail}", self.list)
            it.setData(ROLE, key)
            it.setData(ROLE + 1, g + " " + name)
            if key == self.current:
                self.list.setCurrentItem(it)
                self.list.scrollToItem(it)
        self.eleven_btn.setText(tr("Desconectar ElevenLabs") if VoicesDialog.eleven else tr("Conectar ElevenLabs"))

    def pick(self, item):
        key = item.data(ROLE)
        if key:
            self.current = key
            self.chosen.emit(key, item.text().split("  ·  ")[0])

    # --- formularios: se arman en el mismo lugar, sin abrir más ventanas
    def show_form(self, rows, action, go):
        old = self.form.layout()
        if old:
            QWidget().setLayout(old)  # se lleva los campos anteriores
        col = QVBoxLayout(self.form)
        for w in rows:
            col.addWidget(w)
        line = QHBoxLayout()
        self.go = QPushButton(action, objectName="main", clicked=go)
        line.addWidget(self.go)
        line.addWidget(QPushButton(tr("Cancelar"), clicked=lambda: self.form.setVisible(False)))
        col.addLayout(line)
        self.form.setVisible(True)

    def busy(self, text):
        self.note.setText(text)
        self.go.setEnabled(False)

    def result(self, error, ok):
        self.note.setText(error or ok)
        self.go.setEnabled(True)
        if not error:
            self.form.setVisible(False)
        self.fill()

    @staticmethod
    def link(text):
        w = QLabel(text, wordWrap=True, openExternalLinks=True, objectName="hint")
        return w

    def fetch_eleven(self):
        key = voices.secret("elevenlabs")
        return voices.eleven_voices(key) if key else []

    def got_eleven(self, rows, error):
        VoicesDialog.eleven = rows or []
        if error:
            self.note.setText(error)
        self.fill()

    def on_eleven(self):
        if VoicesDialog.eleven:
            voices.save_secret("elevenlabs", "")
            VoicesDialog.eleven = []
            self.forget_key()
            self.fill()
            self.note.setText(tr("Listo, borré la clave de ElevenLabs de esta PC."))
            return
        key = QLineEdit(placeholderText=tr("Clave de API"), echoMode=QLineEdit.Password)

        def go():
            value = key.text().strip()
            if not value:
                return
            self.busy(tr("Probando la clave…"))

            def work():
                rows = voices.eleven_voices(value)
                voices.save_secret("elevenlabs", value)
                return rows

            def done(rows, error):
                if rows is not None:
                    VoicesDialog.eleven = rows
                    self.forget_key()
                self.result(error, str(len(rows or [])) + " " + tr("voces de tu cuenta."))
            Job(work, done)
        self.show_form([self.link(
            'Creá la clave en <a style="color:#a9b4ff" href="https://elevenlabs.io/app/settings/api-keys">elevenlabs.io</a>, '
            "con permiso para voces y texto a voz. Queda guardada en el llavero de tu PC. Lo que diga la IA gasta el cupo de tu cuenta."),
            key], tr("Conectar"), go)

    def on_clone(self):
        if not voices.pocket_bin():
            self.note.setText(tr("Para clonar primero hay que instalar las voces extra."))
            return
        path = []
        pick = QPushButton(tr("Elegir audio…"))

        def choose():
            f, _ = QFileDialog.getOpenFileName(self, tr("Audio con la voz"), os.path.expanduser("~"),
                                               "Audio (*.wav *.mp3 *.m4a *.ogg *.opus *.flac *.aac *.webm)")
            if f:
                path[:] = [f]
                pick.setText(os.path.basename(f))
                name.setText(name.text() or os.path.splitext(os.path.basename(f))[0][:30])
        pick.clicked.connect(choose)
        name = QLineEdit(placeholderText=tr("Nombre de la voz"))
        mine = QCheckBox(tr("Es mi voz, o tengo permiso de esa persona"))
        token = QLineEdit(placeholderText=tr("Clave de Hugging Face (sólo la primera vez)"), echoMode=QLineEdit.Password)
        rows = [self.link(tr("Entre 10 y 30 segundos de una sola persona hablando claro, sin música. Todo se procesa en tu PC.")),
                pick, name, mine]
        if not voices.secret("huggingface"):
            rows += [self.link(
                'La primera vez: entrá a <a style="color:#a9b4ff" href="https://huggingface.co/kyutai/pocket-tts">la página de Pocket TTS</a> '
                'con tu cuenta, aceptá sus condiciones y pegá acá una <a style="color:#a9b4ff" '
                'href="https://huggingface.co/settings/tokens">clave de lectura</a>. Es gratis.'), token]

        def go():
            if not path or not name.text().strip():
                self.note.setText(tr("Falta elegir el audio o ponerle nombre."))
                return
            if not mine.isChecked():
                self.note.setText(tr("Sólo se puede clonar tu voz, o la de alguien que te dio permiso."))
                return
            self.busy(tr("Clonando la voz. La primera vez baja el modelo y puede tardar unos minutos…"))
            args = (name.text(), path[0], token.text().strip())

            def work():
                if args[2]:
                    voices.save_secret("huggingface", args[2])
                try:
                    return voices.add_clone(args[0], args[1])
                except voices.VoiceError:
                    if args[2]:
                        voices.save_secret("huggingface", "")  # que la vuelva a pedir
                    raise

            def done(new, error):
                self.result(error, tr("Voces") + " · " + new)
            Job(work, done)
        self.show_form(rows, tr("Clonar"), go)

    def on_install(self):
        self.more.setEnabled(False)
        self.note.setText(tr("Bajando Pocket TTS…"))

        def done(_, error):
            self.more.setEnabled(True)
            self.more.setVisible(bool(error))
            self.note.setText(error or tr("Listo. La primera vez que uses una tarda más, porque baja el modelo."))
            self.fill()
        Job(voices.install_pocket, done)
