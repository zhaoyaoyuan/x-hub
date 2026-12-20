---
name: x-hub-cli
description: Drive the local x-hub desktop app data through the `xhub` CLI. Use when the user asks to add/read/search/backup 速记/笔记/notes, 待办/todos, 桌面便签/stickies, 提示词百宝箱/snippets, 倒计时/countdowns, 速达/quick-launch resources, 剪贴板/clipboard history, global search or backups, or mentions x-hub app data on macOS. Also triggers on "xhub", "x-hub notes", "x-hub todos", "check my x-hub data", "back up x-hub". Never uploads data or touches secrets.
---

# xhub CLI skill

`xhub` is an offline Python CLI for the local x-hub (v0.11.0) SQLite database on macOS. It does not use the network, keychain, or API keys, and it never starts/stops the app.

## Quick start

```sh
xhub status                         # app running?, data root, DB, row counts, versions
xhub --json status
xhub note list                      # readable by default
xhub --json note list --limit 20    # machine-readable for agents
xhub note add --title 'Meeting' --content '# Notes' --tag work
xhub todo add 'Ship release' --due 2030-01-01T09:00:00 --quadrant 1
xhub --json todo list --state undone --due overdue
xhub search 'roadmap'
xhub backup --dry-run
```

Always use `--json` when parsing output. Every command returns:

```json
{"ok": true, "command": "note.list", "data": {...}}
```

Errors use the same stream with a non-zero exit:

```json
{"ok": false, "error": {"code": "confirmation_required", "message": "..."}}
```

## Which command to use

| User request | Command |
| --- | --- |
| 记一条速记/笔记、Markdown、剪藏 | `xhub note add` (content via `--content`, `--content-file`, or stdin) |
| 找/看/改笔记 | `xhub note list` / `show` / `edit` / `search` |
| 删笔记、回收站 | `xhub note delete --yes` (soft delete) / `note restore` |
| 文件夹/标签 | `xhub note folders` / `note tags` |
| 待办、截止、提醒、四象限、置顶、子任务、周期 | `xhub todo add/edit/list/show/done/undone` |
| 按状态/到期/标签筛待办 | `xhub todo list --state undone --due overdue --tag work` |
| 桌面便签（两个槽位） | `xhub sticky show 1` / `sticky write 1 --content ...` |
| 提示词百宝箱 | `xhub snippet add/list/show/edit/delete` |
| 倒计时（毫秒或 ISO-8601） | `xhub countdown add/list/pause/resume/delete` |
| 速达：应用/网页/文件 | `xhub resource list/add/open` (`open` calls macOS `open`) |
| 剪贴板历史 | `xhub clipboard list/show/copy/clear` |
| 全局跨笔记/待办/速达查找 | `xhub search <text> [--scope notes,todos,resources]` |
| 备份数据库 | `xhub backup [--output PATH]` (SQLite online backup) |

Full flag table: `references/commands.md`. Runtime help: `xhub --help`, `xhub <domain> --help`.

## Rules for agents

1. **Read before write.** Run `xhub --json status` or the relevant `list` first; use the returned `id` for edits.
2. **JSON mode.** Add `--json` for any programmatic use; check `ok` and `error.code`. Never parse human output.
3. **Destructive ops need confirmation.** `delete`, `clipboard clear`, sticky overwrites, and backup overwrites require `--yes`. Show a `--dry-run` preview first when the user has not explicitly confirmed.
4. **Prefer safe deletes.** `note delete` is soft-deletable via `note restore`; `todo delete` cascades to subtasks; `clipboard clear` skips pinned entries unless `--include-pinned`.
5. **App cache.** The app keeps in-memory state. Changes may not appear in the UI immediately; refresh or restart the app yourself if needed. Never edit a note the UI is currently saving. On `database locked`, wait and retry. Never kill or restart the app from the CLI.
6. **Overrides.** Use `--data-root PATH` or `XHUB_DATA_ROOT` when the app uses a custom data root; `xhub status` reports the resolved path and mode. Default on macOS: `~/Library/Application Support/x-hub`.
7. **Scope.** Local data only. Do not read API keys/keychain/secrets, do not upload anything, do not modify `/Applications/x-hub.app`.

## Examples

```sh
# Capture a note from a file, then tag it
xhub note add --title 'Spec' --content-file ./spec.md --tag work
xhub --json note list --tag work

# Find and complete overdue todos
xhub --json todo list --state undone --due overdue
xhub todo done 42

# Write sticky slot 1 (overwrite needs --yes)
xhub sticky write 1 --content 'Call Alex at 10:00' --yes

# Copy a clipboard entry, then clear unpinned history
xhub clipboard copy 17
xhub clipboard clear --dry-run
xhub clipboard clear --yes

# Back up before a batch of edits
xhub backup --output ~/backups/xhub-$(date +%Y%m%d).db
```

## Troubleshooting

- **命令找不到 / command not found**: `command -v xhub` should be `/Users/zhaoyaoyuan/.local/bin/xhub`; recreate with `ln -sf /Users/zhaoyaoyuan/workspace/x-hub-cli/xhub ~/.local/bin/xhub` and ensure `~/.local/bin` is on `PATH`.
- **数据不对 / wrong data**: run `xhub status` and compare `data_root` with x-hub's Settings → data path; pass `--data-root` or set `XHUB_DATA_ROOT`. If the UI still shows old data, refresh/restart the app.
- **locked / database is locked**: the app is saving; wait a moment and retry. Do not kill the app.
- **confirmation_required**: re-run with `--yes`, or use `--dry-run` for a preview.
- **db_missing**: wrong data root; check `data_path.json` under `~/Library/Application Support/x-hub`.
