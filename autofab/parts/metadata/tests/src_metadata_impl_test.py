from pathlib import Path
import json
import tempfile
import unittest
from support.lib.lifecycle import LifecycleRegistry
from autofab.parts.metadata.lib import src_metadata, src_metadata_impl


class SrcMetadataImplTest(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = LifecycleRegistry()
        self.coordinator = src_metadata_impl.SourceMetadataCoordinator()
        self.registry.register_instance(
            self.coordinator,
            keys=[
                src_metadata.SourceMetadataCoordinator,
                src_metadata_impl.SourceMetadataCoordinator,
            ],
            tier="system",
        )

    def test_extract_python_metadata(self) -> None:
        text = """# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-02T14:55:48Z
# LAST_CHANGED: 2026-10-02T14:50:12Z
# CHANGE: Added AgentConfig protocol.
# CODE_HASH: abc123def456
# DIRTY: test dirty
# QA_AUDIT: 2026-10-02T14:55:00Z
# FEEDBACK:
# - [2026-10-02T14:52:10Z from //parts/agent:agent_config_test]: Contract violation
# --- END CLEANROOM METADATA ---

from typing import Protocol
"""
        meta = self.coordinator.extract_metadata_from_text(text, "agent_config.py")
        self.assertIsNotNone(meta)
        assert meta is not None
        self.assertEqual(meta.last_cleaned, "2026-10-02T14:55:48Z")
        self.assertEqual(meta.last_changed, "2026-10-02T14:50:12Z")
        self.assertEqual(meta.change_summary, "Added AgentConfig protocol.")
        self.assertEqual(meta.dirty, "test dirty")
        self.assertEqual(meta.audits.get("QA_AUDIT"), "2026-10-02T14:55:00Z")
        self.assertEqual(len(meta.feedback), 1)
        self.assertIn("Contract violation", meta.feedback[0])

    def test_extract_markdown_metadata(self) -> None:
        text = """<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-02T14:40:00Z
LAST_CHANGED: 2026-10-02T14:35:10Z
CHANGE: Define fallback hierarchy.
CODE_HASH: ffe112233445
-->

# agent_config specification
"""
        meta = self.coordinator.extract_metadata_from_text(text, "agent_config.md")
        self.assertIsNotNone(meta)
        assert meta is not None
        self.assertEqual(meta.last_cleaned, "2026-10-02T14:40:00Z")
        self.assertEqual(meta.last_changed, "2026-10-02T14:35:10Z")
        self.assertEqual(meta.change_summary, "Define fallback hierarchy.")
        self.assertEqual(meta.feedback, [])

    def test_extract_code_body_and_compute_hash(self) -> None:
        text = """# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-02T14:55:48Z
# CHANGE: test
# --- END CLEANROOM METADATA ---

def hello():
    return "world"
"""
        body = self.coordinator.extract_code_body(text, "hello.py")
        self.assertEqual(body, 'def hello():\n    return "world"')
        h1 = self.coordinator.compute_code_hash(text, "hello.py")
        self.assertEqual(len(h1), 12)

        # Modifying metadata header should NOT change code hash
        text2 = text.replace("2026-10-02T14:55:48Z", "2026-10-06T12:00:00Z")
        h2 = self.coordinator.compute_code_hash(text2, "hello.py")
        self.assertEqual(h1, h2)

    def test_rewrite_python_metadata_insert_shebang(self) -> None:
        original = """#!/usr/bin/env python3
# -*- coding: utf-8 -*-

def main(): pass
"""
        updated = self.coordinator.rewrite_metadata_in_text(
            original,
            "main.py",
            last_cleaned="2026-10-06T10:00:00Z",
            last_changed="2026-10-06T10:00:00Z",
            change_summary="Initial commit",
        )
        lines = updated.splitlines()
        self.assertEqual(lines[0], "#!/usr/bin/env python3")
        self.assertEqual(lines[1], "# -*- coding: utf-8 -*-")
        self.assertEqual(lines[3], "def main(): pass")
        self.assertEqual(lines[-1], "# --- END AUTOFAB METADATA ---")
        self.assertIn("# --- AUTOFAB METADATA ---", updated)

    def test_rewrite_markdown_frontmatter(self) -> None:
        original = """---
title: Spec
author: Autofab
---

# Title
"""
        updated = self.coordinator.rewrite_metadata_in_text(
            original,
            "spec.md",
            last_cleaned="2026-10-06T10:00:00Z",
            change_summary="Frontmatter test",
        )
        lines = updated.splitlines()
        self.assertEqual(lines[0], "---")
        self.assertEqual(lines[3], "---")
        self.assertEqual(lines[5], "# Title")
        self.assertEqual(lines[-1], "-->")
        self.assertIn("<!-- AUTOFAB METADATA", updated)

    def test_rewrite_migrates_top_metadata_to_bottom(self) -> None:
        original = """# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-06T10:00:00Z
# CHANGE: Old change
# --- END CLEANROOM METADATA ---

from __future__ import annotations

def hello():
    return "world"
"""
        updated = self.coordinator.rewrite_metadata_in_text(
            original,
            "hello.py",
            change_summary="New change",
        )
        lines = updated.splitlines()
        self.assertEqual(lines[0], "from __future__ import annotations")
        self.assertEqual(lines[2], "def hello():")
        self.assertEqual(lines[3], '    return "world"')
        self.assertEqual(lines[-1], "# --- END AUTOFAB METADATA ---")
        self.assertIn("# CHANGE: New change", updated)

    def test_file_operations_in_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "sub" / "test_file.py"
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_text("print('test')\n", encoding="utf-8")

            # mark clean
            self.coordinator.mark_clean(fpath, "init")
            meta = self.coordinator.extract_metadata(fpath)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertIsNotNone(meta.last_cleaned)
            self.assertEqual(meta.change_summary, "init")
            # Without pull_manifest.json, is_code_modified returns True
            self.assertTrue(self.coordinator.is_code_modified(fpath))
            # With matching code_hash in .autofab/pull_manifest.json, returns False
            manifest_dir = Path(td) / ".autofab"
            manifest_dir.mkdir(parents=True, exist_ok=True)
            code_h = self.coordinator.compute_file_code_hash(fpath)
            assert code_h is not None
            (manifest_dir / "pull_manifest.json").write_text(
                json.dumps({"sub/test_file.py": {"code_hash": code_h}}),
                encoding="utf-8",
            )
            self.assertFalse(self.coordinator.is_code_modified(fpath))

            # append feedback with sender role attribution
            self.coordinator.append_feedback(fpath, "Critique text", sender="reviewer")
            meta = self.coordinator.extract_metadata(fpath)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(len(meta.feedback), 1)
            self.assertEqual(meta.feedback[0], "[from:reviewer] Critique text")

            # append feedback with default user sender
            self.coordinator.append_feedback(fpath, "User critique")
            meta = self.coordinator.extract_metadata(fpath)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(len(meta.feedback), 2)
            self.assertEqual(meta.feedback[1], "User critique")

            # stamp audit
            self.coordinator.stamp_audit(fpath, "qa")
            meta = self.coordinator.extract_metadata(fpath)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertIn("QA_AUDIT", meta.audits)

            # mark dirty
            self.coordinator.mark_dirty(fpath, "need rework")
            meta = self.coordinator.extract_metadata(fpath)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(meta.dirty, "need rework")

            # clear audits
            self.coordinator.clear_audits(fpath)
            meta = self.coordinator.extract_metadata(fpath)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(meta.audits, {})

            # delete last cleaned
            self.coordinator.delete_last_cleaned(fpath)
            meta = self.coordinator.extract_metadata(fpath)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertIsNone(meta.last_cleaned)

            # record change
            self.coordinator.record_change(fpath, "revised code")
            meta = self.coordinator.extract_metadata(fpath)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(meta.change_summary, "revised code")
            self.assertIsNone(meta.dirty)
            self.assertEqual(meta.feedback, [])

    def test_module_level_helpers(self) -> None:
        text = """<!-- CLEANROOM METADATA
LAST_CLEANED: 2026-10-06T12:00:00Z
CHANGE: helper test
-->

# Header
"""
        meta = src_metadata.extract_metadata_from_text(text, "file.md")
        self.assertIsNotNone(meta)
        assert meta is not None
        self.assertEqual(meta.change_summary, "helper test")
        self.assertEqual(src_metadata.extract_code_body(text, "file.md"), "# Header")
        self.assertEqual(len(src_metadata.compute_code_hash(text, "file.md")), 12)

    def test_structured_changes_parse_format_and_legacy(self) -> None:
        py_text = (
            "def foo():\n"
            "    return 1\n\n"
            "# --- CLEANROOM METADATA ---\n"
            "# LAST_CLEANED: 2026-11-15T15:00:00Z\n"
            "# LAST_CHANGED: 2026-11-15T15:00:00Z\n"
            "# CHANGES:\n"
            "# - [2026-11-15T14:00:00Z] [kind:new] [Lines: NEW] [Scope: foo] Delta: Initial foo\n"
            "# - [2026-11-15T15:00:00Z] [kind:behavior] [Lines: 1-2] Delta: Return 1 | Why: Establish baseline\n"
            "# --- END CLEANROOM METADATA ---\n"
        )
        meta = src_metadata.extract_metadata_from_text(py_text, "mod.py")
        assert meta is not None
        self.assertEqual(len(meta.changes), 2)
        self.assertEqual(meta.changes[0].kind, "new")
        self.assertEqual(meta.changes[0].lines, "NEW")
        self.assertEqual(meta.changes[0].scope, "foo")
        self.assertEqual(meta.changes[1].why, "Establish baseline")
        self.assertEqual(meta.change_summary, "Return 1")

        # Round-trip format
        rewritten = src_metadata.rewrite_metadata_in_text(py_text, "mod.py")
        meta2 = src_metadata.extract_metadata_from_text(rewritten, "mod.py")
        assert meta2 is not None
        self.assertEqual(meta2.changes, meta.changes)

    def test_compute_changed_lines_excludes_metadata_and_rebases(self) -> None:
        old = (
            "def a():\n"
            "    return 1\n"
            "def b():\n"
            "    return 2\n"
            "\n# --- CLEANROOM METADATA ---\n"
            "# LAST_CLEANED: 2026-11-15T14:00:00Z\n"
            "# --- END CLEANROOM METADATA ---\n"
        )
        # Metadata-only change -> empty changed lines
        meta_only = old.replace("2026-11-15T14:00:00Z", "2026-11-15T14:05:00Z")
        self.assertEqual(src_metadata.compute_changed_lines(old, meta_only, "a.py"), "")
        self.assertEqual(src_metadata.compute_changed_lines(None, old, "a.py"), "NEW")

        # Insert 2 lines at top -> shifts lines 3-4 to 5-6
        new = (
            "# header\n"
            "# comment\n"
            "def a():\n"
            "    return 1\n"
            "def b():\n"
            "    return 2\n"
        )
        self.assertEqual(src_metadata.compute_changed_lines(old, new, "a.py"), "1-2")
        prior = [
            src_metadata.ChangeEntry(
                timestamp="2026-11-15T14:00:00Z",
                kind="behavior",
                lines="3-4",
                scope="b",
                delta="Update b",
            )
        ]
        rebased = src_metadata.rebase_change_entries(prior, old, new, "a.py")
        self.assertEqual(rebased[0].lines, "5-6")

    def test_record_change_appends_caps_and_projects(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = Path(tmpdir) / "cap.py"
            fpath.write_text("x = 1\n", encoding="utf-8")
            prior = None
            for i in range(12):
                new_body = f"x = {i + 1}\n"
                fpath.write_text(new_body, encoding="utf-8")
                self.coordinator.record_change(
                    fpath,
                    f"Set x to {i + 1}",
                    kind="behavior",
                    why="Iterate",
                    prior_content=prior,
                )
                prior = fpath.read_text(encoding="utf-8")
            meta = self.coordinator.extract_metadata(fpath)
            assert meta is not None
            self.assertEqual(len(meta.changes), src_metadata.MAX_CHANGE_ENTRIES)
            self.assertEqual(meta.changes[-1].delta, "Set x to 12")

            # Project with strip_changes=True
            content = fpath.read_text(encoding="utf-8")
            stripped = self.coordinator.project_workspace_metadata(
                content, "cap.py", strip_changes=True
            )
            s_meta = self.coordinator.extract_metadata_from_text(stripped, "cap.py")
            assert s_meta is not None
            self.assertEqual(s_meta.changes, [])
            self.assertIsNone(s_meta.last_cleaned)

            # Project with since_timestamp
            entries_with_distinct_ts = [
                src_metadata.ChangeEntry(
                    timestamp=f"2026-11-15T10:{idx:02d}:00Z",
                    kind="behavior",
                    lines="1",
                    scope=None,
                    delta=f"Step {idx}",
                )
                for idx in range(3)
            ]
            filtered = self.coordinator.filter_changes_since(
                entries_with_distinct_ts, "2026-11-15T10:00:00Z"
            )
            self.assertEqual([e.delta for e in filtered], ["Step 1", "Step 2"])

    def test_explicit_round_start_cleaned_and_audited_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mod.py"
            p.write_text("x = 1\n", encoding="utf-8")
            start_ts = "2025-01-01T00:00:00Z"
            self.coordinator.mark_clean(p, cleaned_at=start_ts)
            meta1 = self.coordinator.extract_metadata(p)
            assert meta1 is not None
            self.assertEqual(meta1.last_cleaned, start_ts)

            p.write_text("x = 2\n", encoding="utf-8")
            self.coordinator.record_change(
                p, "Update x to 2", cleaned_at=start_ts, prior_content="x = 1\n"
            )
            meta2 = self.coordinator.extract_metadata(p)
            assert meta2 is not None
            self.assertEqual(meta2.last_cleaned, start_ts)
            self.assertNotEqual(meta2.last_changed, start_ts)

            self.coordinator.stamp_audit(p, "qa", audited_at=start_ts)
            meta3 = self.coordinator.extract_metadata(p)
            assert meta3 is not None
            self.assertEqual(meta3.last_cleaned, start_ts)
            self.assertEqual(meta3.audits.get("QA_AUDIT"), start_ts)


if __name__ == "__main__":
    unittest.main()

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-15T17:42:47Z
# LAST_CHANGED: 2026-10-06T14:35:00Z
# CHANGE: new file
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---
