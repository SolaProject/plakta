import unittest
from types import SimpleNamespace
from unittest.mock import patch

from server_help import cli


class FzfWrapperTests(unittest.TestCase):
    def _run(self, stdout, returncode=0, expect_keys=None):
        completed = SimpleNamespace(returncode=returncode, stdout=stdout)
        with patch("server_help.cli.shutil.which", return_value="/usr/bin/fzf"):
            with patch("server_help.cli.subprocess.run", return_value=completed) as run:
                result = cli._fzf(
                    ["n1\tone", "n2\ttwo"],
                    header="h",
                    prompt="p",
                    start_index=1,
                    expect_keys=expect_keys,
                )
        return result, run.call_args[0][0]

    def test_expect_output_parses_key_and_selection(self):
        result, args = self._run("right\nn2\ttwo\n", expect_keys=["right", "left"])
        self.assertEqual(result, ("right", "n2\ttwo"))
        self.assertIn("--expect=right,left", args)
        self.assertIn("--bind=start:pos(2)", args)
        self.assertIn("--sync", args)

    def test_enter_output_has_empty_key(self):
        result, _args = self._run("\nn1\tone\n", expect_keys=["right"])
        self.assertEqual(result, ("", "n1\tone"))

    def test_search_output_without_expect(self):
        result, args = self._run("n1\tone\n", expect_keys=None)
        self.assertEqual(result, (None, "n1\tone"))
        self.assertFalse(any(arg.startswith("--expect=") for arg in args))

    def test_cancel_returns_none(self):
        result, _args = self._run("", returncode=130)
        self.assertEqual(result, (None, None))

    def test_missing_fzf_raises(self):
        with patch("server_help.cli.shutil.which", return_value=None):
            with self.assertRaises(cli.FzfError):
                cli._fzf(["x"], header="h", prompt="p")


if __name__ == "__main__":
    unittest.main()
