# xhub CLI

Offline command-line access to the local [x-hub](https://github.com/dckxx/x-hub) desktop app data (v0.11.0). Python 3 standard library only, no pip dependencies, no network calls, no keychain/secret access.

## Install

```sh
cd /Users/zhaoyaoyuan/workspace/x-hub-cli
chmod +x xhub
mkdir -p ~/.local/bin
ln -sf "$PWD/xhub" ~/.local/bin/xhub
command -v xhub        # -> /Users/zhaoyaoyuan/.local/bin/xhub
xhub --help
```

Works with Python 3.9+ (tested on 3.13). Nothing is installed system-wide; the executable imports its sibling `xhub_cli/` package.

## Data root

Resolution follows `src-tauri/src/paths.rs` and can be overridden:

1. `--data-root PATH`
2. `XHUB_DATA_ROOT=/path/to/data`
3. Portable marker next to the app executable (`/Applications/x-hub.app/Contents/MacOS/portable`) → `<app-dir>/data`
4. `data_path.json` inside `~/Library/Application Support/x-hub` (absolute path, non-default)
5. Default `~/Library/Application Support/x-hub`

The database is `<data-root>/app.db`. `xhub status` prints the resolved root and its mode. Set `XHUB_APP_DIR` if the app bundle lives elsewhere and you need portable detection.

## Commands

| Domain | Commands |
| --- | --- |
| `status` | app/PID, data root mode, DB path/size, WAL, row counts, versions |
| `note` | `list`, `show`, `add`, `edit`, `delete` (soft), `restore`, `search`, `folders`, `folder add`, `tags` |
| `todo` | `list`, `show`, `add`, `edit`, `done`, `undone`, `delete`; filters `--state`, `--due`, `--tag`, `--parent` |
| `sticky` | `list`, `show`, `write` (slots 1/2) |
| `snippet` | `list`, `show`, `add`, `edit`, `delete` (提示词百宝箱) |
| `countdown` | `list`, `add`, `delete`, `pause`, `resume` (times in ms or ISO-8601) |
| `resource` | `list`, `add`, `open`, `delete` (速达) |
| `clipboard` | `list`, `show`, `copy` (pbcopy), `clear` |
| `search` | global search across notes/todos/resources |
| `backup` | consistent SQLite online backup |

Every command supports `--json`, `--data-root`, `--dry-run`, and `--yes` in any position. Run `xhub <domain> --help` for the full flag list.

## Examples

```sh
xhub status
xhub --json status
xhub note list --tag work --limit 20
xhub note show 12
xhub note add --title 'Meeting' --content-file ./meeting.md --tag work
printf '# Quick note' | xhub note add --title 'From stdin'
xhub note edit 12 --title 'Renamed' --add-tag later
xhub note folder add '抖音采集'
xhub note folder add '科技AI' --parent '抖音采集'   # max depth 5 (root = 1)
xhub note folders
xhub note delete 12 --yes          # soft delete; xhub note restore 12
xhub todo add 'Ship release' --due 2030-01-01T09:00:00 --quadrant 1 --tag work
xhub --json todo list --state undone --due overdue
xhub todo done 7
xhub sticky show 1
xhub sticky write 1 --content 'Buy milk' --yes
xhub snippet add --title 'TL;DR' --content 'Summarize in 3 bullets'
xhub countdown add --name 'Standup' --end-at 2030-01-01T09:00:00 --repeat-mode daily --interval-minutes 1440
xhub resource list --kind web
xhub resource open 3
xhub clipboard list
xhub clipboard copy 5
xhub clipboard clear --yes
xhub search 'roadmap' --scope notes,todos
xhub backup --output ~/backups/xhub-app.db
xhub backup --dry-run
```

Timestamps accept either raw millisecond integers (upstream format) or ISO-8601 strings; naive ISO times are interpreted in local time.

## JSON and safety

Success envelopes are `{"ok": true, "command": "...", "data": {...}}`. Errors go to **stdout** as `{"ok": false, "error": {"code": "...", "message": "..."}}` with a non-zero exit status, so agents can parse one stream. Keys are sorted and output is UTF-8.

Destructive actions (`delete`, `clear`, overwrites, backup overwrite) require `--yes`; `--dry-run` prints a preview and changes nothing. `note delete` is a soft delete (upstream `deleted_at`) and is recoverable with `note restore`. `todo delete` cascades to subtasks. `clipboard clear` deletes history rows only; existing image snapshot files are not removed.

Reads use SQLite `mode=ro`; writes use short WAL connections with a busy timeout. The app may keep its own in-memory state: if a change is not visible in the UI, refresh or restart the app yourself. Never edit a note the UI is currently saving; on `database locked`, retry after the app finishes. This CLI never starts, stops, or kills the app.

## Tests

```sh
python3 -m unittest discover -s /Users/zhaoyaoyuan/workspace/x-hub-cli/tests
```

Tests create a throwaway SQLite database in a temporary directory and never write to the live app database.

## Agent skill

The user-level skill at `~/.agents/skills/x-hub-cli/SKILL.md` teaches agents when to use which command. It is also linked at `~/.pi/agent/skills/x-hub-cli` for this pi harness.
