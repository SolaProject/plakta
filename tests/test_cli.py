import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import plakta as cli
import plakta as state
from plakta import build_content_lines, parse_markdown

SAMPLE = """## A

### S

- 可插入：`echo one` <!-- cmd -->
"""


class MainOutputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(
            os.environ,
            {
                "XDG_CACHE_HOME": self.tmp.name,
                "PLAKTA_FILES": "",
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def test_selected_command_writes_only_command_to_stdout(self):
        md = Path(__file__).resolve().parent.parent / "plakta.example.md"
        out, err = io.StringIO(), io.StringIO()
        with patch("plakta.run", return_value="docker ps"):
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(["--md", str(md), "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "docker ps\n")
        self.assertEqual(err.getvalue(), "")

    def test_no_selection_writes_nothing(self):
        md = Path(__file__).resolve().parent.parent / "plakta.example.md"
        out, err = io.StringIO(), io.StringIO()
        with patch("plakta.run", return_value=None):
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(["--md", str(md), "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "")

    def test_multiline_command_is_written_as_one_stdout_payload(self):
        md = Path(__file__).resolve().parent.parent / "plakta.example.md"
        out = io.StringIO()
        with patch("plakta.run", return_value="echo one\necho two"):
            with redirect_stdout(out):
                code = cli.main(["--md", str(md), "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "echo one\necho two\n")

    def test_main_prunes_state_of_exited_shells(self):
        md = Path(__file__).resolve().parent.parent / "plakta.example.md"
        cache = Path(self.tmp.name) / "plakta" / "sessions"
        dead = cache / "state-11111.json"
        dead.parent.mkdir(parents=True, exist_ok=True)
        dead.write_text("{}", encoding="utf-8")
        with patch("plakta._pid_alive", side_effect=lambda pid: pid != 11111):
            with patch("plakta.run", return_value=None):
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    code = cli.main(["--md", str(md), "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertFalse(dead.exists())

    def test_reset_deletes_session_state(self):
        path = state.state_path("123")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["--reset", "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertFalse(path.exists())
        self.assertIn("Reset", out.getvalue())


class DocumentSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = patch.dict(
            os.environ,
            {
                "XDG_CACHE_HOME": str(self.root / "cache"),
                "PLAKTA_FILES": "",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        previous = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)

    def _write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _run_main(self, argv=None):
        roots = []
        with patch("plakta.run", side_effect=lambda **kwargs: roots.append(kwargs["root"])):
            code = cli.main(argv or ["--shell-pid", "123"])
        return code, roots

    def test_default_loads_example_document(self):
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        self.assertEqual([child.title for child in roots[0].children], ["Plakta Example Manual"])
        commands = [node.command for node in roots[0].walk() if node.command]
        self.assertIn("du -h --max-depth=1 .", commands)

    def test_empty_env_falls_back_to_example_document(self):
        os.environ["PLAKTA_FILES"] = ""
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        self.assertEqual([child.title for child in roots[0].children], ["Plakta Example Manual"])

    def test_project_file_is_used_when_env_is_empty(self):
        path = self._write(
            "plakta.md",
            "# Project Manual\n\n## Build\n\n- 构建：`make build` <!-- cmd -->\n",
        )
        os.environ["PLAKTA_FILES"] = ""
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        root = roots[0]
        self.assertEqual([child.title for child in root.children], ["Project Manual"])
        self.assertEqual(
            root.children[0].source_path, str(path.expanduser().resolve())
        )
        commands = [node.command for node in root.walk() if node.command]
        self.assertEqual(commands, ["make build"])

    def test_env_files_and_project_file_are_appended_in_order(self):
        global_file = self._write(
            "global.md",
            "# Global\n\n## Docker\n\n- 容器：`docker ps` <!-- cmd -->\n",
        )
        project_file = self._write(
            "plakta.md",
            "# Project\n\n## Test\n\n- 测试：`make test` <!-- cmd -->\n",
        )
        os.environ["PLAKTA_FILES"] = str(global_file)
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        root = roots[0]
        self.assertEqual([child.title for child in root.children], ["Global", "Project"])
        self.assertEqual(
            [child.source_path for child in root.children],
            [
                str(global_file.expanduser().resolve()),
                str(project_file.expanduser().resolve()),
            ],
        )

    def test_project_file_is_deduped_against_env_path(self):
        project_file = self._write(
            "plakta.md",
            "# Project\n\n## Test\n\n- 测试：`make test` <!-- cmd -->\n",
        )
        for spec in (
            "plakta.md",
            str(project_file),
            str(project_file.expanduser().resolve()),
        ):
            with self.subTest(spec=spec):
                os.environ["PLAKTA_FILES"] = spec
                code, roots = self._run_main()
                self.assertEqual(code, 0)
                self.assertEqual(
                    [child.title for child in roots[0].children],
                    ["Project"],
                )

    def test_unreadable_project_file_reports_error(self):
        (self.root / "plakta.md").mkdir()
        os.environ["PLAKTA_FILES"] = ""
        err = io.StringIO()
        roots = []
        with patch("plakta.run", side_effect=lambda **kwargs: roots.append(kwargs["root"])):
            with redirect_stderr(err):
                code = cli.main(["--shell-pid", "123"])
        self.assertEqual(code, 1)
        self.assertEqual(roots, [])
        self.assertIn("Could not read help file", err.getvalue())
        self.assertIn("plakta.md", err.getvalue())

    def test_parent_project_file_is_not_discovered(self):
        self._write(
            "plakta.md",
            "# Parent\n\n## Parent\n\n- 父级：`echo parent` <!-- cmd -->\n",
        )
        child = self.root / "child"
        child.mkdir()
        os.environ["PLAKTA_FILES"] = ""
        os.chdir(child)
        try:
            code, roots = self._run_main()
        finally:
            os.chdir(self.root)
        self.assertEqual(code, 0)
        self.assertEqual([child.title for child in roots[0].children], ["Plakta Example Manual"])

    def test_different_working_directories_discover_their_own_project_file(self):
        first = self.root / "first"
        second = self.root / "second"
        first.mkdir()
        second.mkdir()
        (first / "plakta.md").write_text(
            "# First Project\n\n## One\n\n- 一：`echo one` <!-- cmd -->\n",
            encoding="utf-8",
        )
        (second / "plakta.md").write_text(
            "# Second Project\n\n## Two\n\n- 二：`echo two` <!-- cmd -->\n",
            encoding="utf-8",
        )
        os.environ["PLAKTA_FILES"] = ""
        for directory, title in (
            (first, "First Project"),
            (second, "Second Project"),
        ):
            with self.subTest(directory=directory):
                os.chdir(directory)
                try:
                    code, roots = self._run_main()
                finally:
                    os.chdir(self.root)
                self.assertEqual(code, 0)
                self.assertEqual(
                    [child.title for child in roots[0].children], [title]
                )

    def test_md_flag_bypasses_project_discovery(self):
        self._write(
            "plakta.md",
            "# Project\n\n## Project\n\n- 项目：`echo project` <!-- cmd -->\n",
        )
        explicit = self._write(
            "explicit.md",
            "# Explicit\n\n## Explicit\n\n- 明确：`echo explicit` <!-- cmd -->\n",
        )
        os.environ["PLAKTA_FILES"] = ""
        code, roots = self._run_main(
            ["--md", str(explicit), "--shell-pid", "123"]
        )
        self.assertEqual(code, 0)
        self.assertEqual([child.title for child in roots[0].children], ["Explicit"])

    def test_env_error_is_not_bypassed_by_project_file(self):
        self._write(
            "plakta.md",
            "# Project\n\n## Test\n\n- 测试：`make test` <!-- cmd -->\n",
        )
        missing = self.root / "missing.md"
        os.environ["PLAKTA_FILES"] = str(missing)
        err = io.StringIO()
        roots = []
        with patch("plakta.run", side_effect=lambda **kwargs: roots.append(kwargs["root"])):
            with redirect_stderr(err):
                code = cli.main(["--shell-pid", "123"])
        self.assertEqual(code, 1)
        self.assertEqual(roots, [])
        self.assertIn("Could not read help file", err.getvalue())
        self.assertIn(str(missing), err.getvalue())

    def test_single_file_uses_first_h1_as_top_level(self):
        path = self._write(
            "server.md",
            "# 服务器维护\n\n## Docker\n\n- 查看容器：`docker ps` <!-- cmd -->\n",
        )
        os.environ["PLAKTA_FILES"] = str(path)
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        root = roots[0]
        self.assertEqual([child.title for child in root.children], ["服务器维护"])
        self.assertEqual(
            root.children[0].source_path, str(path.expanduser().resolve())
        )
        self.assertEqual(root.children[0].children[0].title, "Docker")
        self.assertEqual(root.children[0].children[0].children[0].command, "docker ps")

    def test_file_without_h1_uses_filename(self):
        path = self._write(
            "mac.md",
            "## macOS\n\n### Homebrew\n\n- 更新：`brew update` <!-- cmd -->\n",
        )
        os.environ["PLAKTA_FILES"] = str(path)
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        self.assertEqual([child.title for child in roots[0].children], ["mac"])

    def test_multiple_files_form_independent_top_level_categories(self):
        first = self._write(
            "server.md",
            "# 服务器维护\n\n## Docker\n\n- 查看容器：`docker ps` <!-- cmd -->\n",
        )
        second = self._write(
            "mac.md",
            "# macOS\n\n## Homebrew\n\n- 更新：`brew update` <!-- cmd -->\n",
        )
        os.environ["PLAKTA_FILES"] = "{0}:{1}".format(first, second)
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        root = roots[0]
        self.assertEqual([child.title for child in root.children], ["服务器维护", "macOS"])
        self.assertEqual(root.children[0].children[0].title, "Docker")
        self.assertEqual(root.children[1].children[0].title, "Homebrew")

    def test_same_titles_in_different_files_are_not_merged(self):
        first = self._write(
            "one.md", "# 共享\n\n## 分类\n\n- 一：`echo one` <!-- cmd -->\n"
        )
        second = self._write(
            "two.md", "# 共享\n\n## 分类\n\n- 二：`echo two` <!-- cmd -->\n"
        )
        os.environ["PLAKTA_FILES"] = "{0}:{1}".format(first, second)
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        root = roots[0]
        self.assertEqual([child.title for child in root.children], ["共享", "共享"])
        self.assertIsNot(root.children[0], root.children[1])
        self.assertEqual(len(root.children[0].children), 1)
        self.assertEqual(len(root.children[1].children), 1)

    def test_wrapper_content_keeps_commands_bound_to_source_entries(self):
        path = self._write(
            "server.md",
            "\n\n# 服务器维护\n\n## Docker\n\n- 一：`echo one` <!-- cmd -->\n"
            "- 二：`echo two` <!-- cmd -->\n",
        )
        os.environ["PLAKTA_FILES"] = str(path)
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        wrapper = roots[0].children[0]
        rendered = [line.command_id for line in build_content_lines(wrapper, 80)]
        expected = [node.id for node in wrapper.walk() if node.command]
        self.assertEqual([item for item in rendered if item], expected)

    def test_relative_paths_resolve_from_working_directory(self):
        self._write("docs/server.md", "# 相对路径\n\n## 分类\n\n- 命令：`echo ok` <!-- cmd -->\n")
        previous = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)
        os.environ["PLAKTA_FILES"] = "docs/server.md"
        code, roots = self._run_main()
        self.assertEqual(code, 0)
        self.assertEqual([child.title for child in roots[0].children], ["相对路径"])

    def test_main_loads_runtime_config_and_passes_it_to_tui(self):
        config_path = self.root / "config" / "plakta" / "config.toml"
        config_path.parent.mkdir(parents=True)
        config_path.write_text(
            '[style.preview]\nbullet = "*"\n[keys]\nedit = "x"\n',
            encoding="utf-8",
        )
        os.environ["XDG_CONFIG_HOME"] = str(self.root / "config")
        captured = {}
        with patch("plakta.run", side_effect=lambda **kwargs: captured.update(kwargs)):
            code = cli.main(["--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertEqual(captured["config"].style.preview.bullet, "*")
        self.assertEqual(captured["config"].keys.key("edit"), "x")

    def test_main_provides_a_reload_callback_for_the_editor(self):
        path = self._write(
            "doc.md", "# Old\n\n## Cat\n\n- c: `echo old` <!-- cmd -->\n"
        )
        os.environ["PLAKTA_FILES"] = str(path)
        captured = {}
        with patch("plakta.run", side_effect=lambda **kwargs: captured.update(kwargs)):
            code = cli.main(["--shell-pid", "123"])
        self.assertEqual(code, 0)
        path.write_text(
            "# New\n\n## Cat\n\n- c: `echo new` <!-- cmd -->\n",
            encoding="utf-8",
        )
        new_root, _new_hash = captured["reload_documents"]()
        self.assertEqual([child.title for child in new_root.children], ["New"])
        commands = [node.command for node in new_root.walk() if node.command]
        self.assertEqual(commands, ["echo new"])

    def test_missing_file_reports_error_without_fallback(self):
        missing = self.root / "missing.md"
        os.environ["PLAKTA_FILES"] = str(missing)
        err = io.StringIO()
        roots = []
        with patch("plakta.run", side_effect=lambda **kwargs: roots.append(kwargs["root"])):
            with redirect_stderr(err):
                code = cli.main(["--shell-pid", "123"])
        self.assertEqual(code, 1)
        self.assertEqual(roots, [])
        self.assertIn("Could not read help file", err.getvalue())
        self.assertIn(str(missing), err.getvalue())


class TreeCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(
            os.environ,
            {
                "XDG_CACHE_HOME": self.tmp.name,
                "PLAKTA_FILES": "",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.root = parse_markdown(SAMPLE)

    def test_cache_round_trip_preserves_tree(self):
        cli._save_cached_tree("hash", self.root)
        loaded = cli._load_cached_tree("hash")
        self.assertIsNotNone(loaded)
        self.assertEqual(
            [n.id for n in loaded.walk()],
            [n.id for n in self.root.walk()],
        )
        entry = [n for n in loaded.walk() if n.command][0]
        self.assertEqual(entry.command, "echo one")
        self.assertEqual(entry.parent.kind, "section")

    def test_corrupt_cache_is_ignored(self):
        path = cli._tree_cache_path("hash")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not a pickle")
        self.assertIsNone(cli._load_cached_tree("hash"))

    def test_load_tree_parses_only_once(self):
        calls = []
        real_parse = parse_markdown

        def counting_parse(text):
            calls.append(text)
            return real_parse(text)

        text = SAMPLE
        with patch("plakta.parse_markdown", side_effect=counting_parse):
            first = cli._load_tree(Path("plakta.example.md"), text, "hash")
            second = cli._load_tree(Path("plakta.example.md"), text, "hash")
        self.assertEqual(len(calls), 1)
        self.assertEqual([n.id for n in first.walk()], [n.id for n in second.walk()])


if __name__ == "__main__":
    unittest.main()
