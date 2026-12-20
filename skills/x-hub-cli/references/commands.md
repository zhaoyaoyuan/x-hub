# xhub command reference

Global flags (any position): `--json`, `--data-root PATH`, `--dry-run`, `--yes`. `--version` prints versions.

## status

```sh
xhub status
xhub --json status
```

Returns `app_running`, `app_pids`, `data_root`, `data_root_mode`, `data_root_source`, `db_path`, `db_exists`, `db_size_bytes`, `wal_exists`, row `counts`, and `versions` (`cli`, `app`, `python`).

## note

| Command | Key flags |
| --- | --- |
| `note list` | `--folder ID|NAME`, `--tag NAME`, `--query TEXT`, `--include-deleted`, `--only-deleted`, `--limit N` |
| `note show ID` | full note + folder/tags/content |
| `note add` | `--title`, `--content`, `--content-file PATH`, stdin, `--folder`, `--tag` (repeatable), `--source-url` |
| `note edit ID` | `--title`, `--content`, `--content-file`, stdin, `--folder`, `--clear-folder`, `--source-url`, `--add-tag`, `--remove-tag`, `--set-tags` |
| `note delete ID` | soft delete; needs `--yes` |
| `note restore ID` | clears `deleted_at` |
| `note search TEXT` | `--limit`, `--deleted` |
| `note folder add NAME` | `--parent ID|NAME`; creates a folder, returns `data.folder`; repeated name under same parent gives `already_exists` with `error.id`; max depth 5 (root = 1) |
| `note folders` | folder tree rows |
| `note tags` | tag rows |

## todo

| Command | Key flags |
| --- | --- |
| `todo list` | `--state all|done|undone`, `--due all|overdue|today|upcoming|none`, `--tag`, `--parent ID|root`, `--query`, `--limit` |
| `todo show ID` | full row + tags + subtasks |
| `todo add TITLE` | `--description`, `--description-file`, `--due`, `--remind`, `--quadrant 1-4`, `--priority`, `--pinned`, `--parent`, `--tag`, repeat fields |
| `todo edit ID` | same optional fields, plus `--unpinned`, `--clear-due`, `--clear-remind`, `--add-tag`, `--remove-tag`, `--set-tags` |
| `todo done ID` / `todo undone ID` | toggles `done`, `completed_at`, `version` |
| `todo delete ID` | hard delete; cascades subtasks; needs `--yes` |

Repeat fields: `--repeat-mode once|daily|weekly|monthly|yearly|weekdays|custom|interval`, `--repeat-every`, `--repeat-unit`, `--repeat-weekdays` (bitmask), `--repeat-month-day`, `--repeat-month-nth`, `--repeat-end-mode never|until|count`, `--repeat-end-at`, `--repeat-count`. Repeat scheduling (next occurrence) is still computed by the app; the CLI only writes the fields.

## sticky

`sticky list`, `sticky show 1|2`, `sticky write 1|2 --content ... | --content-file ... | stdin [--force]`. Overwriting a non-empty slot needs `--yes` unless `--force`.

## snippet

`snippet list [--limit]`, `snippet show ID`, `snippet add --title --content`, `snippet edit ID [--title] [--content] [--pinned/--no-pinned]`, `snippet delete ID --yes`.

## countdown

`countdown list [--limit]`, `countdown add --name --end-at [--total-ms] [--repeat-mode once|daily|interval] [--interval-minutes]`, `countdown pause ID`, `countdown resume ID`, `countdown delete ID --yes`. Times are millisecond timestamps or ISO-8601; `pause` on `once` freezes remaining ms, `resume` shifts `end_at`.

## resource

`resource list [--kind app|web|file] [--limit]`, `resource add --kind --name --target [--args] [--category] [--description] [--remark] [--remark-label] [--sort-order]`, `resource open ID` (macOS `open <target> --args ...` for app bundles), `resource delete ID --yes`. `open` updates `last_launched_at` unless `--dry-run`.

## clipboard

`clipboard list [--limit]`, `clipboard show ID`, `clipboard copy ID` (text only, pbcopy), `clipboard clear [--include-pinned] --yes`. Clearing deletes history rows only; image snapshot files are not removed. `--dry-run` previews the count.

## search / backup

`search TEXT [--scope notes,todos,resources] [--limit N] [--deleted]`.

`backup [--output PATH] [--overwrite] [--yes] [--dry-run]`. Default destination is `<data-root>/backups/app.db.YYYYmmdd-HHMMSS.db`; uses `sqlite3.Connection.backup()` for a consistent snapshot.

## Output contract

Success: `{"ok": true, "command": "note.list", "data": {...}}`.
Error: `{"ok": false, "command": "...", "error": {"code": "...", "message": "..."}}` on stdout with non-zero exit. Common codes: `confirmation_required`, `not_found`, `already_deleted`, `database_locked`, `usage_error`, `db_missing`, `bad_time`, `bad_id`, `already_exists`.
