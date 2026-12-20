"""Todos: list/show/add/edit/done/undone/delete."""

from __future__ import annotations

from typing import Any

from .core import (
    CliError,
    confirm,
    format_time,
    human_table,
    insert,
    now_ms,
    now_sql,
    parse_id,
    parse_time,
    preview,
    read_content,
    rows,
    update,
)
from .handlers import Ctx, conn, sync_todo_tags, tag_names

TODO_SELECT = """
SELECT t.*, (SELECT GROUP_CONCAT(tt.name, ', ') FROM todo_tags tt
               JOIN todo_tag_links l ON l.tag_id=tt.id WHERE l.todo_id=t.id) AS tag_names
FROM todos t
"""

REPEAT_FIELDS = (
    "repeat_mode",
    "repeat_every",
    "repeat_unit",
    "repeat_weekdays",
    "repeat_month_day",
    "repeat_month_nth",
    "repeat_end_mode",
    "repeat_end_at",
    "repeat_count",
)


def _display(row: dict[str, Any]) -> dict[str, Any]:
    item = {
        "id": row["id"],
        "title": row["title"],
        "done": bool(row["done"]),
        "quadrant": row["quadrant"],
        "priority": row.get("priority", 0),
        "due_at": row["due_at"],
        "due": format_time(row["due_at"]),
        "remind_at": row["remind_at"],
        "remind": format_time(row["remind_at"]),
        "pinned": bool(row["pinned"]),
        "parent_id": row["parent_id"],
        "repeat_mode": row["repeat_mode"],
        "tags": [t.strip() for t in (row.get("tag_names") or "").split(",") if t.strip()],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    return item


def list_todos(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    conditions: list[str] = []
    params: list[Any] = []
    if args.state == "done":
        conditions.append("t.done=1")
    elif args.state == "undone":
        conditions.append("t.done=0")
    now = now_ms()
    if args.due == "overdue":
        conditions.append("t.due_at IS NOT NULL AND t.due_at < ? AND t.done=0")
        params.append(now)
    elif args.due == "today":
        conditions.append("t.due_at IS NOT NULL AND t.due_at >= ? AND t.due_at < ?")
        params.extend([now, now + 24 * 3600 * 1000])
    elif args.due == "upcoming":
        conditions.append("t.due_at IS NOT NULL AND t.due_at >= ?")
        params.append(now)
    elif args.due == "none":
        conditions.append("t.due_at IS NULL")
    if args.tag:
        conditions.append("EXISTS (SELECT 1 FROM todo_tag_links l JOIN todo_tags tt ON tt.id=l.tag_id "
                          "WHERE l.todo_id=t.id AND tt.name=?)")
        params.append(args.tag)
    if args.parent is not None:
        if args.parent == "root":
            conditions.append("t.parent_id IS NULL")
        else:
            conditions.append("t.parent_id=?")
            params.append(parse_id(args.parent))
    if args.query:
        conditions.append("(t.title LIKE ? OR t.description LIKE ?)")
        params.extend([f"%{args.query}%", f"%{args.query}%"])
    sql = TODO_SELECT
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY t.pinned DESC, COALESCE(t.due_at, 9223372036854775807), t.id DESC LIMIT ?"
    params.append(args.limit)
    records = [_display(r) for r in rows(c, sql, params)]
    data = {
        "todos": records,
        "count": len(records),
        "total": c.execute("SELECT COUNT(*) FROM todos").fetchone()[0],
    }
    human = human_table(
        ["ID", "Title", "Done", "Due", "Quad", "Pinned", "Tags"],
        [
            [
                r["id"],
                r["title"][:48],
                "x" if r["done"] else "-",
                r["due"] or "-",
                r["quadrant"],
                "x" if r["pinned"] else "-",
                ", ".join(r["tags"]) or "-",
            ]
            for r in records
        ],
        "No todos found.",
    )
    return data, human


def show_todo(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    todo_id = parse_id(args.id)
    c = conn(ctx)
    found = rows(c, TODO_SELECT + " WHERE t.id=?", (todo_id,))
    if not found:
        raise CliError("not_found", f"No todo with id {todo_id}")
    item = _display(found[0])
    item["description"] = found[0].get("description", "")
    item["version"] = found[0].get("version", 0)
    children = [_display(r) for r in rows(c, TODO_SELECT + " WHERE t.parent_id=? ORDER BY t.id", (todo_id,))]
    data = {"todo": item, "subtasks": children}
    human = [
        f"#{item['id']} {item['title']} [{'done' if item['done'] else 'open'}]",
        f"Due: {item['due'] or '-'} | Remind: {item['remind'] or '-'} | Quadrant: {item['quadrant']}"
        f" | Pinned: {'yes' if item['pinned'] else 'no'} | Repeat: {item['repeat_mode']}",
        f"Tags: {', '.join(item['tags']) or '-'} | Parent: {item['parent_id'] or '-'}",
        f"Description: {item['description'] or '(none)'}",
    ]
    if children:
        human.append("Subtasks:")
        human.extend(f"  #{child['id']} {child['title']} [{'x' if child['done'] else ' '}]" for child in children)
    return data, "\n".join(human)


def _todo_values(c, args, creating: bool) -> dict[str, Any]:
    values: dict[str, Any] = {}
    if creating or args.title is not None:
        values["title"] = args.title
    if args.description is not None:
        values["description"] = args.description
    content = read_content(None, getattr(args, "description_file", None), None)
    if content is not None:
        values["description"] = content
    if getattr(args, "due", None) is not None:
        values["due_at"] = parse_time(args.due)
    if getattr(args, "remind", None) is not None:
        values["remind_at"] = parse_time(args.remind)
    if getattr(args, "clear_due", False):
        values["due_at"] = None
    if getattr(args, "clear_remind", False):
        values["remind_at"] = None
    if getattr(args, "quadrant", None) is not None:
        values["quadrant"] = args.quadrant
    if getattr(args, "priority", None) is not None:
        values["priority"] = args.priority
    if getattr(args, "pinned", False):
        values["pinned"] = 1
    if getattr(args, "unpinned", False):
        values["pinned"] = 0
    if getattr(args, "parent", None) is not None:
        values["parent_id"] = None if args.parent == "root" else parse_id(args.parent)
    for key in REPEAT_FIELDS:
        value = getattr(args, key, None)
        if value is not None:
            values[key] = parse_time(value) if key == "repeat_end_at" else value
    return values


def add_todo(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    if not args.title:
        raise CliError("missing_title", "todo add requires a title")
    c = conn(ctx, write=not ctx.dry_run)
    values = _todo_values(c, args, creating=True)
    values.setdefault("quadrant", 4)
    values["created_at"] = now_sql()
    values["updated_at"] = now_sql()
    if ctx.dry_run:
        return preview(ctx, "todo.add", table="todos", values={**values, "tags": args.tag or []}), \
            f"DRY RUN: would add todo {args.title!r}"
    todo_id = insert(c, "todos", values)
    sync_todo_tags(c, todo_id, args.tag or [])
    c.commit()
    return show_todo(ctx, type("A", (), {"id": str(todo_id)})())


def edit_todo(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    todo_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT * FROM todos WHERE id=?", (todo_id,))
    if not current:
        raise CliError("not_found", f"No todo with id {todo_id}")
    values = _todo_values(c, args, creating=False)
    if values:
        values["updated_at"] = now_sql()
        values["version"] = (current[0].get("version") or 0) + 1
    tags = list(tag_names(c, "todo_tags", "todo_tag_links", "todo_id", todo_id))
    for name in args.add_tag or []:
        if name not in tags:
            tags.append(name)
    for name in args.remove_tag or []:
        if name in tags:
            tags.remove(name)
    if args.set_tags is not None:
        tags = [t.strip() for t in args.set_tags.split(",") if t.strip()]
    if ctx.dry_run:
        return preview(ctx, "todo.edit", id=todo_id, changes=values, tags=tags), \
            f"DRY RUN: would edit todo {todo_id}"
    if values:
        update(c, "todos", todo_id, values)
    if args.add_tag or args.remove_tag or args.set_tags is not None:
        sync_todo_tags(c, todo_id, tags)
    c.commit()
    return show_todo(ctx, type("A", (), {"id": str(todo_id)})())


def _set_done(ctx: Ctx, args: Any, done: bool) -> tuple[dict[str, Any], str]:
    todo_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT id, version, repeat_mode FROM todos WHERE id=?", (todo_id,))
    if not current:
        raise CliError("not_found", f"No todo with id {todo_id}")
    values = {
        "done": 1 if done else 0,
        "completed_at": now_sql() if done else None,
        "updated_at": now_sql(),
        "version": (current[0].get("version") or 0) + 1,
    }
    if ctx.dry_run:
        return preview(ctx, "todo.done" if done else "todo.undone", id=todo_id, changes=values), \
            f"DRY RUN: would mark todo {todo_id} {'done' if done else 'open'}"
    update(c, "todos", todo_id, values)
    c.commit()
    note = "" if current[0]["repeat_mode"] == "once" else " (repeat scheduling is handled by the app)"
    return {"id": todo_id, "done": done}, f"Todo {todo_id} marked {'done' if done else 'open'}.{note}"


def done_todo(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    return _set_done(ctx, args, True)


def undone_todo(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    return _set_done(ctx, args, False)


def delete_todo(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    todo_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT id, title FROM todos WHERE id=?", (todo_id,))
    if not current:
        raise CliError("not_found", f"No todo with id {todo_id}")
    children = c.execute("SELECT COUNT(*) FROM todos WHERE parent_id=?", (todo_id,)).fetchone()[0]
    confirm(ctx, f"Delete todo {todo_id}" + (f" and {children} subtask(s)" if children else ""))
    if ctx.dry_run:
        return preview(ctx, "todo.delete", id=todo_id, cascaded_subtasks=children), \
            f"DRY RUN: would delete todo {todo_id} (cascade {children} subtasks)"
    c.execute("DELETE FROM todos WHERE id=?", (todo_id,))
    c.commit()
    return {"id": todo_id, "deleted": True}, f"Todo {todo_id} deleted (cascade: {children} subtasks)."
