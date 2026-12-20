"""Global search and consistent SQLite backup."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from .core import (
    CliError,
    connect,
    confirm,
    human_table,
    preview,
    rows,
)
from .handlers import Ctx, conn

SCOPES = ("notes", "todos", "resources")


def global_search(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    query = args.text.strip()
    if not query:
        raise CliError("empty_query", "Search text must not be empty")
    pattern = f"%{query}%"
    scopes = [s.strip() for s in args.scope.split(",")] if args.scope else list(SCOPES)
    for scope in scopes:
        if scope not in SCOPES:
            raise CliError("bad_scope", f"Unknown search scope: {scope}")
    results: list[dict[str, Any]] = []
    if "notes" in scopes:
        for r in rows(c, "SELECT id, title, substr(content,1,300) AS snippet, updated_at "
                        "FROM notes WHERE (title LIKE ? OR content LIKE ?) "
                        + ("" if args.deleted else "AND deleted_at IS NULL ")
                        + "ORDER BY updated_at DESC LIMIT ?", (pattern, pattern, args.limit)):
            results.append({"type": "note", **r})
    if "todos" in scopes:
        for r in rows(c, "SELECT id, title, substr(description,1,300) AS snippet, updated_at "
                        "FROM todos WHERE title LIKE ? OR description LIKE ? "
                        "ORDER BY updated_at DESC LIMIT ?", (pattern, pattern, args.limit)):
            results.append({"type": "todo", **r})
    if "resources" in scopes:
        for r in rows(c, "SELECT id, name AS title, target AS snippet, updated_at "
                        "FROM resources WHERE name LIKE ? OR target LIKE ? OR description LIKE ? "
                        "ORDER BY updated_at DESC LIMIT ?", (pattern, pattern, pattern, args.limit)):
            results.append({"type": "resource", **r})
    data = {"query": query, "scopes": scopes, "results": results, "count": len(results)}
    human = human_table(
        ["Type", "ID", "Title", "Snippet"],
        [[r["type"], r["id"], (r["title"] or "")[:40], (r["snippet"] or "").replace("\n", " ")[:60]] for r in results],
        f"No results for {query!r}.",
    )
    return data, human


def backup(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    if args.output:
        destination = Path(args.output).expanduser()
    else:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = ctx.root.path / "backups" / f"app.db.{stamp}.db"
    exists = destination.exists()
    if exists and not args.overwrite:
        raise CliError("already_exists", f"Backup destination exists: {destination} (use --overwrite)")
    if exists and not args.yes and not ctx.dry_run:
        confirm(ctx, f"Overwrite existing backup {destination}")
    if ctx.dry_run:
        return preview(ctx, "backup", source=str(ctx.db_path), destination=str(destination),
                       overwrite=exists), f"DRY RUN: would back up {ctx.db_path} -> {destination}"
    destination.parent.mkdir(parents=True, exist_ok=True)
    source = connect(ctx.db_path, write=False)
    target = sqlite3.connect(str(destination))
    try:
        source.backup(target)
    except sqlite3.Error as exc:
        raise CliError("backup_failed", f"SQLite backup failed: {exc}") from exc
    finally:
        source.close()
        target.close()
    data = {
        "source": str(ctx.db_path),
        "destination": str(destination),
        "size_bytes": destination.stat().st_size,
        "overwritten": exists,
    }
    return data, f"Backup written to {destination} ({data['size_bytes']} bytes)."
