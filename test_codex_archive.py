"""Codex archive regression tests. Use synthetic conversations only."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("scan_under_test", Path(__file__).parent / "scripts/main.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def rollout(*messages):
    stamp = "2026-10-10T12:00:00.000Z"
    items = [{"type": "session_meta", "timestamp": stamp, "payload": {"id": "same"}}]
    for message in messages:
        items.append({"type": "response_item", "timestamp": stamp,
                      "payload": {"type": "message", "role": "user", "content": message}})
    return "".join(json.dumps(item) + "\n" for item in items).encode()


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.app = object.__new__(mod.MemorySync)
        self.app.log = lambda *_: None
        self.app.vault_path = root / "vault"
        self.app.codex_home = lambda: root
        self.app.device_id = lambda: "test"
        (root / "sessions").mkdir()
        (root / "archived_sessions").mkdir()
        self.plain = root / "sessions/rollout-test.jsonl"
        self.plain.write_bytes(rollout("shared", "first"))
        self.compressed = root / "archived_sessions/rollout-other.jsonl.zst"
        self.base = self.app.device_source_dir("codex", "conversation-summaries")

    def scan(self):
        self.assertEqual(self.app.cmd_conversations_scan_codex(all_dates=True), 0)
        return next(self.base.rglob("*.md"))

    def test_missing_compression_support_keeps_last_archive(self):
        path = self.scan()
        previous = path.read_bytes()
        self.compressed.write_bytes(b"compressed placeholder")
        with patch.dict("sys.modules", {"zstandard": None}):
            with self.assertRaisesRegex(RuntimeError, "require Python zstandard"):
                self.scan()
        self.assertEqual(path.read_bytes(), previous)

    @unittest.skipUnless(importlib.util.find_spec("zstandard"), "requires optional zstandard")
    def test_union_and_skip(self):
        import zstandard
        data = rollout("shared", "second", "second")
        z = zstandard.ZstdCompressor()
        self.compressed.write_bytes(z.compress(data[:60]) + z.compress(data[60:]))
        path = self.scan()
        text = path.read_text(encoding="utf-8")
        self.assertEqual(text.count("shared"), 1)
        self.assertEqual(text.count("second"), 2)
        self.assertIn("first", text)
        self.assertIn("Branch file", text)
        with patch.object(self.app, "read_codex_rollout", side_effect=AssertionError):
            self.scan()
        self.plain.write_bytes(rollout("shared", "first", "third"))
        self.scan()
        text = path.read_text(encoding="utf-8")
        self.assertIn("third", text)
        self.assertEqual(text.count("second"), 2)
        path.write_text("invalid", encoding="utf-8")
        self.assertEqual(self.scan().read_text(encoding="utf-8"), text)

    @unittest.skipUnless(importlib.util.find_spec("zstandard"), "requires optional zstandard")
    def test_invalid_zstd_cannot_publish(self):
        import zstandard
        path = self.scan()
        data = path.read_bytes()
        self.compressed.write_bytes(zstandard.ZstdCompressor().compress(rollout("partial"))[:-2])
        with self.assertRaises(ValueError):
            self.scan()
        self.assertEqual(path.read_bytes(), data)

    def test_missing_source_and_broken_archive(self):
        path = self.scan()
        self.plain.rename(self.plain.with_suffix(".gone"))
        self.plain.with_name("rollout-x.jsonl").write_bytes(b"")
        path.write_text("invalid", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.scan()

    def test_legacy_loss_refused(self):
        path = self.scan()
        original = path.read_bytes()
        for legacy in (False, True):
            if legacy:
                (self.app.agent_state_dir("codex") / "conversations/scan-test.json").unlink()
            self.plain.write_bytes(rollout("first"))
            with self.assertRaises(ValueError):
                self.scan()
            self.assertEqual(path.read_bytes(), original)

    def test_postwrite_corruption(self):
        original = self.app.write_text_atomic
        def broken(path, text):
            original(path, text + "corrupt")
        with patch.object(self.app, "write_text_atomic", side_effect=broken):
            with self.assertRaises(ValueError):
                self.scan()
        self.assertFalse((self.app.agent_state_dir("codex") / "conversations/scan-test.json").exists())
