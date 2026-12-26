# CLI 的 JSON 契约

图形界面 (gui/) 只通过 `hako <命令> --json` 读写, 不读数据仓库和状态文件. 字段只增不改名; 时间都是带时区的 ISO 8601; 命令失败时 stdout 仍是一个 JSON 对象 `{"error": "<中文说明>", "code": <退出码>}`

## hako status --json

```json
{"data_dir": "/home/hx/.local/share/hako/data", "remote": "git@github.com:<owner>/hx-hako-data.git",
 "head": {"sha": "abc1234", "date": "...", "subject": "capture rog 2026-12-26T21:00+08:00"},
 "newest_good": {"tag": "good/20261224-2100-abc1234", "sha": "abc1234", "date": "..."},
 "paused": false, "paused_reason": "",
 "tracked": [{"sha": "def5678", "captured_at": "...", "healthy_boots": 2, "needed_boots": 3, "good_after": "..."}],
 "timers": {"auto": true},
 "last_auto": {"at": "...", "result": "captured", "detail": "3 项有变化"}}
```

`head`, `newest_good`, `last_auto` 没有时为 null; `last_auto.result` 取 captured / unchanged / skipped / failed

## hako history --json [-n 30]

```json
[{"sha": "abc1234", "date": "...", "subject": "...", "host": "rog", "state": "good",
  "tags": ["good/20261224-2100-abc1234"], "changed": ["vscode-user", "kde-look"]}]
```

新到旧; `state` 取 good / suspect / candidate (还在攒健康启动) / plain (已出跟踪窗口但没拿到 good)

## hako doctor --json

```json
{"level": "warn", "checked_at": "...",
 "checks": [{"id": "nvidia-module", "title": "NVIDIA 内核模块与用户态版本一致", "level": "ok",
             "detail": "nvidia 570.x 已加载, nvidia-utils 570.x", "fix": ""}]}
```

`level` 取 ok / warn / fail / skip; 顶层 `level` 是各项最差的那个 (skip 不算)

## hako capture --json [--dry-run] [--only M]

```json
{"dry_run": true, "commit": null,
 "items": [{"id": "vscode-user", "module": "vscode", "files": 8, "bytes": 15401,
            "secrets": ["settings.json: secret-field"], "skipped": [], "changed": true}]}
```

## hako restore --dry-run --json [--at REV | --latest] [--only M]

```json
{"rev": "good/20261224-2100-abc1234", "sha": "abc1234",
 "steps": [{"id": "packages", "module": "packages", "action": "安装 72 个包", "required": true},
           {"id": "item:vscode-user", "module": "vscode", "action": "写入 8 个文件, 替换 2 个", "required": true}]}
```

## hako auto --json

```json
{"result": "captured", "doctor_level": "ok", "health": "boot counted", "commit": "abc1234", "detail": ""}
```

`result` 与 `last_auto.result` 同一组取值

## hako ack --json, hako install-timer --json

`{"ok": true, "detail": "..."}`
