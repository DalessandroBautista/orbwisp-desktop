"""Perfiles independientes. Sólo Claude Code administra las credenciales."""
import json
import os
import subprocess
from uuid import uuid4

from PySide6.QtCore import QProcess, QProcessEnvironment, QTimer
from PySide6.QtWidgets import QComboBox, QDialog, QPushButton, QVBoxLayout

from .brain import clean_env
from .engines import claude_root
from .i18n import UI, tr
from .panels import Job, label
from .system import DATA, QUIET, TEXT, program

TITLE = "Cuenta de Claude" if UI == "es" else "Claude account"
DEFAULT = "Predeterminada" if UI == "es" else "Default"


def profile(key):
    if not key:
        return os.path.abspath(claude_root())
    if key == "home":
        return os.path.expanduser("~/.claude")
    if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
        raise ValueError("Invalid Claude profile")
    return os.path.join(DATA, "claude-profiles", key)


def identity(key):
    result = subprocess.run([*program("claude"), "auth", "status", "--json"],
                            env=clean_env(profile(key)), capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=15, **TEXT, **QUIET)
    if result.returncode:
        return ""
    info = json.loads(result.stdout)
    return (info.get("email") or "") if info.get("loggedIn") else ""


class Accounts(QDialog):
    def __init__(self, parent, active, names):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(360)
        if os.path.realpath(profile("")) != os.path.realpath(profile("home")) and os.path.isdir(profile("home")):
            names.setdefault("home", "Claude Code (~/.claude)")
        self.names = names
        self.active = active
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(label(TITLE))
        self.combo = QComboBox(accessibleName=TITLE)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for key, name in names.items():
            self.combo.addItem(name + ("  ✓" if key == active else ""), key)
        self.combo.setCurrentIndex(self.combo.findData(active))
        layout.addWidget(self.combo)
        self.add = QPushButton("+ Agregar cuenta" if UI == "es" else "+ Add account", clicked=self.login)
        layout.addWidget(self.add)
        self.note = label()
        layout.addWidget(self.note)
        self.use = QPushButton(tr("Usar"), objectName="main", clicked=self.verify)
        layout.addWidget(self.use)
        layout.addWidget(QPushButton(tr("Cancelar"), clicked=self.reject))
        self.combo.currentIndexChanged.connect(self.update_selection)
        self.update_selection()
        self.proc = None

    def update_selection(self):
        self.use.setEnabled(self.combo.currentData() != self.active)
        self.note.setText("Al cambiar de cuenta se abre una charla en blanco." if UI == "es"
                          else "Switching accounts starts a new chat.")

    def waiting(self):
        for widget in (self.combo, self.add, self.use):
            widget.setEnabled(False)

    def login(self):
        self.key = uuid4().hex
        try:
            cmd = program("claude")
            os.makedirs(profile(self.key), mode=0o700)
        except OSError as error:
            self.note.setText(str(error))
            return
        self.waiting()
        self.note.setText("Iniciá sesión en el navegador y volvé acá." if UI == "es"
                          else "Sign in in your browser, then return here.")
        env = QProcessEnvironment()
        for name, value in clean_env(profile(self.key)).items():
            env.insert(name, value)
        self.proc = QProcess(self)
        self.proc.setProcessEnvironment(env)
        self.proc.setStandardOutputFile(QProcess.nullDevice())
        self.proc.setStandardErrorFile(QProcess.nullDevice())
        self.proc.errorOccurred.connect(lambda error: self.failed() if error == QProcess.FailedToStart else None)
        self.proc.finished.connect(self.logged_in)
        QTimer.singleShot(300000, self.proc.kill)
        self.proc.start(cmd[0], [*cmd[1:], "auth", "login", "--claudeai"])

    def logged_in(self, code, status):
        if code == 0 and status == QProcess.NormalExit:
            self.verify(new=True)
        else:
            self.failed()

    def failed(self):
        self.combo.setEnabled(True)
        self.add.setEnabled(True)
        self.update_selection()
        self.note.setText("No se pudo verificar la cuenta. Volvé a iniciar sesión." if UI == "es"
                          else "Could not verify account. Please sign in again.")

    def verify(self, *, new=False):
        if not new:
            self.key = self.combo.currentData()
        self.waiting()
        self.note.setText("Verificando…" if UI == "es" else "Checking…")
        key = self.key
        Job(lambda: identity(key), self.checked)

    def checked(self, email, error):
        if not self.isVisible():
            return
        if not email:
            self.failed()
            return
        if self.key in self.names:
            self.names[self.key] = email
            self.accept()
            return
        self.names[self.key] = email
        self.combo.addItem(email, self.key)
        self.combo.setCurrentIndex(self.combo.count() - 1)
        self.combo.setEnabled(True)
        self.add.setEnabled(True)

    def reject(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(1000)
        super().reject()
