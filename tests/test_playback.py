"""Regresión de audio sin acceder al micrófono, los parlantes ni una cuenta de IA."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from claude_live import audio
from claude_live.brain import Brain
from claude_live.sound import resample


class Playback(unittest.TestCase):
    def test_delayed_echo_and_double_talk(self):
        rng = np.random.default_rng(42)
        ref = rng.normal(0, 0.1, audio.RATE).astype(np.float32)
        echo = ref[4000:4512] * 0.15
        at = 4512 / audio.RATE + 0.15
        self.assertTrue(audio.playback_echo(echo, at, (0, ref)))
        self.assertFalse(audio.playback_echo(echo, at + 2, (0, ref)))
        self.assertFalse(audio.playback_echo(echo + rng.normal(0, 0.1, 512).astype(np.float32), at, (0, ref)))
        self.assertFalse(audio.playback_echo(np.zeros(512), at, (0, ref)))

    def test_tool_events_and_inline_commands(self):
        splitter = audio.SentenceSplitter()
        said = []
        brain = Brain(lambda text: said.extend(splitter.feed(text)), Mock(),
                      lambda *_: said.extend(splitter.feed("", final=True)), Mock(), Mock(), Mock())
        tool = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "git status --short"}}]}}
        brain._event(tool)
        self.assertEqual(said, [])
        for text in ("Voy a ejecutar `git status; ", "git diff --stat`. "):
            brain._event({"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": text}}})
        brain._event(tool)
        self.assertEqual(len(said), 1)
        self.assertIn("Voy a ejecutar", said[0])
        self.assertNotIn("git", said[0])

    def test_echo_does_not_join_a_later_instruction(self):
        heard = Mock()
        ears = audio.Ears(heard, Mock(), Mock(), Mock(), Mock(), Mock())
        ears._said_now = ([], [])
        ears.said = Mock(side_effect=["Voy a revisar los archivos."] + [""] * 4)
        ears._decode = Mock(side_effect=[("Voy a revisar los archivos.", []), ("Esperá un momento", [])])
        ears._job(1, None)
        ears._job(2, None)
        ears._job(None, None)
        heard.assert_called_once_with("Esperá un momento", [])

    def test_text_reference_survives_decode_delay(self):
        mouth = audio.Mouth(Mock(), Mock())
        mouth.recent.append("Voy a revisar los archivos.")
        mouth._until = 100
        with patch.object(audio.time, "monotonic", return_value=101):
            self.assertFalse(mouth.speaking())
            self.assertTrue(audio.is_echo("Voy a revisar los archivos", mouth.recent_text()))
        with patch.object(audio.time, "monotonic", return_value=110):
            self.assertFalse(mouth.recent_text())


@unittest.skipUnless(os.getenv("ORBWISP_AUDIO_TEST") == "1", "requiere Daniela, Silero y Whisper locales")
class LocalAudio(unittest.TestCase):
    def test_auto(self):
        voice = audio.Voices()
        events = []
        ears = audio.Ears(lambda text, _: events.append(("turn", text)),
                          lambda text: events.append(("partial", text)), Mock(), Mock(),
                          lambda: events.append(("pause", "")), self.fail)
        ears._load()
        ears.open_mic = True
        ears.mic = Mock()
        ears._put = lambda job: ears._job(*job)  # decodificación síncrona con reloj virtual

        def synth(text):
            x, rate = voice.speak("daniela", text, 1.08)
            pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
            return resample(pcm, rate, audio.RATE).astype(np.float32) / 32768

        reply = "Voy a revisar los archivos del proyecto."
        ref = synth(reply)
        user = synth("Esperá un momento, quiero preguntarte otra cosa.")
        echo = ref * 0.15
        mixed = user.copy()
        n = min(len(user), len(echo))
        mixed[:n] += echo[:n]
        for name, samples in (("echo", echo), ("user", user), ("double talk", mixed)):
            with self.subTest(name=name):
                events.clear()
                ears._said_now = ([], [])
                buffer = np.r_[np.zeros(6400), samples, np.zeros(64000)]
                pcm = (np.clip(buffer, -1, 1) * 32767).astype(np.int16)
                offset = 0

                def read(count):
                    nonlocal offset
                    offset += count
                    return pcm[offset - count:offset]

                ears.mic.read = read
                ears.reference = lambda: (0.25, ref)
                ears.speaking = lambda: offset / audio.RATE < 0.50 + len(ref) / audio.RATE
                ears.said = lambda: reply if ears.speaking() else ""
                clock = SimpleNamespace(monotonic=lambda: offset / audio.RATE)
                with patch.object(audio, "time", clock), patch.object(audio, "now0", clock.monotonic):
                    ears._listen()
                if name == "echo":
                    self.assertEqual(events, [])
                else:
                    self.assertEqual([kind for kind, _ in events], ["pause", "partial", "turn"])
                    self.assertTrue(events[-1][1])
