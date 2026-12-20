"""Shared core: data-root resolution, SQLite access, output and helpers.

Only the Python standard library is used. No keys, keychain entries or network
calls are ever read or made.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import __version__

APP_BUNDLE_MAC = Path("/Applications/x-hub.app")
BOOTSTRAP_FILE = "data_path.json"
PORTABLE_MARKER = "portable"
PORTABLE_DATA_DIR = "data"
DB_NAME = "app.db"


class CliError(Exception):
    """Expected error with a stable machine-readable code."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True)
class DataRoot:
    path: Path
    mode: str
    source: str
    anchor: Path
    portable_marker: Path | None = None


def default_anchor() -> Path:
    """Fixed anchor directory that holds data_path.json (mirrors upstream paths.rs)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "x-hub"
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
        return Path(base) / "x-hub"
    return Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "x-hub"


def _candidate_app_dirs(anchor: Path) -> list[Path]:
    dirs: list[Path] = []
    env_dir = os.environ.get("XHUB_APP_DIR")
    if env_dir:
        dirs.append(Path(env_dir).expanduser())
    if sys.platform == "darwin":
        dirs.append(APP_BUNDLE_MAC / "Contents" / "MacOS")
        dirs.append(anchor)
    return [d for d in dirs if d.is_dir()]


def _read_bootstrap(path: Path) -> Path | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return None
    if not raw:
        return None
    candidate = Path(raw).expanduser()
    return candidate if candidate.is_absolute() else None


def resolve_data_root(explicit: str | None = None) -> DataRoot:
    """Resolve the data root.

    Priority: --data-root > XHUB_DATA_ROOT > portable marker > data_path.json
    override > default anchor. The bootstrap file is read but never written.
    """
    anchor = default_anchor()
    if explicit:
        return DataRoot(Path(explicit).expanduser().absolute(), "cli-override", "--data-root", anchor)
    env = os.environ.get("XHUB_DATA_ROOT")
    if env:
        return DataRoot(Path(env).expanduser().absolute(), "env", "XHUB_DATA_ROOT", anchor)

    for directory in _candidate_app_dirs(anchor):
        marker = directory / PORTABLE_MARKER
        if marker.exists():
            return DataRoot(
                (directory / PORTABLE_DATA_DIR).absolute(), "portable", str(marker), anchor, marker
            )

    bootstrap = anchor / BOOTSTRAP_FILE
    recorded = _read_bootstrap(bootstrap)
    if recorded is not None and recorded != anchor:
        return DataRoot(recorded.absolute(), "custom", str(bootstrap), anchor)
    return DataRoot(anchor.absolute(), "default", str(anchor), anchor)


def db_path_for(root: DataRoot) -> Path:
    return root.path / DB_NAME


def require_db(path: Path) -> None:
    if not path.is_file():
        raise CliError("db_missing", f"Database not found: {path}", {"db_path": str(path)})


def connect(path: Path, write: bool = False) -> sqlite3.Connection:
    require_db(path)
    if write:
        conn = sqlite3.connect(str(path), timeout=10)
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA foreign_keys=ON")
    else:
        uri = f"file:{path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        conn.execute("PRAGMA busy_timeout=10000")
    conn.row_factory = sqlite3.Row
    return conn


def rows(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    except sqlite3.Error as exc:
        raise CliError("sqlite_error", f"Query failed: {exc}") from exc


def row(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
    found = rows(conn, sql, params)
    return found[0] if found else None


def require_row(conn: sqlite3.Connection, table: str, item_id: int) -> dict[str, Any]:
    found = row(conn, f'SELECT * FROM "{table}" WHERE id = ?', (item_id,))
    if found is None:
        raise CliError("not_found", f"No {table.rstrip('s')} with id {item_id}")
    return found


def columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in rows(conn, f'PRAGMA table_info("{table}")')}


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    found = row(
        conn,
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (table,),
    )
    return found is not None


def count(conn: sqlite3.Connection, table: str, where: str = "", params: Sequence[Any] = ()) -> int:
    if not table_exists(conn, table):
        return 0
    sql = f'SELECT COUNT(*) AS n FROM "{table}"'
    if where:
        sql += f" WHERE {where}"
    return int(row(conn, sql, params)["n"])


def execute(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
    try:
        return conn.execute(sql, params)
    except sqlite3.Error as exc:
        code = "database_locked" if "locked" in str(exc).lower() else "sqlite_error"
        raise CliError(code, f"Write failed: {exc}") from exc


def insert(conn: sqlite3.Connection, table: str, values: dict[str, Any]) -> int:
    keys = list(values)
    placeholders = ", ".join("?" for _ in keys)
    sql = f'INSERT INTO "{table}" ({", ".join(keys)}) VALUES ({placeholders})'
    cur = execute(conn, sql, [values[k] for k in keys])
    return int(cur.lastrowid)


def update(conn: sqlite3.Connection, table: str, item_id: int, values: dict[str, Any]) -> None:
    if not values:
        return
    sets = ", ".join(f"{k}=?" for k in values)
    execute(
        conn,
        f'UPDATE "{table}" SET {sets} WHERE id=?',
        [*values.values(), item_id],
    )


def parse_id(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise CliError("bad_id", f"Invalid id: {value}") from exc
    if parsed <= 0:
        raise CliError("bad_id", f"Id must be positive: {value}")
    return parsed


def now_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def now_sql() -> str:
    """SQLite-compatible timestamp: YYYY-MM-DD HH:MM:SS.mmm (UTC, like strftime('now'))."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}"


def parse_time(value: str | None) -> int | None:
    """Accept a raw millisecond timestamp or an ISO-8601 date/time string."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text)
    candidate = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise CliError(
            "bad_time", f"Invalid time {value!r}: use milliseconds or ISO-8601"
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return int(parsed.timestamp() * 1000)


def format_time(value: int | None) -> str | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000).astimezone().isoformat(timespec="seconds")


def read_content(content: str | None, content_file: str | None, stdin_text: str | None) -> str | None:
    """Resolve text content: --content > --content-file > piped stdin."""
    if content is not None:
        return content
    if content_file:
        try:
            return Path(content_file).expanduser().read_text(encoding="utf-8")
        except OSError as exc:
            raise CliError("file_error", f"Cannot read content file: {exc}") from exc
    # An empty inherited stdin is not an explicit instruction to overwrite content.
    return stdin_text if stdin_text else None


def confirm(ctx: Any, action: str) -> None:
    if ctx.dry_run:
        return
    if not ctx.yes:
        raise CliError(
            "confirmation_required",
            f"{action} is destructive. Re-run with --yes to confirm, or --dry-run to preview.",
        )


def json_out(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def emit(ctx: Any, command: str, data: dict[str, Any], human: str | Iterable[str]) -> None:
    if ctx.json_mode:
        json_out({"ok": True, "command": command, "data": data})
    else:
        text = human if isinstance(human, str) else "\n".join(human)
        sys.stdout.write(text + "\n")


def emit_error(error: CliError, json_mode: bool, command: str | None = None) -> None:
    if json_mode:
        payload: dict[str, Any] = {
            "ok": False,
            "error": {"code": error.code, "message": error.message, **error.details},
        }
        if command:
            payload["command"] = command
        json_out(payload)
    else:
        sys.stderr.write(f"xhub: {error.message}\n")
        if error.details:
            sys.stderr.write(
                "xhub: " + json.dumps(error.details, ensure_ascii=False, sort_keys=True) + "\n"
            )


def human_table(headers: Sequence[str], records: Sequence[Sequence[Any]], empty: str) -> str:
    if not records:
        return empty
    cells = [[str(v) if v is not None else "" for v in r] for r in records]
    widths = [len(h) for h in headers]
    for record in cells:
        for i, value in enumerate(record):
            widths[i] = max(widths[i], len(value))
    lines = ["  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip()]
    lines.append("  ".join("-" * widths[i] for i in range(len(headers))).rstrip())
    lines.extend("  ".join(v.ljust(widths[i]) for i, v in enumerate(record)).rstrip() for record in cells)
    return "\n".join(lines)


def app_processes() -> list[int]:
    """Best-effort detection of the running x-hub app. Never starts/stops it."""
    try:
        if sys.platform == "darwin":
            result = subprocess.run(
                ["pgrep", "-fl", str(APP_BUNDLE_MAC / "Contents" / "MacOS" / "x-hub")],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        else:
            result = subprocess.run(
                ["pgrep", "-x", "x-hub"], capture_output=True, text=True, timeout=3, check=False
            )
    except (OSError, subprocess.SubprocessError):
        return []
    pids: list[int] = []
    for line in result.stdout.splitlines():
        match = re.match(r"\s*(\d+)\b", line)
        if match:
            pids.append(int(match.group(1)))
    return pids


def app_version() -> str | None:
    info = APP_BUNDLE_MAC / "Contents" / "Info.plist"
    if not info.is_file() or sys.platform != "darwin":
        return None
    for command in (
        ["/usr/libexec/PlistBuddy", "-c", "Print :CFBundleShortVersionString", str(info)],
        ["/usr/bin/plutil", "-extract", "CFBundleShortVersionString", "raw", "-o", "-", str(info)],
    ):
        if not Path(command[0]).exists():
            continue
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=3, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        value = result.stdout.strip()
        if result.returncode == 0 and value:
            return value
    return None


def version_info() -> dict[str, Any]:
    return {
        "cli": __version__,
        "app": app_version(),
        "python": sys.version.split()[0],
    }


def preview(ctx: Any, action: str, **details: Any) -> dict[str, Any]:
    return {"dry_run": True, "action": action, **details}


def open_target(target: str, args: str | None = None, kind: str = "app") -> None:
    """Open an app/web/file with the macOS opener, mirroring upstream semantics.

    App bundles with arguments use `open <target> --args ...`; web/file targets
    are passed straight to `open` without arguments.
    """
    if sys.platform != "darwin":
        raise CliError("unsupported_platform", "resource open is only implemented on macOS")
    command = ["open", target]
    if kind == "app" and args and args.strip():
        command.append("--args")
        command.extend(args.split())
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=False)
    except OSError as exc:
        raise CliError("open_failed", f"Could not run open: {exc}") from exc
    if result.returncode != 0:
        raise CliError(
            "open_failed",
            result.stderr.strip() or f"open exited with status {result.returncode}",
        )


def copy_to_clipboard(text: str) -> None:
    if sys.platform != "darwin":
        raise CliError("unsupported_platform", "clipboard copy is only implemented on macOS")
    try:
        result = subprocess.run(["pbcopy"], input=text, text=True, timeout=10, check=False)
    except OSError as exc:
        raise CliError("clipboard_failed", f"Could not run pbcopy: {exc}") from exc
    if result.returncode != 0:
        raise CliError("clipboard_failed", "pbcopy failed")
