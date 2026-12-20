"""Argument parsing and dispatch for the xhub CLI."""

from __future__ import annotations

import argparse
import sys
from typing import Any, Callable

from . import __version__
from .core import CliError, emit, emit_error, json_out, resolve_data_root
from .handlers import Ctx, status
from . import notes, todos, misc, search_backup

Handler = Callable[[Ctx, Any], tuple[dict[str, Any], str]]


class JsonArgumentParser(argparse.ArgumentParser):
    """argparse errors become JSON on stdout when --json was requested."""

    def error(self, message: str) -> None:
        if "--json" in sys.argv:
            json_out({"ok": False, "error": {"code": "usage_error", "message": message}})
            raise SystemExit(2)
        super().error(message)


COMMON = argparse.ArgumentParser(add_help=False)
COMMON.add_argument("--json", dest="json_mode", action="store_true", default=argparse.SUPPRESS,
                    help="machine-readable JSON on stdout (errors too)")
COMMON.add_argument("--data-root", default=argparse.SUPPRESS, metavar="PATH",
                    help="override data root (also XHUB_DATA_ROOT)")
COMMON.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS,
                    help="preview a write without changing data")
COMMON.add_argument("--yes", action="store_true", default=argparse.SUPPRESS,
                    help="confirm destructive operations")

HANDLERS: dict[str, Handler] = {
    "status": status,
    "note.list": notes.list_notes,
    "note.show": notes.show_note,
    "note.add": notes.add_note,
    "note.edit": notes.edit_note,
    "note.delete": notes.delete_note,
    "note.restore": notes.restore_note,
    "note.search": notes.search_notes,
    "note.folders": notes.note_folders,
    "note.folder.add": notes.note_folder_add,
    "note.tags": notes.note_tags,
    "todo.list": todos.list_todos,
    "todo.show": todos.show_todo,
    "todo.add": todos.add_todo,
    "todo.edit": todos.edit_todo,
    "todo.done": todos.done_todo,
    "todo.undone": todos.undone_todo,
    "todo.delete": todos.delete_todo,
    "sticky.list": misc.sticky_list,
    "sticky.show": misc.sticky_show,
    "sticky.write": misc.sticky_write,
    "snippet.list": misc.snippet_list,
    "snippet.show": misc.snippet_show,
    "snippet.add": misc.snippet_add,
    "snippet.edit": misc.snippet_edit,
    "snippet.delete": misc.snippet_delete,
    "countdown.list": misc.countdown_list,
    "countdown.add": misc.countdown_add,
    "countdown.delete": misc.countdown_delete,
    "countdown.pause": misc.countdown_pause,
    "countdown.resume": misc.countdown_resume,
    "resource.list": misc.resource_list,
    "resource.add": misc.resource_add,
    "resource.open": misc.resource_open,
    "resource.delete": misc.resource_delete,
    "clipboard.list": misc.clipboard_list,
    "clipboard.show": misc.clipboard_show,
    "clipboard.copy": misc.clipboard_copy,
    "clipboard.clear": misc.clipboard_clear,
    "search": search_backup.global_search,
    "backup": search_backup.backup,
}


def _todo_fields(p: argparse.ArgumentParser, creating: bool) -> None:
    p.add_argument("--description", help="todo body (Markdown)")
    p.add_argument("--description-file", metavar="PATH", help="read body from a UTF-8 file")
    p.add_argument("--due", help="due time: millisecond timestamp or ISO-8601")
    p.add_argument("--remind", help="reminder time: millisecond timestamp or ISO-8601")
    p.add_argument("--quadrant", type=int, choices=(1, 2, 3, 4), help="1 important+urgent ... 4 neither")
    p.add_argument("--priority", type=int, help="legacy priority field (0 default)")
    p.add_argument("--parent", help="parent todo id, or 'root'")
    p.add_argument("--repeat-mode", choices=("once", "daily", "weekly", "monthly", "yearly",
                                             "weekdays", "custom", "interval"))
    p.add_argument("--repeat-every", type=int)
    p.add_argument("--repeat-unit")
    p.add_argument("--repeat-weekdays", type=int, help="bitmask: bit0=Mon ... bit6=Sun")
    p.add_argument("--repeat-month-day", type=int)
    p.add_argument("--repeat-month-nth", type=int)
    p.add_argument("--repeat-end-mode", choices=("never", "until", "count"))
    p.add_argument("--repeat-end-at", help="millisecond timestamp or ISO-8601")
    p.add_argument("--repeat-count", type=int)
    if creating:
        p.add_argument("--pinned", action="store_true", default=False)
        p.add_argument("--tag", action="append", help="tag name (repeatable)")
    else:
        p.add_argument("--title")
        p.add_argument("--pinned", action="store_true", default=None)
        p.add_argument("--unpinned", action="store_true")
        p.add_argument("--clear-due", action="store_true")
        p.add_argument("--clear-remind", action="store_true")
        p.add_argument("--tag", action="append", help=argparse.SUPPRESS)
        p.add_argument("--add-tag", action="append")
        p.add_argument("--remove-tag", action="append")
        p.add_argument("--set-tags", help="comma-separated replacement tag list")


def build_parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(
        prog="xhub",
        description="Operate the local x-hub desktop app data (offline, stdlib only).",
        parents=[COMMON],
    )
    parser.add_argument("--version", action="version", version=f"xhub {__version__}")
    domains = parser.add_subparsers(dest="domain", required=True)

    def domain(name: str, help_text: str) -> argparse.ArgumentParser:
        return domains.add_parser(name, help=help_text, parents=[COMMON])

    status_p = domain("status", "app/data-root/database overview")
    status_p.set_defaults(_key="status")

    note = domain("note", "速记 / notes")
    note_sub = note.add_subparsers(dest="action", required=True)
    p = note_sub.add_parser("list", parents=[COMMON], help="list notes")
    p.add_argument("--folder", help="folder id or name")
    p.add_argument("--tag", help="tag name")
    p.add_argument("--query", help="filter title/content")
    p.add_argument("--include-deleted", action="store_true")
    p.add_argument("--only-deleted", action="store_true")
    p.add_argument("--limit", type=int, default=50)
    p = note_sub.add_parser("show", parents=[COMMON], help="show one note")
    p.add_argument("id")
    p = note_sub.add_parser("add", parents=[COMMON], help="add a note")
    p.add_argument("--title", default="")
    p.add_argument("--content")
    p.add_argument("--content-file", metavar="PATH")
    p.add_argument("--folder", help="folder id or name")
    p.add_argument("--tag", action="append", help="tag name (repeatable)")
    p.add_argument("--source-url", help="clip source URL")
    p = note_sub.add_parser("edit", parents=[COMMON], help="edit a note")
    p.add_argument("id")
    p.add_argument("--title")
    p.add_argument("--content")
    p.add_argument("--content-file", metavar="PATH")
    p.add_argument("--folder")
    p.add_argument("--clear-folder", action="store_true")
    p.add_argument("--source-url")
    p.add_argument("--add-tag", action="append")
    p.add_argument("--remove-tag", action="append")
    p.add_argument("--set-tags", help="comma-separated replacement tag list")
    for name, help_text in (("delete", "soft-delete a note to trash"), ("restore", "restore from trash")):
        p = note_sub.add_parser(name, parents=[COMMON], help=help_text)
        p.add_argument("id")
    p = note_sub.add_parser("search", parents=[COMMON], help="search note titles/content")
    p.add_argument("text")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--deleted", action="store_true", help="include trashed notes")
    folder_p = note_sub.add_parser("folder", parents=[COMMON], help="manage note folders")
    folder_sub = folder_p.add_subparsers(dest="folder_action", required=True)
    p = folder_sub.add_parser("add", parents=[COMMON], help="create a note folder")
    p.add_argument("name")
    p.add_argument("--parent", help="parent folder id or name")
    p.set_defaults(_key="note.folder.add")
    note_sub.add_parser("folders", parents=[COMMON], help="list note folders")
    note_sub.add_parser("tags", parents=[COMMON], help="list note tags")

    todo = domain("todo", "待办 / todos")
    todo_sub = todo.add_subparsers(dest="action", required=True)
    p = todo_sub.add_parser("list", parents=[COMMON], help="list todos")
    p.add_argument("--state", choices=("all", "done", "undone"), default="all")
    p.add_argument("--due", choices=("all", "overdue", "today", "upcoming", "none"), default="all")
    p.add_argument("--tag")
    p.add_argument("--parent", help="parent todo id or 'root'")
    p.add_argument("--query")
    p.add_argument("--limit", type=int, default=50)
    for name, help_text in (("show", "show one todo"), ("done", "complete a todo"),
                            ("undone", "reopen a todo"), ("delete", "delete a todo and its subtasks")):
        p = todo_sub.add_parser(name, parents=[COMMON], help=help_text)
        p.add_argument("id")
    p = todo_sub.add_parser("add", parents=[COMMON], help="add a todo")
    p.add_argument("title")
    _todo_fields(p, creating=True)
    p = todo_sub.add_parser("edit", parents=[COMMON], help="edit a todo")
    p.add_argument("id")
    _todo_fields(p, creating=False)

    sticky = domain("sticky", "桌面便签 (slots 1 and 2)")
    sticky_sub = sticky.add_subparsers(dest="action", required=True)
    sticky_sub.add_parser("list", parents=[COMMON], help="read both stickies")
    p = sticky_sub.add_parser("show", parents=[COMMON], help="read one sticky")
    p.add_argument("slot", choices=("1", "2"))
    p = sticky_sub.add_parser("write", parents=[COMMON], help="write one sticky")
    p.add_argument("slot", choices=("1", "2"))
    p.add_argument("--content")
    p.add_argument("--content-file", metavar="PATH")
    p.add_argument("--force", action="store_true", help="allow overwrite without --yes")

    snippet = domain("snippet", "提示词百宝箱 / snippets")
    snippet_sub = snippet.add_subparsers(dest="action", required=True)
    p = snippet_sub.add_parser("list", parents=[COMMON], help="list snippets")
    p.add_argument("--limit", type=int, default=50)
    p = snippet_sub.add_parser("show", parents=[COMMON], help="show one snippet")
    p.add_argument("id")
    p = snippet_sub.add_parser("add", parents=[COMMON], help="add a snippet")
    p.add_argument("--title", required=True)
    p.add_argument("--content")
    p.add_argument("--content-file", metavar="PATH")
    p.add_argument("--pinned", action="store_true")
    p = snippet_sub.add_parser("edit", parents=[COMMON], help="edit a snippet")
    p.add_argument("id")
    p.add_argument("--title")
    p.add_argument("--content")
    p.add_argument("--content-file", metavar="PATH")
    p.add_argument("--pinned", action=argparse.BooleanOptionalAction, default=None)
    p = snippet_sub.add_parser("delete", parents=[COMMON], help="delete a snippet")
    p.add_argument("id")

    countdown = domain("countdown", "倒计时 / countdowns")
    countdown_sub = countdown.add_subparsers(dest="action", required=True)
    p = countdown_sub.add_parser("list", parents=[COMMON], help="list countdowns")
    p.add_argument("--limit", type=int, default=50)
    p = countdown_sub.add_parser("add", parents=[COMMON], help="add a countdown")
    p.add_argument("--name", required=True)
    p.add_argument("--end-at", required=True, help="millisecond timestamp or ISO-8601")
    p.add_argument("--total-ms", type=int)
    p.add_argument("--repeat-mode", choices=("once", "daily", "interval"), default="once")
    p.add_argument("--interval-minutes", type=int)
    for name, help_text in (("delete", "delete a countdown"), ("pause", "pause a countdown"),
                            ("resume", "resume a countdown")):
        p = countdown_sub.add_parser(name, parents=[COMMON], help=help_text)
        p.add_argument("id")

    resource = domain("resource", "速达 / quick launch resources")
    resource_sub = resource.add_subparsers(dest="action", required=True)
    p = resource_sub.add_parser("list", parents=[COMMON], help="list resources")
    p.add_argument("--kind", choices=("app", "web", "file"))
    p.add_argument("--limit", type=int, default=50)
    p = resource_sub.add_parser("add", parents=[COMMON], help="add a resource")
    p.add_argument("--kind", required=True, choices=("app", "web", "file"))
    p.add_argument("--name", required=True)
    p.add_argument("--target", required=True, help="app path, URL or file path")
    p.add_argument("--args", help="arguments (app resources only)")
    p.add_argument("--category")
    p.add_argument("--description")
    p.add_argument("--remark")
    p.add_argument("--remark-label")
    p.add_argument("--sort-order", type=int)
    for name, help_text in (("open", "open with macOS open"), ("delete", "delete a resource")):
        p = resource_sub.add_parser(name, parents=[COMMON], help=help_text)
        p.add_argument("id")

    clipboard = domain("clipboard", "剪贴板历史")
    clipboard_sub = clipboard.add_subparsers(dest="action", required=True)
    p = clipboard_sub.add_parser("list", parents=[COMMON], help="list clipboard history")
    p.add_argument("--limit", type=int, default=50)
    for name, help_text in (("show", "show an entry"), ("copy", "copy an entry with pbcopy")):
        p = clipboard_sub.add_parser(name, parents=[COMMON], help=help_text)
        p.add_argument("id")
    p = clipboard_sub.add_parser("clear", parents=[COMMON], help="delete clipboard history")
    p.add_argument("--include-pinned", action="store_true", help="also delete pinned entries")

    p = domain("search", "global search across notes/todos/resources")
    p.add_argument("text")
    p.add_argument("--scope", help="comma-separated: notes,todos,resources")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--deleted", action="store_true", help="include trashed notes")
    p.set_defaults(_key="search")

    p = domain("backup", "consistent SQLite online backup")
    p.add_argument("--output", metavar="PATH", help="destination (default: <data-root>/backups/)")
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(_key="backup")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    for name, default in (("json_mode", False), ("data_root", None),
                          ("dry_run", False), ("yes", False)):
        if not hasattr(args, name):
            setattr(args, name, default)
    command = getattr(args, "_key", None)
    if command is None:
        command = f"{args.domain}.{args.action}"
    root = resolve_data_root(args.data_root)
    from .core import db_path_for
    content_commands = {"note.add", "note.edit", "sticky.write", "snippet.add", "snippet.edit"}
    stdin_text = None
    if command in content_commands and not sys.stdin.isatty():
        stdin_text = sys.stdin.read()
    ctx = Ctx(
        json_mode=args.json_mode,
        dry_run=args.dry_run,
        yes=args.yes,
        root=root,
        db_path=db_path_for(root),
        stdin_text=stdin_text,
        command=command,
    )
    try:
        handler = HANDLERS[command]
        data, human = handler(ctx, args)
        emit(ctx, command, data, human)
        return 0
    except CliError as exc:
        emit_error(exc, ctx.json_mode, command)
        return 1
    except Exception as exc:  # unexpected errors also obey --json
        wrapped = CliError("internal_error", f"{type(exc).__name__}: {exc}")
        emit_error(wrapped, ctx.json_mode, command)
        return 1
