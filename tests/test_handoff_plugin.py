"""Windows/local handoff acceptance uses synthetic data and an explicit store."""
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/qingxu-handoff"
sys.path.insert(0, str(PLUGIN / "scripts"))
spec = importlib.util.spec_from_file_location("plugin_handoff", PLUGIN / "scripts/handoff.py")
handoff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(handoff)


def prompt_paths(prompt):
    """从恢复提示中只解析出两个 JSON 字符串路径（项目路径与交接文件路径）。"""
    decoder = json.JSONDecoder()
    paths, index = [], 0
    while True:
        start = prompt.find('"', index)
        if start < 0:
            break
        try:
            value, index = decoder.raw_decode(prompt, start)
        except ValueError:
            index = start + 1
            continue
        if isinstance(value, str) and Path(value).is_absolute():
            paths.append(str(Path(value)))
    if len(paths) != 2:
        raise AssertionError(f"恢复提示中应恰有两个 JSON 路径字符串，实际为 {len(paths)}")
    return paths


class HandoffPluginTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="qingxu-plugin-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "项目 A"
        self.other = self.root / "项目 B"
        self.project.mkdir()
        self.other.mkdir()
        self.store = self.root / "交接数据"
        self.input = self.root / "输入.md"
        self.input.write_text("## 当前任务\n修复日期面板；下一步核对键盘操作。\n", encoding="utf-8")

    def save(self, source="日期面板", **kwargs):
        return handoff.save(self.project, self.input, source, self.store, **kwargs)

    def mutate(self, record, change):
        file = Path(record["file"])
        raw = file.read_text(encoding="utf-8")
        line, _, body = raw.partition("\n")
        meta = json.loads(line[len(handoff.HEADER):-4])
        change(meta)
        file.write_text(handoff.HEADER + json.dumps(meta) + " -->\n" + body, encoding="utf-8")

    def test_save_read_and_no_false_continued_status(self):
        record = self.save()
        self.assertEqual(record["status"], "SAVED_READ_VERIFIED")
        self.assertFalse(record["continued_in_new_chat"])
        self.assertNotIn("summary", record)
        loaded = handoff.load(self.project, record["file"], self.store)
        self.assertEqual(loaded["summary"], self.input.read_text(encoding="utf-8"))
        self.assertIsNone(loaded["metadata"]["source_thread_id"])
        self.assertTrue(any("未认证" in w for w in loaded["warnings"]))

    def test_same_project_multiple_tasks_remain_distinct(self):
        a, b = self.save("任务一"), self.save("任务二")
        listing = handoff.list_handoffs(self.project, self.store)
        self.assertEqual({x["metadata"]["source_label"] for x in listing["handoffs"]}, {"任务一", "任务二"})
        self.assertNotEqual(a["file"], b["file"])
        self.assertNotIn("selected", listing)

    def test_different_project_and_worktree_rejected(self):
        a = self.save()
        with self.assertRaises(ValueError):
            handoff.load(self.other, a["file"], self.store)
        self.assertEqual(handoff.list_handoffs(self.other, self.store)["handoffs"], [])

    def test_spoofed_project_metadata_rejected(self):
        a = self.save()
        self.mutate(a, lambda m: m.update(project_path=str(self.other)))
        with self.assertRaisesRegex(ValueError, "另一个项目"):
            handoff.load(self.project, a["file"], self.store)

    def test_corruption_visible_no_silent_fallback(self):
        self.save("有效旧条目")
        a = self.save("已损坏")
        with open(a["file"], "a", encoding="utf-8") as f:
            f.write("追加篡改")
        records = handoff.list_handoffs(self.project, self.store)["handoffs"]
        self.assertEqual(len(records), 2)
        self.assertEqual(sum(r["status"] == "INVALID" for r in records), 1)

    def test_empty_and_oversized_summary_rejected(self):
        for body in (" ", "x" * (handoff.MAX_SUMMARY + 1), "a\x00b"):
            self.input.write_text(body, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.save()
        self.assertFalse(self.store.exists())

    def test_bom_and_crlf_normalized(self):
        self.input.write_bytes(b"\xef\xbb\xbfhello\r\nnext\r\n")
        record = self.save()
        self.assertEqual(handoff.load(self.project, record["file"], self.store)["summary"], "hello\nnext\n")

    def test_no_history_overwrite_on_collision(self):
        target = self.root / "collision.md"
        handoff.publish_new(target, b"original")
        with self.assertRaises(FileExistsError):
            handoff.publish_new(target, b"replacement")
        self.assertEqual(target.read_bytes(), b"original")
        self.assertEqual(list(self.root.glob(".qingxu-new-*")), [])

    def test_write_failure_is_not_success(self):
        with patch.object(handoff, "publish_new", side_effect=PermissionError("blocked")):
            with self.assertRaises(PermissionError):
                self.save()

    def test_save_uses_actual_readback(self):
        with patch.object(handoff, "load", side_effect=ValueError("readback failure")):
            with self.assertRaisesRegex(ValueError, "readback failure"):
                self.save()

    def test_relative_and_traversal_paths_rejected(self):
        for path in (Path("relative"), self.project / ".." / self.project.name):
            with self.assertRaises(ValueError):
                handoff.project_identity(path)
        with self.assertRaises(ValueError):
            handoff.store_root("relative")

    def test_hardlinked_input_rejected(self):
        second = self.root / "linked.md"
        os.link(self.input, second)
        with self.assertRaises(ValueError):
            self.save()

    def test_link_or_windows_junction_store_rejected(self):
        actual = self.root / "actual-store"
        actual.mkdir()
        if os.name == "nt":
            result = subprocess.run(["cmd", "/c", "mklink", "/J", str(self.store), str(actual)], capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.store.symlink_to(actual, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(list(actual.iterdir()), [])

    def test_old_and_naive_timestamp(self):
        record = self.save()
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        self.mutate(record, lambda m: m.update(created_at=old))
        self.assertTrue(any("超过一天" in w for w in handoff.load(self.project, record["file"], self.store)["warnings"]))
        self.mutate(record, lambda m: m.update(created_at="2026-11-29T00:00:00"))
        with self.assertRaises(ValueError):
            handoff.load(self.project, record["file"], self.store)

    def test_metadata_version_and_source_validation(self):
        for field, value in (("schema", 2), ("schema", True), ("source_label", ""), ("source_thread_id", 2)):
            a = self.save()
            self.mutate(a, lambda m: m.update({field: value}))
            with self.assertRaises((ValueError, TypeError)):
                handoff.load(self.project, a["file"], self.store)

    def test_legacy_file_is_not_silently_authenticated(self):
        a = self.save()
        Path(a["file"]).write_text("<!-- qingxu-handoff:v1 {} -->\nlegacy\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "旧版"):
            handoff.load(self.project, a["file"], self.store)

    def test_project_code_is_untouched_and_no_cross_store_scan(self):
        before = list(self.project.iterdir())
        self.save()
        self.assertEqual(list(self.project.iterdir()), before)
        missing_store = self.root / "unused"
        self.assertEqual(handoff.list_handoffs(self.project, missing_store)["handoffs"], [])
        self.assertFalse(missing_store.exists())

    def test_cli_success_and_wrong_project_failure(self):
        base = [sys.executable, str(PLUGIN / "scripts/handoff.py")]
        result = subprocess.run(base + ["save", "--project", str(self.project), "--store", str(self.store), "--input", str(self.input), "--source", "合成验收"], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(result.stdout)
        result = subprocess.run(base + ["read", "--project", str(self.other), "--store", str(self.store), "--file", record["file"]], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["status"], "ERROR")

    def test_packaged_io_matches_maintained_source(self):
        self.assertEqual((PLUGIN / "scripts/sync.py").read_bytes(), (ROOT / "work/qingxu/sync.py").read_bytes())

    def test_manifest_and_no_statistics_or_gui_dependencies(self):
        manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "qingxu-handoff")
        self.assertEqual(sorted(p.name for p in (PLUGIN / "skills").iterdir()), ["qingxu-resume", "qingxu-save"])
        import ast
        banned = {"usage", "billing", "chats", "relay", "knowledge", "tkinter", "requests", "http", "socket"}
        for script in (PLUGIN / "scripts").glob("*.py"):
            for node in ast.walk(ast.parse(script.read_bytes())):
                if isinstance(node, ast.Import):
                    self.assertTrue(banned.isdisjoint(a.name.split(".")[0] for a in node.names))
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], banned)


    def test_child_worktree_binds_separately_and_prompt_keeps_exact_path(self):
        parent_path, _ = handoff.project_identity(self.project)
        worktree = self.project / "独立 子工作树"
        worktree.mkdir()
        child_path, _ = handoff.project_identity(worktree)
        parent = self.save("父项目")
        child = handoff.save(worktree, self.input, "子工作树", self.store)
        self.assertEqual(parent["metadata"]["project_path"], str(parent_path))
        self.assertEqual(child["metadata"]["project_path"], str(child_path))
        self.assertNotEqual(parent["metadata"]["project_key"], child["metadata"]["project_key"])
        self.assertEqual(prompt_paths(parent["resume_prompt"]), [str(parent_path), parent["file"]])
        self.assertEqual(prompt_paths(child["resume_prompt"]), [str(child_path), child["file"]])
        self.assertIn(json.dumps(child_path.as_posix(), ensure_ascii=False), child["resume_prompt"])
        self.assertNotIn(json.dumps(parent_path.as_posix(), ensure_ascii=False), child["resume_prompt"])
        with self.assertRaises(ValueError):
            handoff.load(self.project, child["file"], self.store)
        with self.assertRaises(ValueError):
            handoff.load(worktree, parent["file"], self.store)

    def test_special_char_paths_roundtrip_by_reading_saved_file(self):
        name = "中文 空格 '单引号'"
        if os.name != "nt":
            name += ' "双引号"'
        worktree = self.root / name
        worktree.mkdir()
        saved = handoff.save(worktree, self.input, "特殊路径", self.store)
        project_arg, file_arg = prompt_paths(saved["resume_prompt"])
        self.assertEqual(project_arg, str(handoff.project_identity(worktree)[0]))
        self.assertEqual(file_arg, saved["file"])
        self.assertTrue(Path(project_arg).is_dir())
        self.assertTrue(Path(file_arg).is_file())
        loaded = handoff.load(project_arg, file_arg, self.store)
        self.assertEqual(loaded["status"], "READ_VERIFIED")
        expected = self.input.read_text(encoding="utf-8")
        self.assertEqual(loaded["summary"], expected)
        self.assertIn(expected, Path(file_arg).read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            handoff.load(str(self.project), file_arg, self.store)

    def test_cli_new_chat_parent_cwd_reads_from_prompt_paths(self):
        worktree = self.project / "中文 空格 工作树"
        worktree.mkdir()
        base = [sys.executable, str(PLUGIN / "scripts/handoff.py")]
        saved = subprocess.run(base + ["save", "--project", str(worktree), "--store", str(self.store),
                                       "--input", str(self.input), "--source", "子工作树"],
                               capture_output=True, text=True, cwd=str(self.project), timeout=20)
        self.assertEqual(saved.returncode, 0, saved.stderr)
        receipt = json.loads(saved.stdout)
        self.assertEqual(receipt["status"], "SAVED_READ_VERIFIED")
        project_arg, file_arg = prompt_paths(receipt["resume_prompt"])
        self.assertEqual(project_arg, str(handoff.project_identity(worktree)[0]))
        read = subprocess.run(base + ["read", "--project", project_arg, "--store", str(self.store),
                                      "--file", file_arg],
                              capture_output=True, text=True, cwd=str(self.project), timeout=20)
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(json.loads(read.stdout)["status"], "READ_VERIFIED")
        wrong = subprocess.run(base + ["read", "--project", str(self.project), "--store", str(self.store),
                                       "--file", file_arg],
                               capture_output=True, text=True, cwd=str(self.project), timeout=20)
        self.assertEqual(wrong.returncode, 1)
        self.assertEqual(json.loads(wrong.stdout)["status"], "ERROR")

    def test_generated_slash_paths_survive_message_copy_and_read(self):
        saved = self.save()
        prompt = saved["resume_prompt"]
        # Reproduce the observed extra Markdown escapes and line continuations.
        copied = prompt.replace("\\\\", "\\\\\\").replace("\n", "\\\n")
        paths = prompt_paths(copied)
        self.assertEqual(paths, [str(self.project.resolve()), saved["file"]])
        for line in prompt.splitlines():
            if "（JSON字符串）：" in line:
                path = json.loads(line.split("：", 1)[1])
                self.assertEqual(path, Path(path).as_posix())
                self.assertNotIn("\\", path)
        read = subprocess.run([sys.executable, str(PLUGIN / "scripts/handoff.py"), "read",
                               "--project", paths[0], "--file", paths[1], "--store", str(self.store)],
                              cwd=self.other, capture_output=True, text=True, timeout=20)
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(json.loads(read.stdout)["status"], "READ_VERIFIED")

    @unittest.skipUnless(os.name == "nt", "Native Windows path escaping regression")
    def test_damaged_legacy_message_does_not_mean_file_was_lost(self):
        worktree = self.project / "new" / "test" / "update"
        worktree.mkdir(parents=True)
        saved = handoff.save(worktree, self.input, "legacy-copy", self.store)
        original = json.dumps(str(worktree.resolve()))
        copied = original.replace("\\\\", "\\\\\\")
        try:
            decoded = json.loads(copied)
        except json.JSONDecodeError:
            decoded = None
        self.assertNotEqual(decoded, str(worktree.resolve()))
        # Use the explicitly known directory, never guess/decode a damaged path.
        read = subprocess.run([sys.executable, str(PLUGIN / "scripts/handoff.py"), "read",
                               "--project", str(worktree), "--file", saved["file"],
                               "--store", str(self.store)], capture_output=True, text=True, timeout=20)
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(json.loads(read.stdout)["status"], "READ_VERIFIED")

    def test_old_handoff_read_generates_prompt_without_rewriting_file(self):
        saved = self.save()
        file = Path(saved["file"])
        before = file.read_bytes()
        before_mtime = file.stat().st_mtime_ns
        loaded = handoff.load(self.project, saved["file"], self.store)
        self.assertEqual(file.read_bytes(), before)
        self.assertEqual(file.stat().st_mtime_ns, before_mtime)
        self.assertEqual(loaded["resume_prompt"], saved["resume_prompt"])
        self.assertIn("$qingxu-handoff:qingxu-resume", loaded["resume_prompt"])
        self.assertIn("默认 cwd", loaded["resume_prompt"])
        self.assertIn("父目录", loaded["resume_prompt"])
        self.assertEqual(prompt_paths(loaded["resume_prompt"]),
                         [str(handoff.project_identity(self.project)[0]), saved["file"]])
        meta = json.loads(before.split(b"\n", 1)[0][len(handoff.HEADER):-4].decode("utf-8"))
        self.assertEqual(meta["schema"], 1)
        self.assertNotIn("resume_prompt", meta)

    def test_cli_save_read_list_roundtrip(self):
        base = [sys.executable, str(PLUGIN / "scripts/handoff.py")]
        saved = subprocess.run(base + ["save", "--project", str(self.project), "--store", str(self.store),
                                       "--input", str(self.input), "--source", "CLI验收"],
                               capture_output=True, text=True, timeout=20)
        self.assertEqual(saved.returncode, 0, saved.stderr)
        receipt = json.loads(saved.stdout)
        self.assertEqual(receipt["status"], "SAVED_READ_VERIFIED")
        read = subprocess.run(base + ["read", "--project", str(self.project), "--store", str(self.store),
                                      "--file", receipt["file"]],
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(read.returncode, 0, read.stderr)
        loaded = json.loads(read.stdout)
        self.assertEqual(loaded["status"], "READ_VERIFIED")
        self.assertEqual(loaded["summary"], self.input.read_text(encoding="utf-8"))
        listed = subprocess.run(base + ["list", "--project", str(self.project), "--store", str(self.store)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        listing = json.loads(listed.stdout)
        self.assertEqual(listing["status"], "LISTED")
        self.assertIn(receipt["file"], [item["file"] for item in listing["handoffs"]])

    def test_package_build_deterministic_and_data_free(self):
        import zipfile
        spec = importlib.util.spec_from_file_location("package_handoff_plugin", ROOT / "tools/package-handoff-plugin.py")
        package = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(package)
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".plugin-package-") as tmp:
            out = Path(tmp)
            first = package.build(out / "first.zip")
            second = package.build(out / "second.zip")
            self.assertEqual((out / "first.zip").read_bytes(), (out / "second.zip").read_bytes())
            self.assertEqual(first["sha256"], second["sha256"])
            with zipfile.ZipFile(out / "first.zip") as archive:
                names = archive.namelist()
                self.assertIn("README.md", names)
                self.assertIn(".agents/plugins/marketplace.json", names)
                self.assertEqual(archive.read("README.md"), (PLUGIN / "README.md").read_bytes())
                for name in names:
                    if name.endswith("/"):
                        continue
                    if name == "README.md":
                        source = PLUGIN / "README.md"
                    else:
                        source = ROOT / name
                    self.assertTrue(source.is_file(), f"打包成员缺少源文件: {name}")
                    self.assertEqual(archive.read(name), source.read_bytes(), f"打包成员与源文件字节不一致: {name}")
            self.assertEqual([n for n in names if n.lower().endswith((".jsonl", ".sqlite", ".sqlite3", ".exe"))
                              or "data" in n.lower().split("/")], [])
            existing = out / "existing.zip"
            existing.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                package.build(existing)
            self.assertEqual(existing.read_bytes(), b"keep")
            outside = ROOT.parent / f".plugin-outside-{os.getpid()}.zip"
            with self.assertRaisesRegex(ValueError, "只允许"):
                package.build(outside)


if __name__ == "__main__":
    unittest.main()
