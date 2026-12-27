import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from claude_live import accounts, engines
from claude_live.brain import clean_env


class Profiles(unittest.TestCase):
    def test_profile_environment(self):
        with patch.dict(os.environ, CLAUDE_CONFIG_DIR="original", ANTHROPIC_API_KEY="ignored"):
            env = clean_env(accounts.profile("a" * 32))
            self.assertNotIn("ANTHROPIC_API_KEY", env)
            self.assertNotEqual(env["CLAUDE_CONFIG_DIR"], "original")
            self.assertEqual(os.environ["CLAUDE_CONFIG_DIR"], "original")
            with self.assertRaises(ValueError):
                accounts.profile("../outside")

    def test_default_folder_is_left_to_claude(self):
        """Nombrar ~/.claude hace que Claude Code ignore ~/.claude.json y muestre modelos sin versión."""
        with patch.dict(os.environ, CLAUDE_CONFIG_DIR="original"):
            self.assertNotIn("CLAUDE_CONFIG_DIR", clean_env(accounts.profile("home")))
            self.assertEqual(clean_env()["CLAUDE_CONFIG_DIR"], "original")

    def test_status(self):
        with patch.object(accounts, "program", return_value=["claude"]), patch.object(accounts.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = '{"loggedIn":true,"email":"test@example.org"}'
            key = "a" * 32
            self.assertEqual(accounts.identity(key), "test@example.org")
            self.assertEqual(run.call_args.kwargs["env"]["CLAUDE_CONFIG_DIR"], accounts.profile(key))
            run.return_value.returncode = 1
            self.assertFalse(accounts.identity(key))

    def test_history_and_cache_isolation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
            for name in (".claude", "other"):
                folder = Path(tmp, name, "projects", "project")
                folder.mkdir(parents=True)
                (folder / "chat.jsonl").write_text(json.dumps({"type": "user", "message": {"content": name}}))
            other = str(Path(tmp, "other"))
            self.assertNotEqual(engines.Catalog(other).PATH, engines.Catalog(accounts.profile("home")).PATH)
            self.assertEqual([r["title"] for r in engines.claude_sessions(root=other)], ["other"])

    def test_add_then_select(self):
        import sys

        from PySide6.QtCore import QDeadlineTimer
        from PySide6.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp, patch.object(accounts, "DATA", tmp):
            script = Path(tmp, "fake.py")
            script.write_text("""import os, sys, json
from pathlib import Path
flag = Path(os.environ['CLAUDE_CONFIG_DIR']) / 'signed-in'
if sys.argv[1:] == ['auth','login','--claudeai']:
    flag.touch()
elif sys.argv[1:] == ['auth','status','--json']:
    print(json.dumps({'loggedIn':flag.exists(),'email':'other@example.org'}))
else:
    sys.exit(1)
""")
            with patch.object(accounts, "program", return_value=[sys.executable, str(script)]):
                dialog = accounts.Accounts(None, "", {"": "first@example.org"})
                self.addCleanup(dialog.close)
                dialog.show()
                dialog.add.click()
                deadline = QDeadlineTimer(5000)
                while not dialog.combo.isEnabled() and not deadline.hasExpired():
                    app.processEvents()
                self.assertEqual(dialog.combo.currentText(), "other@example.org")
                self.assertTrue(dialog.isVisible())
                dialog.use.click()
                while dialog.isVisible() and not deadline.hasExpired():
                    app.processEvents()
                self.assertEqual(dialog.result(), dialog.DialogCode.Accepted)
                self.assertEqual(dialog.names[dialog.key], "other@example.org")
