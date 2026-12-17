"""Offline tests, using an explicitly supplied fastsh v1.5.0 executable."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install as setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "测试 配置"
        self.home.mkdir()
        self.cfg = self.home / "config.toml"
        self.rule = self.home / "AGENTS.md"
        self.cfg.write_bytes(b'# preserved\r\napproval_policy = "on-request"\r\nsandbox_mode = "workspace-write"\r\n')
        self.rule.write_bytes("我的偏好\r\n".encode("utf-8-sig"))
        self.exe = Path(os.environ["FASTSH_TEST_EXE"])

    def test_merge_and_restore(self):
        before = [p.read_bytes() for p in (self.cfg, self.rule)]
        setup.install(self.home, False, None)
        self.assertEqual(len(list(self.home.iterdir())), 2)
        setup.install(self.home, True, self.exe)
        obj = tomllib.loads(self.cfg.read_text("utf8"))
        self.assertEqual(obj["approval_policy"], "on-request")
        self.assertEqual(obj["sandbox_mode"], "workspace-write")
        self.assertTrue(self.rule.read_bytes().startswith(before[1]))
        self.assertEqual(setup.plan(self.home), {})
        setup.restore(self.home, next(self.home.glob("fastsh-backup-*")))
        self.assertEqual([p.read_bytes() for p in (self.cfg, self.rule)], before)
        self.assertFalse((self.home / setup.APP / "fastsh.exe").exists())

    def test_default_no_update_or_benchmark(self):
        with mock.patch("releases.latest", side_effect=AssertionError("update check")), \
             mock.patch("benchmark.measure", side_effect=AssertionError("benchmark")), \
             mock.patch("releases.powershell", return_value=Path(sys.executable)):
            setup.install(self.home, True, self.exe, with_ps=True)
        cfg = tomllib.loads(self.cfg.read_text("utf8"))
        self.assertNotIn("tools", cfg["mcp_servers"]["fastsh_io"])
        self.assertNotIn("approval_mode", self.cfg.read_text("utf8"))
        with self.cfg.open("ab") as f:
            f.write(b'[mcp_servers.fastsh_io.tools.read_files]\napproval_mode="writes"\n')
        self.assertNotIn(self.cfg, setup.plan(self.home, Path(sys.executable)))

    def test_release_selection(self):
        repo = setup.releases.FAST
        _, name, digest, _ = setup.releases.pinned(repo)
        meta = dict(tag_name="v1.6.0", draft=False, prerelease=False,
                    assets=[dict(name=name, digest="sha256:" + "a" * 64)])
        with mock.patch("releases.download", return_value=json.dumps(meta).encode()):
            self.assertEqual(setup.releases.latest(repo)[0], "1.6.0")
        meta["prerelease"] = True
        with mock.patch("releases.download", return_value=json.dumps(meta).encode()):
            with self.assertRaises(ValueError):
                setup.releases.latest(repo)

    def test_conflicts(self):
        self.cfg.write_bytes(b'[mcp_servers.fastsh_io]\ncommand = "other"\n')
        with self.assertRaisesRegex(ValueError, "Existing fastsh_io"):
            setup.plan(self.home)
        self.cfg.write_bytes(b"")
        override = self.home / "AGENTS.override.md"
        override.write_bytes(b"local override")
        self.assertIn(override, setup.plan(self.home))
        self.assertNotIn(self.rule, setup.plan(self.home))
        override.write_bytes(b"custom fastsh_io")
        with self.assertRaises(ValueError):
            setup.plan(self.home)
        with self.assertRaises(ValueError):
            setup.binary(override)

    def test_refuse_stale_restore(self):
        setup.install(self.home, True, self.exe)
        self.rule.write_bytes(b"later changes")
        with self.assertRaisesRegex(ValueError, "Edited since install"):
            setup.restore(self.home, next(self.home.glob("fastsh-backup-*")))
        self.assertEqual(self.rule.read_bytes(), b"later changes")

    def test_worker(self):
        setup.install(self.home, True, self.exe)
        root = self.home.parent / "测试 项目"
        root.mkdir()
        content = "你好\r\nHELLO\n".encode()
        (root / "中文 文件.txt").write_bytes(content)
        script = self.home / setup.APP / "fastsh_io.py"
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(script)]
        def call(extra, events):
            data = b"".join((json.dumps(x) + "\n").encode() for x in events)
            out = subprocess.run(cmd + extra, cwd=root, input=data, capture_output=True,
                                 timeout=30, check=True)
            return [json.loads(x)["result"] for x in out.stdout.splitlines()]
        listed, denied = call([], [dict(id=1, method="tools/list"),
                                   dict(id=2, method="tools/call", params={"name": "copy_files"})])
        self.assertEqual({v["name"] for v in listed["tools"] if v["annotations"]["readOnlyHint"]},
                         {"read_files", "list_files", "search_files"})
        self.assertTrue(denied["isError"])
        pair = {"source": "中文 文件.txt", "target": "copy.txt"}
        query = dict(folder=".", glob="*.txt")
        events = [("read_files", dict(paths=[pair["source"]])),
                  ("list_files", dict(queries=[query])),
                  ("search_files", dict(queries=[dict(query, term="HELLO")])),
                  ("copy_files", dict(files=[pair])), ("copy_files", dict(files=[pair])),
                  ("read_files", dict(paths=["../outside.txt"]))]
        results = call(["worker", str(root)], [dict(id=i, name=n, args=a) for i, (n,a) in enumerate(events)])
        self.assertEqual([r["isError"] for r in results], [False]*4 + [True]*2, results)
        self.assertIn("你好", results[0]["content"][0]["text"])
        for r in results[1:3]:
            self.assertIn(pair["source"], r["content"][0]["text"])
        self.assertIn(setup.sha(content), results[3]["content"][0]["text"])
        self.assertEqual((root / "copy.txt").read_bytes(), content)


if __name__ == "__main__":
    unittest.main()
