import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ShellIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = Path(self.tmp.name)
        fake = self.bin / "plakta"
        fake.write_text(
            "#!/bin/sh\nprintf 'line1\\nline2\\n'\n", encoding="utf-8"
        )
        fake.chmod(0o755)
        self.env = os.environ.copy()
        self.env["PATH"] = "{0}:/usr/bin:/bin".format(self.bin)

    def test_bash_widget_inserts_multiline_at_cursor(self):
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("bash is not available")
        script = "\n".join(
            [
                'source "{0}"'.format(ROOT / "shell" / "plakta.bash"),
                "READLINE_LINE='before after'",
                "READLINE_POINT=7",
                "_plakta_widget",
                "printf '<%s>|%s\\n' \"$READLINE_LINE\" \"$READLINE_POINT\"",
            ]
        )
        result = subprocess.run(
            [bash, "-c", script],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout, "<before line1\nline2after>|18\n"
        )

    def test_zsh_widget_inserts_multiline_at_cursor(self):
        zsh = shutil.which("zsh")
        if zsh is None:
            self.skipTest("zsh is not available")
        script = "\n".join(
            [
                'source "{0}"'.format(ROOT / "shell" / "plakta.zsh"),
                "LBUFFER='before '",
                "RBUFFER=' after'",
                "plakta-insert",
                "printf '<%s>|<%s>\\n' \"$LBUFFER\" \"$RBUFFER\"",
            ]
        )
        result = subprocess.run(
            [zsh, "-c", script],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout, "<before line1\nline2>|< after>\n"
        )


if __name__ == "__main__":
    unittest.main()
