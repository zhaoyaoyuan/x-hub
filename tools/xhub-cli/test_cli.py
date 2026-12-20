"""End-to-end CLI tests against a temporary throwaway database.

The live app database is never opened for writing in tests.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CLI = PROJECT / "xhub"

SCHEMA = """
CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT '',
 content TEXT NOT NULL DEFAULT '', created_at TEXT, updated_at TEXT, sort_order INTEGER,
 folder_id INTEGER, source_url TEXT NOT NULL DEFAULT '', deleted_at TEXT, icon TEXT,
 kind TEXT NOT NULL DEFAULT 'text');
CREATE TABLE note_folders (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
 parent_id INTEGER, sort_order INTEGER DEFAULT 0, builtin INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE tags (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
 created_at TEXT, builtin INTEGER DEFAULT 0);
CREATE TABLE note_tags (note_id INTEGER NOT NULL, tag_id INTEGER NOT NULL, PRIMARY KEY (note_id, tag_id));
CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, done INTEGER DEFAULT 0,
 priority INTEGER DEFAULT 0, quadrant INTEGER DEFAULT 4, due_at INTEGER, remind_at INTEGER,
 remind_fired INTEGER DEFAULT 0, parent_id INTEGER REFERENCES todos(id) ON DELETE CASCADE,
 sort_order INTEGER, version INTEGER DEFAULT 0,
 created_at TEXT, updated_at TEXT, completed_at TEXT, description TEXT DEFAULT '',
 pinned INTEGER DEFAULT 0, repeat_mode TEXT DEFAULT 'once', repeat_every INTEGER, repeat_unit TEXT,
 repeat_weekdays INTEGER, repeat_month_day INTEGER, repeat_month_nth INTEGER, repeat_end_mode TEXT,
 repeat_end_at INTEGER, repeat_count INTEGER, repeat_done_count INTEGER DEFAULT 0,
 repeat_last_done_at TEXT);
CREATE TABLE todo_tags (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
 color TEXT DEFAULT '', sort_order INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE todo_tag_links (todo_id INTEGER NOT NULL, tag_id INTEGER NOT NULL, PRIMARY KEY (todo_id, tag_id));
CREATE TABLE stickies (id INTEGER PRIMARY KEY AUTOINCREMENT, slot INTEGER NOT NULL UNIQUE,
 content TEXT NOT NULL DEFAULT '', version INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT);
CREATE TABLE snippets (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
 content TEXT NOT NULL, is_pinned INTEGER DEFAULT 0, copy_count INTEGER DEFAULT 0,
 last_copied_at TEXT DEFAULT '', created_at TEXT, updated_at TEXT);
CREATE TABLE countdowns (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
 repeat_mode TEXT DEFAULT 'once', end_at INTEGER NOT NULL, total_ms INTEGER DEFAULT 0,
 interval_minutes INTEGER, paused INTEGER DEFAULT 0, paused_remaining_ms INTEGER,
 auto_paused INTEGER DEFAULT 0, finished INTEGER DEFAULT 0, floated INTEGER DEFAULT 0,
 float_x REAL, float_y REAL, created_at TEXT, updated_at TEXT);
CREATE TABLE resources (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
 name TEXT NOT NULL, target TEXT NOT NULL, category TEXT, icon TEXT, args TEXT,
 description TEXT, remark TEXT, remark_label TEXT, sort_order INTEGER DEFAULT 0,
 last_launched_at TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE clipboard_history (id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL,
 html TEXT, source_app TEXT, is_pinned INTEGER DEFAULT 0, kind TEXT DEFAULT 'text',
 image_path TEXT, file_paths TEXT, created_at TEXT, updated_at TEXT);
"""


class CliTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        db = self.root / "app.db"
        connection = sqlite3.connect(db)
        connection.executescript(SCHEMA)
        connection.execute("INSERT INTO note_folders (name, builtin) VALUES ('剪藏', 1)")
        connection.commit()
        connection.close()
        self.env = {k: v for k, v in os.environ.items() if k != "XHUB_DATA_ROOT"}

    def cli(self, *args: str, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CLI), "--data-root", str(self.root), *args],
            capture_output=True, text=True, input=input_text, env=self.env, timeout=30, check=False,
        )

    def ok(self, *args: str, input_text: str | None = None) -> dict:
        result = self.cli(*args, input_text=input_text)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"], payload)
        return payload["data"]

    def err(self, *args: str) -> dict:
        result = self.cli(*args)
        self.assertNotEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        return payload["error"]


class TestBasics(CliTestCase):
    def test_status_json(self) -> None:
        data = self.ok("--json", "status")
        self.assertEqual(data["db_path"], str(self.root / "app.db"))
        self.assertEqual(data["data_root_mode"], "cli-override")
        self.assertEqual(data["counts"]["notes"], 0)

    def test_help_works(self) -> None:
        for args in (("--help",), ("note", "--help"), ("todo", "--help"),
                     ("sticky", "--help"), ("backup", "--help")):
            result = self.cli(*args)
            self.assertEqual(result.returncode, 0, args)

    def test_usage_error_is_json(self) -> None:
        error = self.err("--json", "note", "show")
        self.assertEqual(error["code"], "usage_error")

    def test_env_data_root_override(self) -> None:
        env = {**self.env, "XHUB_DATA_ROOT": str(self.root)}
        result = subprocess.run([sys.executable, str(CLI), "--json", "status"],
                                capture_output=True, text=True, env=env, timeout=30, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(result.stdout)["data"]
        self.assertEqual(data["data_root_mode"], "env")


class TestNotes(CliTestCase):
    def test_note_roundtrip(self) -> None:
        created = self.ok("--json", "note", "add", "--title", "Test note",
                          "--content", "# Heading\nBody", "--tag", "work")["note"]
        note_id = created["id"]
        self.assertEqual(created["content"], "# Heading\nBody")
        self.assertEqual(created["tags"], ["work"])
        shown = self.ok("--json", "note", "show", str(note_id))["note"]
        self.assertEqual(shown["title"], "Test note")
        self.ok("--json", "note", "edit", str(note_id), "--title", "Renamed", "--add-tag", "later")
        edited = self.ok("--json", "note", "show", str(note_id))["note"]
        self.assertEqual(edited["title"], "Renamed")
        self.assertEqual(sorted(edited["tags"]), ["later", "work"])
        found = self.ok("--json", "note", "search", "Heading")["notes"]
        self.assertEqual([n["id"] for n in found], [note_id])
        self.ok("--json", "note", "delete", str(note_id), "--yes")
        self.assertEqual(self.ok("--json", "note", "list")["count"], 0)
        self.assertEqual(self.ok("--json", "note", "list", "--only-deleted")["count"], 1)
        self.ok("--json", "note", "restore", str(note_id))
        self.assertEqual(self.ok("--json", "note", "list")["count"], 1)

    def test_note_content_from_stdin(self) -> None:
        data = self.ok("--json", "note", "add", "--title", "Piped", input_text="from stdin")
        self.assertEqual(data["note"]["content"], "from stdin")

    def test_note_folders_and_tags(self) -> None:
        self.assertEqual(self.ok("--json", "note", "folders")["count"], 1)
        self.ok("--json", "note", "add", "--title", "Foldered", "--folder", "剪藏",
                "--tag", "work")
        self.assertEqual(self.ok("--json", "note", "list", "--folder", "剪藏")["count"], 1)
        self.assertIn("work", [t["name"] for t in self.ok("--json", "note", "tags")["tags"]])

    def test_note_folder_add_and_parent(self) -> None:
        root = self.ok("--json", "note", "folder", "add", "抖音采集")["folder"]
        self.assertIsNone(root["parent_id"])
        child = self.ok("--json", "note", "folder", "add", "科技AI",
                        "--parent", "抖音采集")["folder"]
        self.assertEqual(child["parent_id"], root["id"])

        error = self.err("--json", "note", "folder", "add", "科技AI",
                         "--parent", "抖音采集")
        self.assertEqual(error["code"], "already_exists")
        self.assertEqual(error["id"], child["id"])

        note = self.ok("--json", "note", "add", "--title", "Filed",
                       "--folder", "科技AI", "--content", "body")["note"]
        self.assertEqual(note["folder"], "科技AI")
        self.assertEqual(self.ok("--json", "note", "list", "--folder", "科技AI")["count"], 1)

    def test_folder_depth_limit(self) -> None:
        parent = "剪藏"
        for level in range(2, 6):
            name = f"L{level}"
            folder = self.ok("--json", "note", "folder", "add", name,
                             "--parent", parent)["folder"]
            parent = str(folder["id"])
        error = self.err("--json", "note", "folder", "add", "L6", "--parent", parent)
        self.assertEqual(error["code"], "depth_exceeded")
        self.assertEqual(error["max_depth"], 5)

    def test_destructive_requires_yes_and_dry_run(self) -> None:
        note_id = self.ok("--json", "note", "add", "--title", "Doomed")["note"]["id"]
        error = self.err("--json", "note", "delete", str(note_id))
        self.assertEqual(error["code"], "confirmation_required")
        preview = self.ok("--json", "note", "delete", str(note_id), "--dry-run")
        self.assertTrue(preview["dry_run"])
        self.assertEqual(self.ok("--json", "note", "list")["count"], 1)
        self.ok("--json", "note", "delete", str(note_id), "--yes")
        self.assertEqual(self.ok("--json", "note", "list")["count"], 0)


class TestTodos(CliTestCase):
    def test_todo_roundtrip(self) -> None:
        created = self.ok("--json", "todo", "add", "Write docs", "--due", "2030-01-01T00:00:00",
                          "--quadrant", "1", "--tag", "work", "--pinned")["todo"]
        todo_id = created["id"]
        self.assertTrue(created["pinned"])
        self.assertEqual(created["tags"], ["work"])
        self.assertEqual(self.ok("--json", "todo", "list", "--state", "undone")["count"], 1)
        child = self.ok("--json", "todo", "add", "Subtask", "--parent", str(todo_id))["todo"]
        self.assertEqual(child["parent_id"], todo_id)
        self.assertEqual(len(self.ok("--json", "todo", "show", str(todo_id))["subtasks"]), 1)
        self.ok("--json", "todo", "done", str(todo_id))
        self.assertTrue(self.ok("--json", "todo", "show", str(todo_id))["todo"]["done"])
        self.assertEqual(self.ok("--json", "todo", "list", "--state", "done")["count"], 1)
        self.ok("--json", "todo", "undone", str(todo_id))
        self.ok("--json", "todo", "edit", str(todo_id), "--clear-due", "--add-tag", "next")
        self.assertIsNone(self.ok("--json", "todo", "show", str(todo_id))["todo"]["due_at"])
        self.ok("--json", "todo", "delete", str(todo_id), "--yes")
        self.assertEqual(self.ok("--json", "todo", "list")["count"], 0)

    def test_todo_due_filters(self) -> None:
        self.ok("--json", "todo", "add", "Overdue", "--due", "1")
        self.ok("--json", "todo", "add", "Later", "--due", "4102444800000")
        self.ok("--json", "todo", "add", "No date")
        self.assertEqual(self.ok("--json", "todo", "list", "--due", "overdue")["count"], 1)
        self.assertEqual(self.ok("--json", "todo", "list", "--due", "none")["count"], 1)
        self.assertEqual(self.ok("--json", "todo", "list", "--due", "upcoming")["count"], 1)


class TestOtherDomains(CliTestCase):
    def test_stickies(self) -> None:
        self.ok("--json", "sticky", "write", "1", "--content", "Buy milk")
        self.assertEqual(self.ok("--json", "sticky", "show", "1")["sticky"]["content"], "Buy milk")
        self.assertEqual(self.err("--json", "sticky", "write", "1", "--content", "Replace")["code"],
                         "confirmation_required")
        self.ok("--json", "sticky", "write", "1", "--content", "Replace", "--yes")
        self.assertEqual(self.ok("--json", "sticky", "show", "1")["sticky"]["version"], 2)
        self.assertEqual(self.ok("--json", "sticky", "list")["count"], 1)

    def test_snippets(self) -> None:
        snippet_id = self.ok("--json", "snippet", "add", "--title", "Prompt",
                             "--content", "Explain this", "--pinned")["snippet"]["id"]
        self.ok("--json", "snippet", "edit", str(snippet_id), "--no-pinned")
        self.assertEqual(self.ok("--json", "snippet", "list")["snippets"][0]["is_pinned"], 0)
        self.ok("--json", "snippet", "delete", str(snippet_id), "--yes")
        self.assertEqual(self.ok("--json", "snippet", "list")["count"], 0)

    def test_countdowns(self) -> None:
        item = self.ok("--json", "countdown", "add", "--name", "Demo", "--end-at",
                       "2030-01-01T00:00:00", "--total-ms", "1000")
        countdown_id = item["id"]
        self.ok("--json", "countdown", "pause", str(countdown_id))
        self.assertTrue(self.ok("--json", "countdown", "list")["countdowns"][0]["paused"])
        self.ok("--json", "countdown", "resume", str(countdown_id))
        self.assertFalse(self.ok("--json", "countdown", "list")["countdowns"][0]["paused"])
        self.ok("--json", "countdown", "delete", str(countdown_id), "--yes")
        self.assertEqual(self.ok("--json", "countdown", "list")["count"], 0)

    def test_resources(self) -> None:
        resource_id = self.ok("--json", "resource", "add", "--kind", "web", "--name", "Docs",
                              "--target", "https://example.com")["id"]
        self.assertEqual(self.ok("--json", "resource", "list", "--kind", "web")["count"], 1)
        preview = self.ok("--json", "resource", "open", str(resource_id), "--dry-run")
        self.assertEqual(preview["command"], ["open", "https://example.com"])
        self.ok("--json", "resource", "delete", str(resource_id), "--yes")

    def test_clipboard(self) -> None:
        db = sqlite3.connect(self.root / "app.db")
        db.execute("INSERT INTO clipboard_history (content, is_pinned, created_at) VALUES (?, ?, 'now')",
                   ("pinned text", 1))
        db.execute("INSERT INTO clipboard_history (content, is_pinned, created_at) VALUES (?, ?, 'now')",
                   ("plain text", 0))
        db.commit()
        db.close()
        self.assertEqual(self.ok("--json", "clipboard", "list")["count"], 2)
        self.assertEqual(self.ok("--json", "clipboard", "show", "2")["entry"]["content"], "plain text")
        self.assertTrue(self.ok("--json", "clipboard", "copy", "2", "--dry-run")["dry_run"])
        self.assertEqual(self.err("--json", "clipboard", "clear")["code"], "confirmation_required")
        self.ok("--json", "clipboard", "clear", "--yes")
        self.assertEqual(self.ok("--json", "clipboard", "list")["count"], 1)

    def test_global_search_and_backup(self) -> None:
        note_id = self.ok("--json", "note", "add", "--title", "Needle", "--content", "haystack")["note"]["id"]
        self.ok("--json", "todo", "add", "Needle todo")
        self.ok("--json", "resource", "add", "--kind", "web", "--name", "Needle site",
                "--target", "https://needle.example")
        data = self.ok("--json", "search", "Needle")
        self.assertEqual({r["type"] for r in data["results"]}, {"note", "todo", "resource"})
        self.assertEqual(self.ok("--json", "search", "Needle", "--scope", "notes")["count"], 1)
        output = self.root / "backup.db"
        data = self.ok("--json", "backup", "--output", str(output))
        self.assertGreater(data["size_bytes"], 0)
        backup = sqlite3.connect(output)
        self.assertEqual(backup.execute("SELECT title FROM notes WHERE id=?", (note_id,)).fetchone()[0], "Needle")
        backup.close()
        self.assertEqual(self.err("--json", "backup", "--output", str(output))["code"], "already_exists")


if __name__ == "__main__":
    unittest.main()
