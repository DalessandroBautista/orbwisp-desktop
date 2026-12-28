import hashlib
import io
import os
import tempfile
import time
import unittest
from unittest import mock

import numpy as np
from PIL import Image

from claude_live import audio, models, system, voices
from claude_live.__main__ import Window, yes_or_no
from claude_live.audio import (
    SentenceSplitter,
    is_echo,
    is_noise,
    unfinished,
    words_with_times,
)
from claude_live.engines import (
    AcpBrain,
    acp_talk,
    claude_text,
    codex_talk,
    parse_acp_models,
)
from claude_live.panels import transcript
from claude_live.vision import Eyes, Frame, encode, is_pointing, pick_point, thumb


def frame(t, color):
    im = Image.new("RGB", (1920, 1080), color)
    return Frame(t, encode(im), thumb(im), (0, 0))


class Logic(unittest.TestCase):
    def test_words(self):
        self.assertEqual(words_with_times([" ac", "á", ".", " ya"], [1, 1.1, 1.2, 2], 10), [("acá.", 11), ("ya", 12)])

    def test_pointing(self):
        self.assertTrue(all(map(is_pointing, ["Esto,", "acá", "ahí.", "ESTE"])))
        self.assertFalse(any(map(is_pointing, ["está", "botón", "estás"])))

    def test_pick_quiet_point(self):
        trail = [(i / 30, i * 40, 0) for i in range(15)] + [(0.5 + i / 30, 600, 300) for i in range(10)]
        self.assertEqual(pick_point(trail, 0.45)[1:], (600, 300))

    def test_two_points_and_unchanged(self):
        e = Eyes(print)
        t = time.monotonic()
        e.frames.extend(frame(t + i / 3, "navy") for i in range(12))
        e.trail.extend((t + i / 30, 300 if i < 45 else 1500, 500) for i in range(120))
        note, imgs = e.look([("este", t + 0.5), ("va", t + 1), ("acá", t + 2.5)])
        self.assertEqual(len(imgs), 3)
        self.assertIn("x=300", note)
        self.assertIn("x=1500", note)
        px = np.asarray(Image.open(io.BytesIO(imgs[0])))
        self.assertGreater(px[333, 200 - 20:200 - 16, 0].max(), 150)  # círculo en 300*2/3
        e.acknowledge(True)
        note, imgs = e.look([("hola", t + 3)])
        self.assertEqual((len(imgs), "no cambió" in note), (0, True))

    def test_off_sends_nothing(self):
        e = Eyes(print)
        e.frames.append(frame(1, "red"))
        e.enabled = False
        self.assertEqual(e.look([("esto", 1)]), ("", []))

    def test_yes_no(self):
        for t in ("Sí, te dejo.", "Dale", "Sí, dale."):
            self.assertIs(yes_or_no(t), True, t)
        self.assertIs(yes_or_no("No, pará"), False)
        for t in ("Mm.", "Sí, pero no eso", "Sí quiero que hagas otra cosa distinta"):
            self.assertIsNone(yes_or_no(t), t)

    def test_noise_and_echo(self):
        self.assertTrue(all(map(is_noise, ["Yeah.", "Mm.", "The owners.", "Oh yeah.", ""])))
        self.assertFalse(any(map(is_noise, ["Hola.", "Sí", "No", "See.", "Ahí se abre el flyer."])))
        self.assertTrue(is_echo("anotado seguí mostrando", "Anotado. Seguí mostrando."))
        self.assertFalse(is_echo("ahora mirá el mapa", "Anotado. Seguí mostrando."))

    def test_no_is_never_noise(self):
        self.assertFalse(is_noise("No, yeah."))
        self.assertFalse(is_noise("Mm, pará."))

    def test_yes_before_prompt_does_not_count(self):
        got = []
        w = mock.Mock(asks=[("1", "Read", {})], asked_at=10.0, partial="", voice_gate=lambda t: t)
        w.resolve = got.append
        Window.on_heard(w, "Sí, dale.", [("Sí,", 9.0), ("dale.", 9.4)])
        self.assertEqual(got, [])
        Window.on_heard(w, "Sí, dale.", [("Sí,", 10.5), ("dale.", 10.9)])
        self.assertEqual(got, [True])

    def test_online_voice_falls_back(self):
        m = audio.Mouth(lambda on: None, lambda e: None)
        m.voice = "edge:AR-Elena"
        used = []

        def speak(voice, text, speed):
            used.append(voice)
            if voice.startswith("edge"):
                raise OSError("sin red")
            return np.zeros(10, np.float32), 22050
        m.voices.speak = speak
        self.assertIsNotNone(m._make("hola"))
        m._make("otra")
        self.assertEqual(used, ["edge:AR-Elena", "daniela", "daniela"])

    def test_catalog_keys_are_unique(self):
        keys = [v[0] for v in voices.catalog([{"id": "x", "name": "X", "detail": ""}])]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("edge:AR-Elena", keys)
        self.assertIn("eleven:x", keys)

    def test_acp_models_without_repeats(self):
        opts = [{"category": "model", "type": "select", "options": [
            {"value": "go/a", "name": "OpenCode Go / A"}, {"value": "auto", "name": "Auto"}, {"value": "auto", "name": "Auto"}]},
            {"category": "thought_level", "type": "select", "options": [{"value": "low", "name": "Low"}]}]
        found, efforts = parse_acp_models(opts)
        self.assertEqual([(m["name"], m["group"]) for m in found], [("A", "OpenCode Go"), ("Auto", "")])
        self.assertEqual(efforts, ["low"])

    def test_reading_other_sessions(self):
        chunk = lambda k, t: {"sessionUpdate": k, "content": {"type": "text", "text": t}}
        self.assertEqual(acp_talk([chunk("user_message_chunk", "ho"), chunk("user_message_chunk", "la"),
                                   {"sessionUpdate": "tool_call"}, chunk("agent_message_chunk", "¡Hola!")]),
                         [("vos", "hola"), ("claude", "¡Hola!")])
        self.assertEqual(codex_talk({"turns": [{"items": [
            {"type": "userMessage", "content": [{"type": "text", "text": "a"}]}, {"type": "agentMessage", "text": "b"}]}]}),
            [("vos", "a"), ("claude", "b")])
        self.assertEqual(claude_text({"type": "user", "message": {"content": "mirá\n\n[Pantalla: x]"}}), "mirá")
        self.assertEqual(claude_text({"type": "user", "message": {"content": "<command-name>"}}), "")
        self.assertTrue(transcript([("vos", "x" * 20000)]).startswith("[…]"))

    def test_acp_permission_is_only_once(self):
        """Por voz nunca se concede un «siempre», aunque sea la única forma de permitir."""
        b = AcpBrain("agy", *[lambda *a: None] * 6)
        b.rpc = mock.Mock()
        ask = lambda *kinds: b._request(1, "session/request_permission", {
            "options": [{"optionId": k, "kind": k} for k in kinds], "toolCall": {}})
        ask("allow_always", "allow_once", "reject_once")
        b.answer(1, {}, True)
        b.rpc.reply.assert_called_with(1, {"outcome": {"outcome": "selected", "optionId": "allow_once"}})
        ask("allow_always", "reject_once")
        b.answer(1, {}, True)
        b.rpc.reply.assert_called_with(1, {"outcome": {"outcome": "cancelled"}})

    def test_missing_mic_warns_once(self):
        said = []
        e = audio.Ears(*[lambda *a: None] * 5, said.append)
        e._load = lambda: None
        e.mic = mock.Mock(start=lambda: True)
        tries = []

        def listen():
            tries.append(1)
            if len(tries) == 4:
                e._stop.set()
        e._listen = listen
        with mock.patch.object(audio.time, "sleep"):
            e.run()
        self.assertEqual((len(tries), len(said)), (4, 1))

    def test_download_is_verified(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(models, "FOLDER", d), \
                mock.patch.object(models, "FILES", (("algo", "x/algo.onnx", 4, hashlib.sha256(b"bien").hexdigest()),)):
            with mock.patch.object(models.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"malo")):
                self.assertRaises(OSError, models.fetch)
            self.assertEqual(os.listdir(d), [])
            with mock.patch.object(models.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"bien")):
                models.fetch()
            self.assertEqual(models.missing(), [])

    def test_windows_shims_run_directly(self):
        """El .cmd de npm se reemplaza por lo que ejecuta: así no se rompen los textos largos."""
        with tempfile.TemporaryDirectory() as d:
            cmd = os.path.join(d, "codex.cmd")
            for body, want in ((r'"%_prog%"  "%dp0%\node_modules\codex\bin\codex.js" %*', "codex.js"),
                               (r'"%dp0%\node_modules\claude\claude.exe"   %*', "claude.exe")):
                with open(cmd, "w") as f:
                    f.write("@ECHO off\n" + body)
                with mock.patch.object(system, "WINDOWS", True), mock.patch.object(system.shutil, "which", lambda n: cmd):
                    out = system.program("codex")
                self.assertTrue(out[-1].endswith(want), out)
                self.assertEqual(len(out), 2 if want.endswith(".js") else 1)

    def test_windows_path_is_read_again(self):
        """Una IA instalada después de iniciar la sesión de Windows se encuentra igual."""
        reg = mock.MagicMock()
        reg.QueryValueEx.side_effect = [(os.pathsep.join(("/nuevo", "/otro")), 2), OSError()]
        with mock.patch.dict("sys.modules", winreg=reg), mock.patch.object(system, "WINDOWS", True), \
                mock.patch.object(system, "FROZEN", False), mock.patch.dict(os.environ, {"PATH": "/viejo"}):
            system.prepare()
            path = os.environ["PATH"].split(os.pathsep)
        self.assertEqual(path[0], "/viejo")
        self.assertIn("/nuevo", path)
        self.assertIn("/otro", path)

    def test_scaled_screen(self):
        """En Mac la captura trae más píxeles que unidades tiene la pantalla."""
        f = Frame(0, b"", None, (100, 0), 2)
        self.assertEqual(f.at(150, 20), (100, 40))

    def test_unfinished(self):
        for t in ("Quiero que cambies el color y", "Mirá esto,", "Es que"):
            self.assertTrue(unfinished(t), t)
        for t in ("Abrí la agenda.", "", "Ya está."):
            self.assertFalse(unfinished(t), t)

    def test_pause_holds_next_sentence(self):
        """Si te pusiste a hablar entre dos frases, la siguiente no arranca hasta que se reanuda."""
        with mock.patch.object(audio.Speaker, "begin") as popen, mock.patch.object(audio.Speaker, "finish"):
            m = audio.Mouth(lambda on: None, lambda e: None)
            time.sleep(0.05)
            m.pause()
            m._pending = 1
            m._audio.put((m._gen, 22050, b"", "hola", []))
            time.sleep(0.15)
            popen.assert_not_called()
            m.resume()
            time.sleep(0.15)
            popen.assert_called_once()

    def test_pointer_on_own_window(self):
        e = Eyes(print)
        e.frames.append(frame(1, "navy"))
        e.trail.append((1, 500, 500))
        e.own_rect = (400, 400, 300, 300)
        self.assertEqual(len(e.look([("esto", 1)])[1]), 1)

    def test_split(self):
        s = SentenceSplitter()
        self.assertEqual(s.feed("Abrí **app.py**. Mirá"), ["Abrí app.py ."])
        self.assertEqual(s.feed(" esto:\n```py\nx = 1. \n``` Listo", final=True),
                         ["Mirá esto:", "Te dejé el código en pantalla.", "Listo"])



    def test_rioplatense(self):
        stt = mock.Mock()
        word = mock.Mock(word=" acá", start=0.45)
        seg = mock.Mock(text=" mirá acá", words=[word], no_speech_prob=0.02, avg_logprob=-0.25)
        stt.transcribe.return_value = ([seg], None)
        e = audio.Ears(*[mock.Mock() for _ in range(6)])
        e.stt = stt
        self.assertEqual(e._decode(1, np.ones(16000)), ("mirá acá", [("acá", 1.45)]))
        self.assertEqual(stt.transcribe.call_args.kwargs["language"], "es")
        self.assertEqual(stt.transcribe.call_args.kwargs["task"], "transcribe")
        self.assertEqual(e._decode(0, np.zeros(16000)), ("", []))
        self.assertFalse(is_noise("so, dejalo ahí"))
        self.assertFalse(is_echo("no quiero ese botón", "quiero ese botón"))

    def test_barge_in_and_turn_order(self):
        heard = mock.Mock()
        e = audio.Ears(heard, *[mock.Mock() for _ in range(5)])
        e.speaking = lambda: True
        e.open_mic = True
        self.assertFalse(e.silent(False, False))
        e.open_mic = False
        self.assertTrue(e.silent(False, False))
        e.headphones = True
        self.assertFalse(e.silent(False, False))
        e._said_now = ([], [])
        e._decode = mock.Mock(side_effect=[("mirá", [("mirá", 1)]), ("esto", [("esto", 2)])])
        e._job(1, None)
        e._job(2, None)
        e._job(None, None)
        heard.assert_called_once_with("mirá esto", [("mirá", 1), ("esto", 2)])

    def test_permission_ambiguous_or_sensitive(self):
        for text in ("Bueno, cancelalo", "Sí, pero esperá", "Si falla avisame", "See.", "Claro", "Sí, no sé"):
            self.assertIsNot(yes_or_no(text), True)
        for tool in ("Bash", "Write", "edit", "execute", "other"):
            w = mock.Mock(asks=[("1", tool, {})], asked_at=5, voice_gate=lambda t: t)
            for text in ("Sí", "Bueno, cancelalo", "Sí, quiero revisar antes de seguir con esto"):
                Window.on_heard(w, text, [(text, 10)])
            w.resolve.assert_not_called()
            w.submit.assert_not_called()
            Window.on_heard(w, "No", [("No", 10)])
            w.resolve.assert_called_once_with(False)

    def test_zone_never_includes_overview(self):
        e = Eyes(print)
        e.frames.append(frame(1, "blue"))
        e.trail.append((1, 200, 200))
        crop = e.region(10, 10, 100, 50)
        self.assertEqual(e.look([("esto", 1)], True, [crop])[1], [crop])
        self.assertIsNone(e.last_sent)
        e.enabled = False
        self.assertEqual(e.look([], True, [crop])[1], [])
        self.assertIsNone(e.region(10, 10, 100, 50))

    def test_only_acknowledged_frames_are_shared_within_session(self):
        e = Eyes(print)
        f = frame(1, "blue")
        e.remember(f)
        self.assertTrue(e.look([])[1])
        e.acknowledge(False)
        self.assertTrue(e.look([])[1])
        e.acknowledge(True)
        self.assertFalse(e.look([])[1])
        e.reset()
        self.assertFalse(e.frames)
        e.remember(f)
        self.assertTrue(e.look([])[1])

    def test_capture_budget_and_portal_release(self):
        e = Eyes(print)
        f = frame(1, "blue")
        with mock.patch("claude_live.vision.MAX_BYTES", len(f.jpeg) + f.thumb.nbytes):
            e.remember(f)
            e.remember(f)
        self.assertEqual(len(e.frames), 1)
        e.source = portal = mock.Mock()
        e.blind = True
        e.enabled = False
        e.enabled = False
        portal.stop.assert_called_once()
        self.assertEqual(e.retained, 0)

    def test_mute_discards_pending_transcription(self):
        heard = mock.Mock()
        e = audio.Ears(heard, *[mock.Mock() for _ in range(5)])
        e._said_now = (["sí"], [("sí", 1)])
        e.begin()
        e.muted = True
        e.muted = False
        e._job(None, None)
        heard.assert_not_called()
        self.assertFalse(e.recording)

    def test_stale_rpc_completion(self):
        from claude_live.engines import CodexBrain
        for cls, cli in ((AcpBrain, "agy"), (CodexBrain, "codex")):
            done = mock.Mock()
            b = cls(cli, mock.Mock(), done, *[mock.Mock() for _ in range(4)])
            b.rpc = rpc = mock.Mock()
            b.cfg = {"effort": "medium"}
            b.ready = True
            b.send([{"type": "text", "text": "hola"}])
            callback = rpc.cast.call_args.args[-1]
            b.stop()
            b.busy = True
            callback(None, "mensaje viejo")
            self.assertTrue(b.busy)
            done.assert_not_called()


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from claude_live import __main__ as ui
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.ui = ui
        cls.app = ui.QApplication.instance() or ui.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(ui.STYLE)

    def window(self, providers=("claude", "codex")):
        from types import SimpleNamespace
        ui = self.ui
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        for target, name, value in (
            (ui, "CONFIG", os.path.join(tmp, "cfg.json")),
            (ui, "installed", lambda: list(providers)),
            (ui, "Catalog", lambda root: mock.Mock(root=root)),
            (ui.accounts, "identity", lambda key: "demo@example.org"),
            (ui, "Mouth", lambda *args: mock.Mock()),
            (ui, "make_brain", lambda *args, root: mock.Mock(busy=False, cut=False, root=root)),
            (ui.Ears, "start", lambda _: None),
            (ui.Eyes, "start", lambda _: None),
            (ui.Window, "check_name", lambda _: None),
            (ui.Window, "pick_model", mock.Mock()),
        ):
            self.enterContext(mock.patch.object(target, name, value))
        w = Window(SimpleNamespace(dir=tmp, resume=None, mic=None, sink=None))
        w.pointer.stop()
        w.ears.vad = True
        w.show()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.hide)
        self.app.processEvents()
        return w

    def test_account_switch_is_a_clean_session(self):
        from claude_live import accounts

        w = self.window()
        old = w.brain
        w.log = [("vos", "privado")]
        w.entry.setText("borrador")
        w.context = [("anterior", "privado")]
        w.used = "32%"
        w.eyes.remember(frame(1, "blue"))
        key = "a" * 32
        w.accounts[key] = "other@example.org"
        w.switch_account(key)
        old.stop.assert_called_once()
        self.assertEqual(w.cfg["claude_account"], key)
        self.assertEqual(w.brain.root, accounts.profile(key))
        self.assertEqual(w.catalog.root, w.brain.root)
        self.assertIsNone(w.brain.start.call_args.args[2])
        self.assertFalse(w.log or w.context or w.used or w.eyes.frames or w.entry.text())
        w.dispatch(old, w.on_usage, (0.5,))
        self.assertFalse(w.used)
        self.assertIn("other@example.org", w.account_btn.text())

    def test_update_bar(self):
        """La búsqueda al abrir no molesta; una falla deja reintentar y nunca cierra la app."""
        w = self.window()
        w.close = mock.Mock()
        info = {"version": "9.9.9", "size": 1, "sha256": "0" * 64}
        w.on_update(None, "sin red", False)
        self.assertTrue(w.update_bar.isHidden())
        self.assertEqual(w.notice[0], "")
        w.on_update(None, None, True)
        self.assertEqual(w.notice[0], "Ya tenés la última versión.")
        w.on_update(info, None, False)
        self.assertFalse(w.update_bar.isHidden())
        self.assertIn("9.9.9", w.update_btn.text())
        with mock.patch.object(self.ui, "Job") as job, mock.patch.object(self.ui.update, "install") as install:
            w.update_btn.click()
            self.assertFalse(w.update_btn.isEnabled())
            w.bus.update.emit(42)
            self.assertIn("42 %", w.update_btn.text())
            w.on_downloaded(None, "La descarga llegó dañada.")
            install.assert_not_called()
            w.close.assert_not_called()
            self.assertTrue(w.update_btn.isEnabled())
            w.update_btn.click()
            self.assertEqual(job.call_count, 2)
            w.on_downloaded("nuevo.exe", None)
            install.assert_called_once_with("nuevo.exe")
            w.close.assert_called_once()

    def test_no_implicit_fallback(self):
        w = self.window(("codex",))
        w.brain.start.assert_not_called()
        self.assertTrue(w.ears.muted)
        self.assertFalse(w.eyes.enabled)
        self.assertFalse(w.submit("hola", []))
        w.brain.send.assert_not_called()

    def test_new_provider_has_no_history_or_regions(self):
        w = self.window()
        f = frame(1, "blue")
        w.eyes.remember(f)
        w.submit("privado", [])
        w.on_done(False)
        w.add_region((0, 0, 90, 50))
        self.assertTrue(w.regions)
        w.attach_session("vieja", "privado")
        old = w.brain
        w.cfg["models"]["codex"] = {"model": "demo", "name": "Demo", "effort": ""}
        w.switch_cli("codex")
        w.dispatch(old, w.on_delta, ("obsoleto",))
        self.assertFalse(w.reply or w.log or w.regions or w.context)
        self.assertFalse(w.eyes.enabled)
        w.boxes["screen"].setChecked(True)
        w.eyes.remember(f)
        w.submit("hola", [])
        blocks = w.brain.send.call_args.args[0]
        self.assertEqual([b["type"] for b in blocks], ["image", "text"])
        self.assertNotIn("privado", blocks[-1]["text"])
        w.add_region((0, 0, 90, 50))
        w.follow_session("claude", "otra", w.cfg["cwd"])
        w.submit("otra", [])
        self.assertEqual(w.brain.send.call_args.args[0], [{"type": "text", "text": "otra"}])

    def test_zone_and_compact_permissions(self):
        w = self.window()
        w.selecting = True
        self.assertFalse(w.submit("antes", []))
        w.brain.send.assert_not_called()
        w.eyes.remember(frame(1, "blue"))
        w.add_region((0, 0, 90, 50))
        w.boxes["screen"].setChecked(False)
        self.assertFalse(w.regions)
        w.on_permission("ask", "Bash", {"command": "echo prueba"})
        for width, height in ((390, 600), (940, 540), (390, 600)):
            w.resize(width, height)
            self.app.processEvents()
            self.assertEqual((w.width(), w.height()), (width, height))
            self.assertTrue(w.reject.isVisible())
            self.assertTrue(w.rect().contains(w.reject.mapTo(w, w.reject.rect().bottomRight())))
        w.reject.click()
        w.brain.answer.assert_called_once_with("ask", {"command": "echo prueba"}, False)

    def test_interrupted_context(self):
        w = self.window()
        w.submit("compará las columnas", [])
        w.brain.busy = True
        w.on_partial("y")
        w.on_heard("y sumá el total", [])
        blocks = w.brain.send.call_args.args[0]
        self.assertIn("compará las columnas", blocks[0]["text"])
        self.assertEqual(blocks[-1]["text"], "y sumá el total")
        w.restart()
        self.assertFalse(w.interrupted)

    def test_garabato_identity(self):
        from PySide6.QtGui import QIcon

        from claude_live.garabato import LOGOS, symbol

        w = self.window()
        w.refresh()
        self.assertTrue(symbol().isValid())
        self.assertTrue(symbol(w.bubble.color.name()).isValid())
        self.assertFalse(QIcon(str(LOGOS / "app.png")).pixmap(32, 32).isNull())
        self.assertFalse(w.indicator.pixmap().isNull())
        mic = w.boxes["mic"]

        def icon(state):
            return mic.icon().pixmap(20, 20, QIcon.Normal, state).toImage()

        green = icon(QIcon.On)
        self.assertNotEqual(green, icon(QIcon.Off))
        w.toggle_mode()
        self.assertNotEqual(green, icon(QIcon.On))
        self.assertTrue(mic.isChecked())

    def test_bubble_drag_modes_restore_and_minimize(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QToolButton

        w = self.window()
        bubble = w.bubble
        w.findChild(QToolButton, "win_bubble").click()
        self.assertFalse(w.isVisible())
        self.assertTrue(bubble.isVisible())
        self.assertGreater(bubble.color.green(), bubble.color.blue())
        center = bubble.rect().center()
        QTest.mousePress(bubble, Qt.LeftButton, pos=center)
        QTest.mouseMove(bubble, center + QPoint(0, 40))
        QTest.mouseRelease(bubble, Qt.LeftButton, pos=center)
        self.assertTrue(bubble.isVisible())
        self.assertIsNotNone(bubble.saved)
        w.toggle_mode()
        self.assertTrue(w.ears.manual)
        self.assertGreater(bubble.color.blue(), bubble.color.green())
        self.assertTrue(w.orb.manual)
        self.assertEqual(w.root.tint, bubble.color)
        self.assertTrue(w.main_btn.property("manual"))
        QTest.mouseClick(bubble, Qt.LeftButton, pos=center)
        self.assertTrue(w.isVisible())
        self.assertFalse(bubble.isVisible())
        w.findChild(QToolButton, "win_min").click()
        self.assertTrue(w.isMinimized())
        self.assertFalse(bubble.isVisible())

    def test_stable_voice_actions(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        w = self.window()
        w.refresh()
        mute = w.main_btn
        self.assertEqual(mute.focusPolicy(), Qt.TabFocus)
        QTest.mouseClick(mute, Qt.LeftButton)
        self.assertTrue(w.ears.muted)
        self.assertIsNot(w.main_btn, mute)
        self.assertEqual(mute.text(), self.ui.tr("Silenciar"))
        QTest.mouseClick(w.main_btn, Qt.LeftButton)
        self.assertIs(w.main_btn, mute)
        # A mitad de una frase, «Silenciar» sigue en el mismo lugar y silencia.
        self.assertFalse(w.side_btn.isEnabled())
        before = w.actions_stack.geometry()
        w.ears._live = True
        w.on_talking(True)
        self.app.processEvents()
        self.assertIs(w.main_btn, mute)
        self.assertEqual(w.actions_stack.geometry(), before)
        QTest.mouseClick(w.side_btn, Qt.LeftButton)
        self.assertIsNotNone(w.ears._end_at)
        self.assertFalse(w.ears.muted)
        QTest.mouseClick(mute, Qt.LeftButton)
        self.assertTrue(w.ears.muted)
        self.assertFalse(w.ears.engaged())
        w.on_talking(True)  # aviso atrasado del micrófono
        self.assertFalse(w.is_talking)
        self.assertEqual(w.caption.text(), self.ui.tr("Micrófono apagado"))
        w.mouth.say.assert_not_called()

    def test_bubble_shortcut_scope(self):
        w = self.window()
        keys = w.shortcuts
        with mock.patch.object(keys, "enable_global", return_value=True) as register:
            w.show_bubble()
            register.assert_called_once_with(mode_only=True)
            self.assertTrue(keys.temporary)
            w.restore_window()
            self.assertFalse(keys.temporary)
            self.assertFalse(w.global_keys.isChecked())
        with mock.patch.object(keys, "display", mock.Mock()) as existing:
            w.show_bubble()
            w.restore_window()
            existing.close.assert_not_called()

    def test_bubble_restores_for_permission(self):
        w = self.window()
        w.show_bubble()
        w.on_permission("ask", "Bash", {"command": "echo prueba"})
        self.assertTrue(w.reject.isVisible())
        self.assertFalse(w.bubble.isVisible())
        w.brain.answer.assert_not_called()
        self.assertNotIn("echo prueba", w.mouth.say.call_args.args[0])

    def test_voice_shortcuts(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        w = self.window()
        w.activateWindow()
        w.entry.setFocus()
        self.app.processEvents()

        def press(key, modifiers=Qt.AltModifier):
            QTest.keyClick(w.entry, key, modifiers)

        QTest.keyClick(w.entry, Qt.Key_M, Qt.ControlModifier | Qt.AltModifier)
        w.entry.clear()  # La combinación anterior queda libre para el editor.
        self.assertFalse(w.ears.muted)
        press(Qt.Key_M)
        self.assertTrue(w.ears.muted)
        press(Qt.Key_M)
        self.assertFalse(w.ears.muted)
        press(Qt.Key_M, Qt.AltModifier | Qt.ShiftModifier)
        self.assertFalse(w.ears.recording)
        press(Qt.Key_N)
        self.assertTrue(w.ears.manual)
        press(Qt.Key_M, Qt.AltModifier | Qt.ShiftModifier)
        self.assertTrue(w.ears.recording)
        press(Qt.Key_N)
        self.assertTrue(w.ears.manual)
        press(Qt.Key_M, Qt.AltModifier | Qt.ShiftModifier)
        self.assertIsNotNone(w.ears._end_at)
        press(Qt.Key_M)
        self.assertFalse(w.ears.recording)
        press(Qt.Key_N)
        self.assertFalse(w.ears.manual)
        self.assertEqual(w.entry.text(), "")

    @unittest.skipUnless(os.name == "nt", "registro de atajos de Windows")
    def test_windows_global_keys(self):
        import ctypes
        from PySide6.QtTest import QTest
        from claude_live import shortcuts

        heard, taken = mock.Mock(), mock.Mock()
        keys, other = shortcuts.WindowsKeys(), shortcuts.WindowsKeys()
        self.addCleanup(other.close)
        self.assertTrue(keys.add("M", heard))
        self.assertFalse(other.add("M", taken))
        press = ctypes.windll.user32.keybd_event
        for key, up in ((0x12, 0), (ord("M"), 0), (ord("M"), 2), (0x12, 2)):
            press(key, 0, up, 0)
        QTest.qWait(300)
        heard.assert_called_once_with()
        keys.close()
        self.assertTrue(other.add("M", taken))  # al cerrar queda libre

    def test_zone_is_one_shot(self):
        w = self.window()
        w.eyes.remember(frame(1, "blue"))
        w.add_region((0, 0, 90, 50))
        self.assertTrue(w.submit("acá", [("acá", 1)]))
        self.assertFalse(w.eyes.enabled)
        self.assertFalse(w.regions)
        w.submit("otra cosa", [])
        self.assertEqual(w.brain.send.call_args.args[0], [{"type": "text", "text": "otra cosa"}])

    def test_bounded_log(self):
        w = self.window()
        w.log = [("vos", str(i)) for i in range(200)]
        w.render()
        self.assertEqual(len(w.log), 80)


if __name__ == "__main__":
    unittest.main()
