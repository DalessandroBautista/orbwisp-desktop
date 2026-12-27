import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from claude_live import i18n


class Languages(unittest.TestCase):
    def test_catalogs(self):
        for code in i18n.LANGUAGES:
            strings = json.loads((i18n.ROOT / (code + ".json")).read_text("utf8"))
            self.assertEqual(set(strings), set(i18n.TEXTS), code)
            for source, translated in strings.items():
                for combo in ("Alt+M", "Alt+N", "Alt+Shift+M"):
                    if combo in source:
                        self.assertIn(combo, translated, (code, source))
            self.assertTrue(all(v.strip() for v in strings.values()), code)
            self.assertNotEqual(strings["Permitir una vez"], strings["Rechazar"], code)

    def test_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, default = Path(tmp) / "prefs", Path(tmp) / "default"
            default.write_text("ja")
            self.assertEqual(i18n.load_settings(cfg, default), ("ja", "ja"))
            cfg.write_text('{"mic":false}')
            self.assertEqual(i18n.load_settings(cfg, default), ("es", "es"))
            cfg.write_text('{"ui_language":"ru","speech_language":"pt"}')
            self.assertEqual(i18n.load_settings(cfg, default), ("ru", "pt"))
            cfg.write_text('{"ui_language":"../ru","speech_language":null}')
            self.assertEqual(i18n.load_settings(cfg, default), ("es", "es"))

    def test_words(self):
        from claude_live import audio, vision
        for code, word, point in [('en','yes','here'),('ja','あ','これ'),('ko','네','여기'),
                                  ('ru','да','это'),('pt','sim','isso'),('de','ja','hier'),('fr','oui','ici')]:
            with patch.object(audio,'SPEECH',code), patch.object(vision,'SPEECH',code):
                self.assertFalse(audio.is_noise(word))
                self.assertTrue(vision.is_pointing(point))

    def test_recognizer(self):
        import numpy as np

        from claude_live.audio import Ears
        ears = Mock(brand=False)
        ears._prompt = lambda language: Ears._prompt(ears, language)
        ears.stt.transcribe.return_value = ([], None)
        for lang in ("de","en","ja","es"):
            Ears._decode(ears,0,np.ones(512),language=lang)
            kwargs = ears.stt.transcribe.call_args.kwargs
            self.assertEqual(kwargs["language"],lang)
            self.assertEqual(kwargs["task"],"transcribe")
            self.assertEqual(bool(kwargs["initial_prompt"]),lang=="es")

    def test_independent_preferences(self):
        import os

        from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QWidget

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        parent.cfg = {"ui_language": "es", "speech_language": "es"}
        parent.apply = Mock()
        parent.say_notice = Mock()

        def choose_language(dialog):
            ui, speech = dialog.findChildren(QComboBox)
            ui.setCurrentIndex(ui.findData("ja"))
            self.assertEqual(speech.currentData(), "es")
            return QDialog.Accepted

        with patch.object(QDialog, "exec", choose_language):
            i18n.language_dialog(parent)
        self.assertEqual(parent.cfg, {"ui_language": "ja", "speech_language": "es"})
        parent.apply.assert_called_once()
        parent.close()
        app.processEvents()


class ShortcutText(unittest.TestCase):
    def test_shortcut_labels(self):
        from claude_live import shortcuts

        self.assertEqual([shortcuts.label(k) for k, _ in shortcuts.BINDINGS],
                         ["Alt+M", "Alt+N", "Alt+Shift+M"])

    def test_brand_prompt_only_with_wake_word(self):
        from claude_live.audio import Ears
        ears = Mock(brand=True)
        self.assertIn("OrbWisp", Ears._prompt(ears, "es"))
        self.assertIn("OrbWisp", Ears._prompt(ears, "en"))
        ears.brand = False
        self.assertIsNone(Ears._prompt(ears, "en"))
