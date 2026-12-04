import unittest
from pathlib import Path

from plakta import parse_markdown_documents

ROOT = Path(__file__).resolve().parent.parent

ENGLISH_CATEGORIES = [
    "Disk Space",
    "File Sync",
    "HTTP Requests",
    "System I/O and Network Traffic",
    "Disk Device Management",
    "Ports and Processes",
    "Background Tasks and Persistent Sessions",
    "SSH Key Management",
]

CHINESE_CATEGORIES = [
    "磁盘空间管理",
    "文件同步",
    "HTTP 请求",
    "系统 I/O 与网络流量",
    "磁盘设备管理",
    "端口与进程",
    "后台任务与持久会话",
    "SSH 密钥管理",
]


class ExampleContentTests(unittest.TestCase):
    def _load(self, name):
        path = ROOT / name
        return parse_markdown_documents(
            [(path.stem, path.read_text(encoding="utf-8"))],
            [str(path.resolve())],
        )

    def test_english_example_has_the_eight_planned_categories(self):
        root = self._load("plakta.example.md")
        self.assertEqual(
            [node.title for node in root.children[0].children],
            ENGLISH_CATEGORIES,
        )

    def test_chinese_example_matches_the_english_structure(self):
        root = self._load("plakta.example-zh-CN.md")
        self.assertEqual(
            [node.title for node in root.children[0].children],
            CHINESE_CATEGORIES,
        )

    def test_example_uses_both_command_syntaxes_for_real_tasks(self):
        root = self._load("plakta.example.md")
        entries = [node for node in root.walk() if node.kind == "entry"]
        blocks = [node for node in entries if node.command_block]
        commands = [node.command for node in entries if node.command]
        self.assertEqual(len(blocks), 2)
        self.assertTrue(blocks[0].command.startswith("rsync -ah --info=progress2"))
        self.assertTrue(blocks[1].command.startswith("curl -sS -o /dev/null"))
        self.assertIn("lsof -nP -i :8080", commands)
        self.assertIn("tmux new -s mytask", commands)
        self.assertIn("ssh-keygen -t ed25519", commands)


if __name__ == "__main__":
    unittest.main()
