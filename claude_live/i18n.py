"""Local catalogs. Read preferences before loading Qt labels or starting speech threads."""
import json
from pathlib import Path

from .system import CONFIG, FROZEN

ROOT = Path(__file__).with_name("locales")
LANGUAGES = json.loads((ROOT / "index.json").read_text("utf8"))


def native_language():
    from PySide6.QtCore import QLocale

    tag = QLocale.system().name().lower().replace("_", "-")
    if tag in {"zh-tw", "zh-hk", "zh-mo"}:
        return "zh-TW"
    primary = tag.split("-")[0]
    return {"nb": "no", "nn": "no", "tl": "fil"}.get(primary, primary)


def load_settings(config, bundled):
    try:
        cfg = json.loads(Path(config).read_text("utf8"))
        if not isinstance(cfg, dict):
            cfg = {}
    except (ValueError, OSError):
        cfg = {}
    try:
        default = Path(bundled).read_text("utf8").strip()
    except OSError:
        default = native_language() if FROZEN else "es"
    # Existing installations predate language selection and default to Rioplatense Spanish.
    default = "es" if cfg or default not in LANGUAGES else default
    ui = cfg.get("ui_language", default)
    speech = cfg.get("speech_language", default)
    return tuple(k if isinstance(k, str) and k in LANGUAGES else "es" for k in (ui, speech))


UI, SPEECH = load_settings(CONFIG, ROOT / "default.txt")
INFO = LANGUAGES[SPEECH]
STT = INFO["stt"]
TEXTS = json.loads((ROOT / (UI + ".json")).read_text("utf8"))
SPOKEN = TEXTS if UI == SPEECH else json.loads((ROOT / (SPEECH + ".json")).read_text("utf8"))


def tr(text):
    key = text.strip()
    return text.replace(key, TEXTS.get(key, key), 1) if key else text


def spoken(text):
    return SPOKEN.get(text, text)


def language_dialog(parent):
    from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QPushButton

    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Idioma y voz"))
    form = QFormLayout(dialog)
    ui, voice = QComboBox(), QComboBox()
    for code, data in LANGUAGES.items():
        for combo in (ui, voice):
            combo.addItem(data["name"], code)
    ui.setCurrentIndex(ui.findData(parent.cfg.get("ui_language", UI)))
    voice.setCurrentIndex(voice.findData(parent.cfg.get("speech_language", SPEECH)))
    form.addRow(tr("Idioma de la interfaz"), ui)
    form.addRow(tr("Idioma de la conversación"), voice)
    note = QLabel(wordWrap=True)
    form.addRow(note)

    def update():
        info = LANGUAGES[voice.currentData()]
        note.setText(tr("No hay reconocimiento de voz para este idioma. Puedes escribir o elegir otro idioma de voz.")
                     if not info["stt"] else tr("Voz local") if info["local"] else tr("Solo texto"))

    voice.currentIndexChanged.connect(update)
    update()
    form.addRow(QLabel(tr("Se aplicará al volver a abrir OrbWisp."), wordWrap=True))
    save = QPushButton(tr("Guardar"), clicked=dialog.accept)
    form.addRow(save)
    if dialog.exec():
        parent.cfg.update(ui_language=ui.currentData(), speech_language=voice.currentData())
        parent.apply()
        parent.say_notice(tr("Se aplicará al volver a abrir OrbWisp."))
