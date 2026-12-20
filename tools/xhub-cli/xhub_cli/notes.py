"""Notes: list/show/add/edit/delete/restore/search/folders/tags."""

from __future__ import annotations

from typing import Any

from .core import (
    CliError,
    confirm,
    count,
    format_time,
    human_table,
    insert,
    now_sql,
    parse_id,
    preview,
    read_content,
    rows,
    update,
)
from .handlers import (
    Ctx,
    conn,
    note_tag_ids,
    resolve_folder,
    sync_note_tags,
    tag_names,
)

NOTE_SELECT = """
SELECT n.*, f.name AS folder_name,
       (SELECT GROUP_CONCAT(t.name, ', ') FROM tags t
          JOIN note_tags nt ON nt.tag_id=t.id WHERE nt.note_id=n.id) AS tag_names
FROM notes n LEFT JOIN note_folders f ON f.id=n.folder_id
"""


def _display(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row.get("title", ""),
        "folder_id": row.get("folder_id"),
        "folder": row.get("folder_name"),
        "tags": [t.strip() for t in (row.get("tag_names") or "").split(",") if t.strip()],
        "kind": row.get("kind", "text"),
        "source_url": row.get("source_url", ""),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "deleted_at": row.get("deleted_at"),
    }


def list_notes(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    conditions: list[str] = []
    params: list[Any] = []
    if args.only_deleted:
        conditions.append("n.deleted_at IS NOT NULL")
    elif not args.include_deleted:
        conditions.append("n.deleted_at IS NULL")
    if args.folder:
        folder_id = resolve_folder(c, args.folder)
        conditions.append("n.folder_id=?")
        params.append(folder_id)
    if args.tag:
        conditions.append("EXISTS (SELECT 1 FROM note_tags nt JOIN tags t ON t.id=nt.tag_id "
                          "WHERE nt.note_id=n.id AND t.name=?)")
        params.append(args.tag)
    if args.query:
        conditions.append("(n.title LIKE ? OR n.content LIKE ?)")
        params.extend([f"%{args.query}%", f"%{args.query}%"])
    sql = NOTE_SELECT
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY n.updated_at DESC, n.id DESC LIMIT ?"
    params.append(args.limit)
    records = [_display(r) for r in rows(c, sql, params)]
    for item in records:
        item["updated_at"] = item["updated_at"]
    data = {
        "notes": records,
        "count": len(records),
        "total_active": count(c, "notes", "deleted_at IS NULL"),
    }
    human = human_table(
        ["ID", "Title", "Folder", "Tags", "Updated"],
        [
            [
                r["id"],
                (r["title"] or "(untitled)")[:48],
                r["folder"] or "-",
                ", ".join(r["tags"]) or "-",
                r["updated_at"] or "",
            ]
            for r in records
        ],
        "No notes found.",
    )
    return data, human


def show_note(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    note_id = parse_id(args.id)
    c = conn(ctx)
    found = rows(c, NOTE_SELECT + " WHERE n.id=?", (note_id,))
    if not found:
        raise CliError("not_found", f"No note with id {note_id}")
    item = _display(found[0])
    item["content"] = found[0].get("content", "")
    data = {"note": item}
    human = (
        f"#{item['id']} {item['title'] or '(untitled)'}\n"
        f"Folder: {item['folder'] or '-'} | Tags: {', '.join(item['tags']) or '-'}\n"
        f"Created: {item['created_at']} | Updated: {item['updated_at']}\n"
        + ("DELETED: " + str(item["deleted_at"]) + "\n" if item["deleted_at"] else "")
        + "\n"
        + str(item["content"])
    )
    return data, human


def add_note(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    content = read_content(args.content, args.content_file, ctx.stdin_text)
    values = {
        "title": args.title or "",
        "content": content or "",
        "created_at": now_sql(),
        "updated_at": now_sql(),
    }
    c = conn(ctx, write=not ctx.dry_run)
    values["folder_id"] = resolve_folder(c, args.folder)
    if args.source_url:
        values["source_url"] = args.source_url
    if ctx.dry_run:
        data = preview(ctx, "note.add", table="notes", values={**values, "tags": args.tag or []})
        return data, f"DRY RUN: would add note {values['title']!r}"
    from .core import insert

    note_id = insert(c, "notes", values)
    note_tag_ids(c, args.tag)
    sync_note_tags(c, note_id, args.tag or [])
    c.commit()
    return show_note(ctx, type("A", (), {"id": str(note_id)})())


def edit_note(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    note_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT * FROM notes WHERE id=?", (note_id,))
    if not current:
        raise CliError("not_found", f"No note with id {note_id}")
    values: dict[str, Any] = {}
    if args.title is not None:
        values["title"] = args.title
    content = read_content(args.content, args.content_file, ctx.stdin_text)
    if content is not None:
        values["content"] = content
    if args.folder is not None:
        values["folder_id"] = resolve_folder(c, args.folder)
    if args.clear_folder:
        values["folder_id"] = None
    if args.source_url is not None:
        values["source_url"] = args.source_url
    if values:
        values["updated_at"] = now_sql()
    current_tags = tag_names(c, "tags", "note_tags", "note_id", note_id)
    tags = list(current_tags)
    for name in args.add_tag or []:
        if name not in tags:
            tags.append(name)
    for name in args.remove_tag or []:
        if name in tags:
            tags.remove(name)
    if args.set_tags is not None:
        tags = [t.strip() for t in args.set_tags.split(",") if t.strip()]
    if ctx.dry_run:
        data = preview(ctx, "note.edit", id=note_id, changes=values, tags=tags)
        return data, f"DRY RUN: would edit note {note_id}"
    if values:
        update(c, "notes", note_id, values)
    if args.add_tag or args.remove_tag or args.set_tags is not None:
        sync_note_tags(c, note_id, tags)
    c.commit()
    return show_note(ctx, type("A", (), {"id": str(note_id)})())


def delete_note(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    note_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT id, title, deleted_at FROM notes WHERE id=?", (note_id,))
    if not current:
        raise CliError("not_found", f"No note with id {note_id}")
    if current[0]["deleted_at"]:
        raise CliError("already_deleted", f"Note {note_id} is already in the trash")
    confirm(ctx, f"Move note {note_id} to trash")
    if ctx.dry_run:
        return preview(ctx, "note.delete", id=note_id, soft_delete=True), f"DRY RUN: would trash note {note_id}"
    update(c, "notes", note_id, {"deleted_at": now_sql(), "updated_at": now_sql()})
    c.commit()
    return {"id": note_id, "deleted_at": True}, f"Note {note_id} moved to trash (recover with note restore)."


def restore_note(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    note_id = parse_id(args.id)
    c = conn(ctx, write=not ctx.dry_run)
    current = rows(c, "SELECT id, deleted_at FROM notes WHERE id=?", (note_id,))
    if not current:
        raise CliError("not_found", f"No note with id {note_id}")
    if not current[0]["deleted_at"]:
        raise CliError("not_deleted", f"Note {note_id} is not in the trash")
    if ctx.dry_run:
        return preview(ctx, "note.restore", id=note_id), f"DRY RUN: would restore note {note_id}"
    update(c, "notes", note_id, {"deleted_at": None, "updated_at": now_sql()})
    c.commit()
    return {"id": note_id, "restored": True}, f"Note {note_id} restored."


def search_notes(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    setattr(args, "query", args.text)
    setattr(args, "include_deleted", args.deleted)
    setattr(args, "only_deleted", False)
    setattr(args, "folder", None)
    setattr(args, "tag", None)
    setattr(args, "limit", args.limit)
    return list_notes(ctx, args)


FOLDER_SELECT = "SELECT id, name, parent_id, builtin, sort_order FROM note_folders"
MAX_FOLDER_DEPTH = 5


def folder_depth(c: Any, folder_id: int | None) -> int:
    depth = 0
    seen: set[int] = set()
    current = folder_id
    while current is not None and current not in seen:
        seen.add(current)
        found = rows(c, "SELECT parent_id FROM note_folders WHERE id=?", (current,))
        if not found:
            break
        depth += 1
        current = found[0]["parent_id"]
    return depth


def note_folder_add(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    name = str(args.name).strip()
    if not name:
        raise CliError("usage_error", "Folder name is required")
    c = conn(ctx, write=not ctx.dry_run)
    parent_id = resolve_folder(c, args.parent) if getattr(args, "parent", None) else None
    if parent_id is None:
        existing = rows(c, FOLDER_SELECT + " WHERE name=? AND parent_id IS NULL ORDER BY id LIMIT 1", (name,))
    else:
        existing = rows(c, FOLDER_SELECT + " WHERE name=? AND parent_id=? ORDER BY id LIMIT 1", (name, parent_id))
    if existing:
        folder = existing[0]
        raise CliError(
            "already_exists",
            f"Note folder already exists: {name}",
            {"id": folder["id"], "folder_id": folder["id"], "folder": folder},
        )
    parent_depth = folder_depth(c, parent_id)
    if parent_depth + 1 > MAX_FOLDER_DEPTH:
        raise CliError(
            "depth_exceeded",
            f"Folder depth would exceed {MAX_FOLDER_DEPTH} levels",
            {"parent_depth": parent_depth, "max_depth": MAX_FOLDER_DEPTH},
        )
    values = {"name": name, "parent_id": parent_id, "sort_order": 0, "builtin": 0}
    virtual = {"id": 0, **values}
    if ctx.dry_run:
        return preview(ctx, "note.folder.add", folder=virtual), f"DRY RUN: would add note folder {name!r}"
    folder_id = insert(c, "note_folders", values)
    c.commit()
    folder = rows(c, FOLDER_SELECT + " WHERE id=?", (folder_id,))[0]
    return {"folder": folder}, f"Created note folder #{folder_id} {name!r}"


def note_folders(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    records = rows(c, FOLDER_SELECT + " ORDER BY id")
    data = {"folders": records, "count": len(records)}
    human = human_table(
        ["ID", "Name", "Parent", "Builtin"],
        [[r["id"], r["name"], r["parent_id"] or "-", "yes" if r["builtin"] else "no"] for r in records],
        "No folders found.",
    )
    return data, human


def note_tags(ctx: Ctx, args: Any) -> tuple[dict[str, Any], str]:
    c = conn(ctx)
    records = rows(c, "SELECT id, name, builtin FROM tags ORDER BY name")
    data = {"tags": records, "count": len(records)}
    human = human_table(
        ["ID", "Name", "Builtin"],
        [[r["id"], r["name"], "yes" if r["builtin"] else "no"] for r in records],
        "No tags found.",
    )
    return data, human
