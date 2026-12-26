import unittest

from claude_live import wake


class VoiceWords(unittest.TestCase):
    def setUp(self):
        self.es, self.en = wake.words("es"), wake.words("en")

    def test_wake_strips_phrase(self):
        self.assertEqual(wake.lead("Oye, OrbWisp, abrí la carpeta web", self.es["wake"]), "abrí la carpeta web")
        self.assertEqual(wake.lead("Hey Orb Wisp what time is it?", self.en["wake"]), "what time is it?")
        self.assertEqual(wake.lead("oye orbuisp", self.es["wake"]), "")

    def test_wake_needs_the_name(self):
        self.assertIsNone(wake.lead("abrí la carpeta web", self.es["wake"]))
        self.assertIsNone(wake.lead("el orbe de cristal", self.es["wake"]))
        self.assertIsNone(wake.lead("what an orbit", self.en["wake"]))

    def test_pause_and_resume(self):
        self.assertTrue(wake.command("Pausá la escucha.", self.es["pause"]))
        self.assertTrue(wake.command("pausa la escucha por favor", self.es["pause"]))
        self.assertTrue(wake.command("Stop listening", self.en["pause"]))
        self.assertTrue(wake.command("OrbWisp, despertate", self.es["resume"]))
        self.assertTrue(wake.command("orb wisp wake up", self.en["resume"]))
        self.assertTrue(wake.command("Volvé a escuchar", self.es["resume"]))

    def test_long_sentences_are_not_commands(self):
        self.assertFalse(wake.command("pausá la escucha del video que estoy viendo ahora mismo", self.es["pause"]))
        self.assertFalse(wake.command("hoy vamos a hablar de música", self.es["pause"]))
        self.assertFalse(wake.command("hoy vamos a hablar de música", self.es["resume"]))

    def test_custom_phrases_and_fallback(self):
        mine = wake.words("es", {"wake": ["jarvis"], "pause": ["silencio total"]})
        self.assertEqual(wake.lead("Jarvis, hola", mine["wake"]), "hola")
        self.assertTrue(wake.command("silencio total", mine["pause"]))
        self.assertEqual(wake.words("ja")["wake"], wake.PHRASES["en"]["wake"])


if __name__ == "__main__":
    unittest.main()


class Gate(unittest.TestCase):
    """El filtro de la ventana, sin armar la interfaz."""

    def window(self, **cfg):
        import time
        from unittest import mock

        from claude_live.__main__ import Window

        w = mock.Mock(vpause=False, asks=[], awake_until=0.0, is_speaking=False,
                      voice_words=wake.words("es"), brain=mock.Mock(busy=False))
        w.cfg = {"manual": False, "voice_pause": True, "voice_wake": False, **cfg}
        w.is_awake = lambda: Window.is_awake(w)
        w.set_pause = lambda on: setattr(w, "vpause", on)
        w.time = time
        return w, Window.voice_gate

    def test_pause_then_resume(self):
        w, gate = self.window()
        self.assertEqual(gate(w, "hola, ¿cómo estás?"), "hola, ¿cómo estás?")
        self.assertIsNone(gate(w, "Pausá la escucha"))
        self.assertTrue(w.vpause)
        self.assertIsNone(gate(w, "un video cualquiera que habla de cosas"))
        self.assertTrue(w.vpause)
        self.assertIsNone(gate(w, "OrbWisp, despertate"))
        self.assertFalse(w.vpause)

    def test_wake_word_gates_automatic_mode(self):
        w, gate = self.window(voice_wake=True)
        self.assertIsNone(gate(w, "abrí la carpeta web"))
        self.assertEqual(gate(w, "oye OrbWisp, abrí la carpeta web"), "abrí la carpeta web")
        self.assertEqual(gate(w, "y ahora la de promo"), "y ahora la de promo")  # charla en curso

    def test_manual_mode_ignores_words(self):
        w, gate = self.window(voice_wake=True, manual=True)
        self.assertEqual(gate(w, "pausá la escucha"), "pausá la escucha")


class Brand(unittest.TestCase):
    def test_lost_greeting(self):
        es = wake.words("es")["wake"]
        self.assertEqual(wake.call("Pallero, OrbWisp, abrí la carpeta.", es), "abrí la carpeta.")
        self.assertEqual(wake.call("¡Hala, OrbWisp!", es), "")
        self.assertIsNone(wake.call("abrí la carpeta de OrbWisp que está en la web", es))
        self.assertEqual(wake.call("jarvis hola", wake.words("es", {"wake": ["jarvis"]})["wake"]), "hola")
