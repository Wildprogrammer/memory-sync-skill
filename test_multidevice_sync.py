#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for multi-device contribution and publish boundaries."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent
MAIN_PATH = ROOT / "scripts" / "main.py"


def load_main(env: dict[str, str] | None = None):
    with patch.dict(os.environ, env or {}, clear=False):
        spec = importlib.util.spec_from_file_location("memory_sync_main", MAIN_PATH)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


class MultiDeviceSyncTests(unittest.TestCase):
    def test_device_id_is_safe_and_stable(self) -> None:
        mod = load_main({"MEMORY_SYNC_DEVICE_ID": "Win Main/Desk:01"})

        self.assertEqual(mod.CONFIG["DEVICE_ID"], "win-main-desk-01")

    def test_main_py_avoids_python_310_incompatible_f_string_backslashes(self) -> None:
        source = MAIN_PATH.read_text(encoding="utf-8")
        bad_lines = [
            line
            for line in source.splitlines()
            if line.lstrip().startswith(("f\"", "f'")) and "{" in line and "\\\"" in line
        ]

        self.assertEqual([], bad_lines)

    def test_daily_copy_uses_device_partition(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            vault = root / "vault"
            source = workspace / "memory" / "2026-06-19.md"
            source.parent.mkdir(parents=True)
            source.write_text("# Daily\n\nremember this", encoding="utf-8")

            mod = load_main(
                {
                    "OPENCLAW_WORKSPACE": str(workspace),
                    "OBSIDIAN_VAULT_PATH": str(vault),
                    "MEMORY_SYNC_DEVICE_ID": "linux-work",
                }
            )
            app = mod.MemorySync()
            copy = app.sync_daily_copy(source, source.read_text(encoding="utf-8"))

            self.assertEqual(
                app.vault_rel(copy),
                "Sources/openclaw/daily/linux-work/2026-06-19.md",
            )

    def test_personal_knowledge_uses_device_partition_and_path_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            vault = root / "vault"
            workspace.mkdir(parents=True)
            (workspace / "USER.md").write_text("# User\n", encoding="utf-8")

            mod = load_main(
                {
                    "OPENCLAW_WORKSPACE": str(workspace),
                    "OBSIDIAN_VAULT_PATH": str(vault),
                    "MEMORY_SYNC_DEVICE_ID": "linux-work",
                }
            )
            app = mod.MemorySync()
            app.sync_personal_knowledge_base()

            target = vault / "Personal" / "Agent Knowledge" / "openclaw" / "linux-work" / "USER.md"
            self.assertTrue(target.exists())
            text = target.read_text(encoding="utf-8")
            self.assertIn("device_id: linux-work", text)
            self.assertIn("source_uri: openclaw://linux-work/USER.md", text)
            self.assertIn("local_path_hint: ${OPENCLAW_WORKSPACE}/USER.md", text)
            self.assertNotIn(str(workspace), text.split("---", 2)[1])

    def test_git_paths_exclude_publisher_outputs_when_publish_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            vault = root / "vault"
            workspace.mkdir(parents=True)
            for rel in [
                "Sources/openclaw/daily/linux-work/2026-06-19.md",
                "Personal/Agent Knowledge/openclaw/linux-work/USER.md",
                "Dashboard/Memory Index.md",
                "Context/agent_brief.md",
            ]:
                path = vault / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x", encoding="utf-8")
            index_path = vault / ".memory-sync" / "index" / "memory_index.json"
            index_path.parent.mkdir(parents=True, exist_ok=True)
            index_path.write_text('{"_meta": {}, "memories": {}}', encoding="utf-8")

            mod = load_main(
                {
                    "OPENCLAW_WORKSPACE": str(workspace),
                    "OBSIDIAN_VAULT_PATH": str(vault),
                    "MEMORY_SYNC_DEVICE_ID": "linux-work",
                    "MEMORY_SYNC_PUBLISH_ENABLED": "false",
                }
            )
            app = mod.MemorySync()

            paths = set(app.git_paths())
            self.assertIn("Sources/openclaw/daily/linux-work", paths)
            self.assertIn("Personal/Agent Knowledge/openclaw/linux-work", paths)
            self.assertNotIn("Dashboard/Memory Index.md", paths)
            self.assertNotIn("Context", paths)
            self.assertNotIn(".memory-sync/index/memory_index.json", paths)

    def test_git_paths_include_publisher_outputs_when_publish_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            vault = root / "vault"
            workspace.mkdir(parents=True)
            for rel in [
                "Sources/openclaw/daily/win-main/2026-06-19.md",
                "Dashboard/Memory Index.md",
                "Context/agent_brief.md",
                "Memories/memory_001.md",
            ]:
                path = vault / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x", encoding="utf-8")

            mod = load_main(
                {
                    "OPENCLAW_WORKSPACE": str(workspace),
                    "OBSIDIAN_VAULT_PATH": str(vault),
                    "MEMORY_SYNC_DEVICE_ID": "win-main",
                    "MEMORY_SYNC_PUBLISH_ENABLED": "true",
                }
            )
            app = mod.MemorySync()

            paths = set(app.git_paths())
            self.assertIn("Dashboard/Memory Index.md", paths)
            self.assertIn("Context", paths)
            self.assertIn("Memories", paths)

    def test_memory_directory_uses_device_scoped_personal_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            vault = root / "vault"
            workspace.mkdir(parents=True)

            mod = load_main(
                {
                    "OPENCLAW_WORKSPACE": str(workspace),
                    "OBSIDIAN_VAULT_PATH": str(vault),
                    "MEMORY_SYNC_DEVICE_ID": "linux-work",
                    "MEMORY_SYNC_LANGUAGE": "en",
                }
            )
            app = mod.MemorySync()
            app.write_memory_directory()

            text = (vault / "Dashboard" / "Memory Directory.md").read_text(encoding="utf-8")
            self.assertIn("Personal/Agent Knowledge/openclaw/linux-work/USER.md", text)
            self.assertIn("Personal/Agent Knowledge/openclaw/linux-work/AGENTS.md", text)
            self.assertIn("Personal/Agent Knowledge/openclaw/linux-work/MEMORY.md", text)
            self.assertNotIn("Personal/Agent Knowledge/openclaw/USER.md|", text)

    def test_review_decisions_accept_utf8_bom_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            vault = root / "vault"
            workspace.mkdir(parents=True)

            mod = load_main(
                {
                    "OPENCLAW_WORKSPACE": str(workspace),
                    "OBSIDIAN_VAULT_PATH": str(vault),
                    "MEMORY_SYNC_DEVICE_ID": "win-main",
                }
            )
            app = mod.MemorySync()
            decisions_path = root / "decisions.json"
            decisions_path.write_text(
                '{"decisions":[{"candidate_id":"candidate-1","keep":false}]}',
                encoding="utf-8-sig",
            )

            decisions = app.load_review_decisions(decisions_path)

            self.assertEqual(decisions[0]["candidate_id"], "candidate-1")


if __name__ == "__main__":
    unittest.main()
