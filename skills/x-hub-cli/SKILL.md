---
name: x-hub-cli
description: Drive the local x-hub desktop app data through the `xhub` CLI. Use when the user asks to add/read/search/backup 速记/笔记/notes, organize 笔记文件夹/目录层级/folders, 待办/todos, 桌面便签/stickies, 提示词百宝箱/snippets, 倒计时/countdowns, 速达/quick-launch resources, 剪贴板/clipboard history, global search or backups, or mentions x-hub app data on macOS. Also triggers on "xhub", "x-hub notes", "x-hub todos", "check my x-hub data", "back up x-hub". Never uploads data or touches secrets.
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
| 文件夹/标签 | `xhub note folders` / `note folder add <name> [--parent <id|name>]` / `note tags` |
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

## 维护速记目录层级 (folder hierarchy)

笔记用 `note_folders` 表组织成一棵树：顶层文件夹是第 1 层，`--parent` 指向父文件夹；**从顶层算深度不要超过 5 层**（CLI 会返回 `depth_exceeded` 错误，不会创建）。

现有约定（按内容类型分，不要一股脑塞进一个文件夹）：

```
剪藏/                         ← 内置(builtin)
抖音采集/                     ← 第 1 层
├── 科技AI/                   ← 第 2 层
├── 财经投资/
├── 社会热点/
├── 生活实用/
├── 美食旅行/
├── 影视娱乐/
└── 其他/
```

- 先看树：`xhub --json note folders`（看 `parent_id` 判断层级；`builtin:1` 是内置文件夹，别删）。
- 创建子文件夹：`xhub --json note folder add '<名称>' --parent '<父名称或ID>'`。同名同级会返回 `already_exists`，其 `error.id` / `error.folder_id` 就是已有文件夹——**直接复用这个 id，不要重复创建**。
- 归档笔记：`xhub note add ... --folder '<名称或ID>'`；已有笔记用 `xhub note edit <id> --folder '<名称或ID>'` 移动。
- 逐层建、逐层校验：只有确有细分价值时才建第 3–5 层（如 `抖音采集/科技AI/大模型`），否则停在第 2 层固定子类；未知内容进 `其他`。
- 需要清空文件夹归属用 `xhub note edit <id> --clear-folder`；CLI 没有删文件夹命令，别直接改库。

## Rules for agents

1. **Read before write.** Run `xhub --json status` or the relevant `list` first; use the returned `id` for edits.
2. **JSON mode.** Add `--json` for any programmatic use; check `ok` and `error.code`. Never parse human output.
3. **Destructive ops need confirmation.** `delete`, `clipboard clear`, sticky overwrites, and backup overwrites require `--yes`. Show a `--dry-run` preview first when the user has not explicitly confirmed.
4. **Prefer safe deletes.** `note delete` is soft-deletable via `note restore`; `todo delete` cascades to subtasks; `clipboard clear` skips pinned entries unless `--include-pinned`.
5. **App cache.** The app keeps in-memory state. Changes may not appear in the UI immediately; refresh or restart the app yourself if needed. Never edit a note the UI is currently saving. On `database locked`, wait and retry. Never kill or restart the app from the CLI.
6. **Overrides.** Use `--data-root PATH` or `XHUB_DATA_ROOT` when the app uses a custom data root; `xhub status` reports the resolved path and mode. Default on macOS: `~/Library/Application Support/x-hub`.
7. **Scope.** Local data only. Do not read API keys/keychain/secrets, do not upload anything, do not modify `/Applications/x-hub.app`.
8. **Folder hygiene.** Check `xhub --json note folders` before creating folders; reuse the id from `already_exists`; keep depth ≤ 5 and file notes into a content-type subfolder rather than dumping everything in one place.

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

# Create a nested folder tree (root = level 1, max depth 5)
xhub --json note folder add '抖音采集'
xhub --json note folder add '科技AI' --parent '抖音采集'

# Capture a Douyin share into a note via the douyin skill (auto-files into 抖音采集/<类别>)
bash ~/.agents/skills/douyin-content-capture/scripts/run.sh "https://v.douyin.com/xxxxx/"
xhub --json note list --tag 抖音 --limit 5
# Use --no-xhub on the capture command to skip writing the note
```

## Troubleshooting

- **命令找不到 / command not found**: `command -v xhub` should be `/Users/zhaoyaoyuan/.local/bin/xhub`; recreate with `ln -sf /Users/zhaoyaoyuan/workspace/x-hub-cli/xhub ~/.local/bin/xhub` and ensure `~/.local/bin` is on `PATH`.
- **数据不对 / wrong data**: run `xhub status` and compare `data_root` with x-hub's Settings → data path; pass `--data-root` or set `XHUB_DATA_ROOT`. If the UI still shows old data, refresh/restart the app.
- **locked / database is locked**: the app is saving; wait a moment and retry. Do not kill the app.
- **confirmation_required**: re-run with `--yes`, or use `--dry-run` for a preview.
- **db_missing**: wrong data root; check `data_path.json` under `~/Library/Application Support/x-hub`.
