"""Stickies, snippets, countdowns, 速达 resources and clipboard history."""

from __future__ import annotations

from typing import Any

from .core import (
    CliError,
    confirm,
    copy_to_clipboard,
    format_time,
    human_table,
    insert,
    now_ms,
    now_sql,
    open_target,
    parse_id,
    parse_time,
    preview,
    read_content,
    rows,
    update,
)
from .handlers import Ctx, conn


# ---------------- stickies ----------------

def sticky_list(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    records = rows(c, "SELECT slot, content, version, updated_at FROM stickies ORDER BY slot")
    data = {"stickies": records, "count": len(records)}
    human = human_table(
        ["Slot", "Preview", "Updated"],
        [[r["slot"], (r["content"] or "").replace("\n", " ")[:60], r["updated_at"] or ""] for r in records],
        "No stickies saved yet (slots 1 and 2 are empty).",
    )
    return data, human


def sticky_show(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    slot = int(args.slot)
    if slot not in (1, 2):
        raise CliError("bad_slot", "Sticky slot must be 1 or 2")
    c = conn(ctx)
    found = rows(c, "SELECT slot, content, version, updated_at FROM stickies WHERE slot=?", (slot,))
    item = found[0] if found else {"slot": slot, "content": "", "version": 0, "updated_at": None}
    return {"sticky": item}, f"Slot {slot}:\n{item['content'] or '(empty)'}"


def sticky_write(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    slot = int(args.slot)
    if slot not in (1, 2):
        raise CliError("bad_slot", "Sticky slot must be 1 or 2")
    content = read_content(args.content, args.content_file, ctx.stdin_text)
    if content is None:
        raise CliError("missing_content", "Provide --content, --content-file or piped stdin")
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT content, version FROM stickies WHERE slot=?", (slot,))
    if current and current[0]["content"] and not args.force:
        confirm(ctx, f"Overwrite sticky slot {slot}")
    values = {
        "slot": slot,
        "content": content,
        "version": (current[0]["version"] if current else 0) + 1,
        "updated_at": now_sql(),
    }
    if ctx.dry_run:
        return preview(ctx, "sticky.write", slot=slot, length=len(content), overwrite=bool(current)), \
            f"DRY RUN: would write {len(content)} chars to sticky slot {slot}"
    if current:
        c.execute(
            "UPDATE stickies SET content=?, version=?, updated_at=? WHERE slot=?",
            (content, values["version"], values["updated_at"], slot),
        )
    else:
        insert(c, "stickies", {"slot": slot, "content": content, "version": values["version"],
                               "created_at": values["updated_at"], "updated_at": values["updated_at"]})
    c.commit()
    return {"slot": slot, "chars": len(content), "version": values["version"]}, \
        f"Sticky slot {slot} written ({len(content)} chars)."


# ---------------- snippets ----------------

def snippet_list(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    records = rows(c, "SELECT id, title, is_pinned, copy_count, updated_at FROM snippets "
                      "ORDER BY is_pinned DESC, updated_at DESC LIMIT ?", (args.limit,))
    data = {"snippets": records, "count": len(records)}
    human = human_table(
        ["ID", "Title", "Pinned", "Copies", "Updated"],
        [[r["id"], r["title"][:48], "x" if r["is_pinned"] else "-", r["copy_count"], r["updated_at"]] for r in records],
        "No snippets found.",
    )
    return data, human


def snippet_show(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    snippet_id = parse_id(args.id)
    c = conn(ctx)
    found = rows(c, "SELECT * FROM snippets WHERE id=?", (snippet_id,))
    if not found:
        raise CliError("not_found", f"No snippet with id {snippet_id}")
    item = found[0]
    return {"snippet": item}, f"#{item['id']} {item['title']}\n\n{item['content']}"


def snippet_add(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    if not args.title:
        raise CliError("missing_title", "snippet add requires --title")
    content = read_content(args.content, args.content_file, ctx.stdin_text)
    if content is None:
        raise CliError("missing_content", "Provide --content, --content-file or piped stdin")
    stamp = now_sql()
    values = {"title": args.title, "content": content, "is_pinned": 1 if args.pinned else 0,
              "created_at": stamp, "updated_at": stamp}
    if ctx.dry_run:
        return preview(ctx, "snippet.add", values=values), f"DRY RUN: would add snippet {args.title!r}"
    c = conn(ctx, write=not ctx.dry_run)
    snippet_id = insert(c, "snippets", values)
    c.commit()
    return snippet_show(ctx, type("A", (), {"id": str(snippet_id)})())


def snippet_edit(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    snippet_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT * FROM snippets WHERE id=?", (snippet_id,))
    if not current:
        raise CliError("not_found", f"No snippet with id {snippet_id}")
    values: dict[str, Any] = {}
    if args.title is not None:
        values["title"] = args.title
    content = read_content(args.content, args.content_file, ctx.stdin_text)
    if content is not None:
        values["content"] = content
    if args.pinned is not None:
        values["is_pinned"] = 1 if args.pinned else 0
    if values:
        values["updated_at"] = now_sql()
    if ctx.dry_run:
        return preview(ctx, "snippet.edit", id=snippet_id, changes=values), f"DRY RUN: would edit snippet {snippet_id}"
    update(c, "snippets", snippet_id, values)
    c.commit()
    return snippet_show(ctx, type("A", (), {"id": str(snippet_id)})())


def snippet_delete(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    snippet_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT id, title FROM snippets WHERE id=?", (snippet_id,))
    if not current:
        raise CliError("not_found", f"No snippet with id {snippet_id}")
    confirm(ctx, f"Delete snippet {snippet_id}")
    if ctx.dry_run:
        return preview(ctx, "snippet.delete", id=snippet_id), f"DRY RUN: would delete snippet {snippet_id}"
    c.execute("DELETE FROM snippets WHERE id=?", (snippet_id,))
    c.commit()
    return {"id": snippet_id, "deleted": True}, f"Snippet {snippet_id} deleted."


# ---------------- countdowns ----------------

def countdown_list(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    records = rows(c, "SELECT id, name, repeat_mode, end_at, total_ms, interval_minutes, paused, "
                      "finished, auto_paused FROM countdowns ORDER BY end_at LIMIT ?", (args.limit,))
    for item in records:
        item["end"] = format_time(item["end_at"])
    data = {"countdowns": records, "count": len(records)}
    human = human_table(
        ["ID", "Name", "Ends at", "Mode", "Paused", "Finished"],
        [[r["id"], r["name"][:36], r["end"] or "-", r["repeat_mode"],
          "x" if r["paused"] else "-", "x" if r["finished"] else "-"] for r in records],
        "No countdowns found.",
    )
    return data, human


def countdown_add(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    end_at = parse_time(args.end_at)
    if end_at is None:
        raise CliError("missing_end_at", "countdown add requires --end-at (ms or ISO-8601)")
    if args.repeat_mode == "interval" and not args.interval_minutes:
        raise CliError("missing_interval", "interval countdowns require --interval-minutes")
    total_ms = args.total_ms
    if total_ms is None:
        total_ms = (args.interval_minutes * 60000) if args.interval_minutes else 0
    values = {"name": args.name, "repeat_mode": args.repeat_mode, "end_at": end_at,
              "total_ms": total_ms, "interval_minutes": args.interval_minutes,
              "created_at": now_sql(), "updated_at": now_sql()}
    if ctx.dry_run:
        return preview(ctx, "countdown.add", values={**values, "end": format_time(end_at)}), \
            f"DRY RUN: would add countdown {args.name!r}"
    c = conn(ctx, write=not ctx.dry_run)
    countdown_id = insert(c, "countdowns", values)
    c.commit()
    return {"id": countdown_id, **values}, f"Countdown {countdown_id} added (ends {format_time(end_at)})."


def _countdown_row(c, item_id: int) -> dict[str, Any]:
    found = rows(c, "SELECT * FROM countdowns WHERE id=?", (item_id,))
    if not found:
        raise CliError("not_found", f"No countdown with id {item_id}")
    return found[0]


def countdown_delete(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    countdown_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    _countdown_row(c, countdown_id)
    confirm(ctx, f"Delete countdown {countdown_id}")
    if ctx.dry_run:
        return preview(ctx, "countdown.delete", id=countdown_id), f"DRY RUN: would delete countdown {countdown_id}"
    c.execute("DELETE FROM countdowns WHERE id=?", (countdown_id,))
    c.commit()
    return {"id": countdown_id, "deleted": True}, f"Countdown {countdown_id} deleted."


def countdown_pause(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    countdown_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = _countdown_row(c, countdown_id)
    remaining = current["end_at"] - now_ms() if current["repeat_mode"] == "once" else None
    values = {"paused": 1, "paused_remaining_ms": max(remaining, 0) if remaining is not None else None,
              "updated_at": now_sql()}
    if ctx.dry_run:
        return preview(ctx, "countdown.pause", id=countdown_id, changes=values), f"DRY RUN: would pause countdown {countdown_id}"
    update(c, "countdowns", countdown_id, values)
    c.commit()
    return {"id": countdown_id, "paused": True, "paused_remaining_ms": values["paused_remaining_ms"]}, \
        f"Countdown {countdown_id} paused."


def countdown_resume(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    countdown_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = _countdown_row(c, countdown_id)
    values: dict[str, Any] = {"paused": 0, "paused_remaining_ms": None, "updated_at": now_sql()}
    if current["repeat_mode"] == "once":
        values["end_at"] = now_ms() + int(current["paused_remaining_ms"] or 0)
    if ctx.dry_run:
        return preview(ctx, "countdown.resume", id=countdown_id, changes=values), f"DRY RUN: would resume countdown {countdown_id}"
    update(c, "countdowns", countdown_id, values)
    c.commit()
    return {"id": countdown_id, "paused": False, "end_at": values.get("end_at", current["end_at"])}, \
        f"Countdown {countdown_id} resumed."


# ---------------- resources (速达) ----------------

def resource_list(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    params: list[Any] = []
    sql = "SELECT id, kind, name, target, category, sort_order, last_launched_at FROM resources"
    if args.kind:
        sql += " WHERE kind=?"
        params.append(args.kind)
    sql += " ORDER BY sort_order, id LIMIT ?"
    params.append(args.limit)
    records = rows(c, sql, params)
    data = {"resources": records, "count": len(records)}
    human = human_table(
        ["ID", "Kind", "Name", "Target"],
        [[r["id"], r["kind"], r["name"][:36], r["target"][:64]] for r in records],
        "No resources found.",
    )
    return data, human


def resource_add(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    values = {"kind": args.kind, "name": args.name, "target": args.target,
              "created_at": now_sql(), "updated_at": now_sql()}
    for key in ("args", "category", "description", "remark", "remark_label"):
        value = getattr(args, key, None)
        if value is not None:
            values[key] = value
    if args.sort_order is not None:
        values["sort_order"] = args.sort_order
    if ctx.dry_run:
        return preview(ctx, "resource.add", values=values), f"DRY RUN: would add resource {args.name!r}"
    c = conn(ctx, write=not ctx.dry_run)
    resource_id = insert(c, "resources", values)
    c.commit()
    return {"id": resource_id, **values}, f"Resource {resource_id} added."


def resource_open(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    resource_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    found = rows(c, "SELECT id, kind, name, target, args FROM resources WHERE id=?", (resource_id,))
    if not found:
        raise CliError("not_found", f"No resource with id {resource_id}")
    item = found[0]
    if ctx.dry_run:
        command = ["open", item["target"]]
        if item["kind"] == "app" and (item.get("args") or "").strip():
            command.extend(["--args", *item["args"].split()])
        return preview(ctx, "resource.open", id=resource_id, kind=item["kind"], command=command), \
            f"DRY RUN: would open {item['kind']} {item['target']}"
    open_target(item["target"], item.get("args"), item["kind"])
    c.execute("UPDATE resources SET last_launched_at=? WHERE id=?", (now_sql(), resource_id))
    c.commit()
    return {"id": resource_id, "opened": True}, f"Opened {item['kind']} resource: {item['name']}"


def resource_delete(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    resource_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    found = rows(c, "SELECT id, name FROM resources WHERE id=?", (resource_id,))
    if not found:
        raise CliError("not_found", f"No resource with id {resource_id}")
    confirm(ctx, f"Delete resource {resource_id}")
    if ctx.dry_run:
        return preview(ctx, "resource.delete", id=resource_id), f"DRY RUN: would delete resource {resource_id}"
    c.execute("DELETE FROM resources WHERE id=?", (resource_id,))
    c.commit()
    return {"id": resource_id, "deleted": True}, f"Resource {resource_id} deleted."


# ---------------- clipboard ----------------

def clipboard_list(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    records = rows(c, "SELECT id, kind, is_pinned, source_app, substr(content, 1, 200) AS preview, "
                      "image_path, file_paths, created_at FROM clipboard_history "
                      "ORDER BY updated_at DESC LIMIT ?", (args.limit,))
    data = {"entries": records, "count": len(records)}
    human = human_table(
        ["ID", "Kind", "Preview", "Pinned", "Created"],
        [[r["id"], r["kind"], (r["preview"] or (r["image_path"] or "")).replace("\n", " ")[:56],
          "x" if r["is_pinned"] else "-", r["created_at"]] for r in records],
        "Clipboard history is empty.",
    )
    return data, human


def clipboard_show(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    entry_id = parse_id(args.id)
    c = conn(ctx)
    found = rows(c, "SELECT * FROM clipboard_history WHERE id=?", (entry_id,))
    if not found:
        raise CliError("not_found", f"No clipboard entry with id {entry_id}")
    item = found[0]
    return {"entry": item}, str(item.get("content") or item.get("image_path") or "(empty)")


def clipboard_copy(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    entry_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    found = rows(c, "SELECT content, kind, image_path FROM clipboard_history WHERE id=?", (entry_id,))
    if not found:
        raise CliError("not_found", f"No clipboard entry with id {entry_id}")
    text = found[0].get("content") or ""
    if ctx.dry_run:
        return preview(ctx, "clipboard.copy", id=entry_id, chars=len(text)), f"DRY RUN: would copy entry {entry_id} to system clipboard"
    if found[0]["kind"] != "text":
        raise CliError("unsupported_kind", f"Entry {entry_id} is {found[0]['kind']}; only text can be copied with pbcopy")
    copy_to_clipboard(text)
    return {"id": entry_id, "copied": True, "chars": len(text)}, f"Copied entry {entry_id} to system clipboard."


def clipboard_clear(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx, write=not ctx.dry_run)
    total = c.execute("SELECT COUNT(*) FROM clipboard_history").fetchone()[0]
    pinned = c.execute("SELECT COUNT(*) FROM clipboard_history WHERE is_pinned=1").fetchone()[0]
    if not args.include_pinned and pinned:
        condition = "WHERE is_pinned=0"
        target = total - pinned
    else:
        condition = ""
        target = total
    confirm(ctx, f"Delete {target} clipboard history entries")
    if ctx.dry_run:
        return preview(ctx, "clipboard.clear", entries=target, include_pinned=args.include_pinned), \
            f"DRY RUN: would delete {target} clipboard history entries"
    c.execute(f"DELETE FROM clipboard_history {condition}")
    c.commit()
    return {"deleted": target, "remaining": total - target}, \
        f"Deleted {target} clipboard history entries. Image snapshot files were not touched."
