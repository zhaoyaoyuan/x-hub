"""Context and shared helpers for command handlers."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .core import (
    DataRoot,
    CliError,
    app_processes,
    connect,
    count,
    human_table,
    parse_id,
    rows,
    version_info,
)


@dataclass
class Ctx:
    json_mode: bool
    dry_run: bool
    yes: bool
    root: DataRoot
    db_path: Path
    stdin_text: str | None
    command: str = ""


def conn(ctx: Ctx, write: bool = False) -> sqlite3.Connection:
    return connect(ctx.db_path, write=write)


def yes_no(value: Any) -> str:
    return "yes" if value else "no"


def optional_str(value: Any) -> str:
    return "" if value is None else str(value)


def resolve_folder(c: sqlite3.Connection, value: str | None) -> int | None:
    if value is None:
        return None
    if value.isdigit():
        found = c.execute("SELECT id FROM note_folders WHERE id=?", (int(value),)).fetchone()
        if found:
            return int(found[0])
    found = c.execute("SELECT id FROM note_folders WHERE name=? ORDER BY id LIMIT 1", (value,)).fetchone()
    if found:
        return int(found[0])
    raise CliError("not_found", f"Unknown note folder: {value}")


def note_tag_ids(c: sqlite3.Connection, names: list[str] | None) -> list[int]:
    result: list[int] = []
    for name in names or []:
        name = name.strip()
        if not name:
            continue
        c.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        found = c.execute("SELECT id FROM tags WHERE name=?", (name,)).fetchone()
        if found:
            result.append(int(found[0]))
    return result


def sync_note_tags(c: sqlite3.Connection, note_id: int, tags: list[str]) -> None:
    """Ensure the note has exactly the given tag names."""
    ids = note_tag_ids(c, tags)
    c.execute("DELETE FROM note_tags WHERE note_id=?", (note_id,))
    for tag_id in ids:
        c.execute("INSERT OR IGNORE INTO note_tags (note_id, tag_id) VALUES (?, ?)", (note_id, tag_id))


def sync_todo_tags(c: sqlite3.Connection, todo_id: int, tags: list[str]) -> None:
    ids: list[int] = []
    for name in tags:
        name = name.strip()
        if not name:
            continue
        c.execute("INSERT OR IGNORE INTO todo_tags (name) VALUES (?)", (name,))
        found = c.execute("SELECT id FROM todo_tags WHERE name=?", (name,)).fetchone()
        if found:
            ids.append(int(found[0]))
    c.execute("DELETE FROM todo_tag_links WHERE todo_id=?", (todo_id,))
    for tag_id in ids:
        c.execute("INSERT OR IGNORE INTO todo_tag_links (todo_id, tag_id) VALUES (?, ?)", (todo_id, tag_id))


def tag_names(c: sqlite3.Connection, table: str, link_table: str, owner_col: str, owner_id: int) -> list[str]:
    try:
        return [
            r["name"]
            for r in rows(
                c,
                f'SELECT t.name FROM "{table}" t JOIN "{link_table}" l ON l.tag_id=t.id '
                f"WHERE l.{owner_col}=? ORDER BY t.name",
                (owner_id,),
            )
        ]
    except CliError:
        return []


def status_data(ctx: Ctx) -> dict[str, Any]:
    c = conn(ctx)
    pids = app_processes()
    wal = Path(str(ctx.db_path) + "-wal")
    counts = {
        "notes": count(c, "notes", "deleted_at IS NULL"),
        "notes_deleted": count(c, "notes", "deleted_at IS NOT NULL"),
        "note_folders": count(c, "note_folders"),
        "todos": count(c, "todos"),
        "stickies": count(c, "stickies"),
        "snippets": count(c, "snippets"),
        "countdowns": count(c, "countdowns"),
        "resources": count(c, "resources"),
        "clipboard_history": count(c, "clipboard_history"),
    }
    return {
        "app_running": bool(pids),
        "app_pids": pids,
        "data_root": str(ctx.root.path),
        "data_root_mode": ctx.root.mode,
        "data_root_source": ctx.root.source,
        "db_path": str(ctx.db_path),
        "db_exists": ctx.db_path.is_file(),
        "db_size_bytes": ctx.db_path.stat().st_size if ctx.db_path.is_file() else 0,
        "wal_exists": wal.is_file(),
        "counts": counts,
        "versions": version_info(),
    }


def status(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    data = status_data(ctx)
    lines = [
        f"App running: {yes_no(data['app_running'])} ({', '.join(map(str, data['app_pids'])) or 'no pids'})",
        f"Data root:   {data['data_root']} [{data['data_root_mode']}]",
        f"Database:    {data['db_path']} ({data['db_size_bytes']} bytes, WAL={yes_no(data['wal_exists'])})",
        f"Versions:    cli {data['versions']['cli']} / app {data['versions']['app'] or 'unknown'}",
        "Rows:",
    ]
    lines.extend(f"  {key}: {value}" for key, value in data["counts"].items())
    return data, "\n".join(lines)
