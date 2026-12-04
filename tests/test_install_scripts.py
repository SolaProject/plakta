import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ShellScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.fake_bin = self.root / "bin"
        self.config = self.root / "config"
        self.cache = self.root / "cache"
        self.home.mkdir()
        self.fake_bin.mkdir()

        uv = self.fake_bin / "uv"
        uv.write_text(
            "\n".join(
                [
                    "#!/bin/sh",
                    'printf "%s\\n" "$*" >> "$HOME/uv-calls.log"',
                    'if [ "${1:-}" = "tool" ] && [ "${2:-}" = "install" ]; then',
                    '  mkdir -p "$HOME/.local/bin"',
                    "  printf '#!/bin/sh\\nexit 0\\n' > \"$HOME/.local/bin/plakta\"",
                    '  chmod +x "$HOME/.local/bin/plakta"',
                    "fi",
                    'if [ "${1:-}" = "tool" ] && [ "${2:-}" = "uninstall" ]; then',
                    '  rm -f "$HOME/.local/bin/plakta"',
                    "fi",
                    "exit 0",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        uv.chmod(0o755)

        self.env = os.environ.copy()
        self.env.update(
            {
                "HOME": str(self.home),
                "XDG_CONFIG_HOME": str(self.config),
                "XDG_CACHE_HOME": str(self.cache),
                "PATH": "{0}:/usr/bin:/bin".format(self.fake_bin),
                "PLAKTA_SHELL": "bash",
            }
        )

    def run_script(self, name, *args):
        return subprocess.run(
            ["sh", str(ROOT / name), *args],
            cwd=str(ROOT),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
        )

    def test_install_is_idempotent_and_keeps_existing_rc_content(self):
        bashrc = self.home / ".bashrc"
        bashrc.write_text("# user settings\nexport FOO=1\n", encoding="utf-8")

        first = self.run_script("install.sh")
        second = self.run_script("install.sh")

        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        content = bashrc.read_text(encoding="utf-8")
        self.assertEqual(content.count("# >>> plakta shell integration >>>"), 1)
        self.assertEqual(content.count("# <<< plakta shell integration <<<"), 1)
        self.assertIn("# user settings\nexport FOO=1\n", content)

    def test_path_detection_accepts_tilde_and_home_forms(self):
        original_path = self.env["PATH"]
        for entry in ("~/.local/bin", "$HOME/.local/bin"):
            with self.subTest(entry=entry):
                self.env["PATH"] = "{0}:{1}:/usr/bin:/bin".format(
                    self.fake_bin, entry
                )
                result = self.run_script("install.sh")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("is not in PATH", result.stderr)
        self.env["PATH"] = original_path

    def test_update_reinstalls_without_touching_rc_content(self):
        bashrc = self.home / ".bashrc"
        bashrc.write_text("# before update\nexport KEEP=1\n", encoding="utf-8")

        install = self.run_script("install.sh")
        self.assertEqual(install.returncode, 0, install.stderr)
        with bashrc.open("a", encoding="utf-8") as handle:
            handle.write("export ADDED_LATER=1\n")

        update = self.run_script("update.sh")
        self.assertEqual(update.returncode, 0, update.stderr)
        content = bashrc.read_text(encoding="utf-8")
        self.assertIn("# before update\nexport KEEP=1\n", content)
        self.assertIn("export ADDED_LATER=1\n", content)
        self.assertEqual(content.count("# >>> plakta shell integration >>>"), 1)
        calls = (self.home / "uv-calls.log").read_text(encoding="utf-8")
        self.assertGreaterEqual(calls.count("tool install"), 2)

    def test_uninstall_removes_only_the_block_and_keeps_later_edits(self):
        bashrc = self.home / ".bashrc"
        bashrc.write_text("# original\nexport ORIGINAL=1\n", encoding="utf-8")

        install = self.run_script("install.sh")
        self.assertEqual(install.returncode, 0, install.stderr)
        with bashrc.open("a", encoding="utf-8") as handle:
            handle.write("# added after install\nexport AFTER_INSTALL=1\n")

        uninstall = self.run_script("uninstall.sh")
        self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
        content = bashrc.read_text(encoding="utf-8")
        self.assertNotIn("# >>> plakta shell integration >>>", content)
        self.assertNotIn("# <<< plakta shell integration <<<", content)
        self.assertIn("# original\nexport ORIGINAL=1\n", content)
        self.assertIn("# added after install\nexport AFTER_INSTALL=1\n", content)
        self.assertTrue(list(self.home.glob(".bashrc.plakta-backup.*")))

    def test_uninstall_keeps_config_and_cache_by_default(self):
        install = self.run_script("install.sh")
        self.assertEqual(install.returncode, 0, install.stderr)
        config_dir = self.config / "plakta"
        cache_dir = self.cache / "plakta"
        self.assertTrue(config_dir.is_dir())
        self.assertTrue(cache_dir.is_dir())

        uninstall = self.run_script("uninstall.sh")
        self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
        self.assertTrue(config_dir.is_dir())
        self.assertTrue(cache_dir.is_dir())


if __name__ == "__main__":
    unittest.main()
