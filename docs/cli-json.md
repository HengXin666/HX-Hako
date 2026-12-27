# CLI 的 JSON 契约

图形界面 (gui/) 只通过 `hako <命令> --json` 读写, 不读数据仓库和状态文件. 字段只增不改名; 时间都是带时区的 ISO 8601; 命令失败时 stdout 仍是一个 JSON 对象 `{"error": "<中文说明>", "code": <退出码>}`

## hako status --json [--refresh]

```json
{"data_dir": null, "remote": "https://github.com/<owner>/__HX-Data__.git", "branch": "hako",
 "cache_at": "...",
 "head": {"sha": "abc1234", "date": "...", "subject": "capture rog 2026-12-26T21:00+08:00"},
 "newest_good": {"tag": "hako/good/20261224-2100-abc1234", "sha": "abc1234", "date": "..."},
 "paused": false, "paused_reason": "",
 "tracked": [{"sha": "def5678", "captured_at": "...", "healthy_boots": 2, "needed_boots": 3, "good_after": "..."}],
 "timers": {"auto": true},
 "last_auto": {"at": "...", "result": "captured", "detail": "3 项有变化"}}
```

`head`, `newest_good`, `last_auto` 没有时为 null; `last_auto.result` 取 captured / unchanged / skipped / failed

- `data_dir` 现在总是 null: 本机不再有数据仓库目录, 数据在 `remote` 的 `branch` 分支上, 每次临时克隆 (保留字段只为不破坏旧读者)
- `branch` (新增): 数据分支, 默认 `hako`; `remote` 没配置时为 null
- `cache_at` (新增): 本地元数据缓存的刷新时间, 没有缓存时为 null
- `head` 和 `newest_good` 来自缓存, 默认不联网; `--refresh` 先从远端刷新缓存再输出
- 标签名带 `hako/` 前缀 (`hako/good/...`, `hako/suspect/...`)
- `cold_storage` (新增): 冷存储 HX-CF-Drive 的配置 `{"configured", "base", "root", "detail"}`, 只读本机配置, 不联网, 从不含令牌. 没配置时 `configured` 为 false, `base` 和 `root` 为 null, `detail` 是 "冷存储未配置" 或配置文件权限不对之类的原因

## hako history --json [-n 30] [--refresh]

```json
[{"sha": "abc1234", "date": "...", "subject": "...", "host": "rog", "state": "good",
  "tags": ["hako/good/20261224-2100-abc1234"], "changed": ["vscode-user", "kde-look"]}]
```

新到旧; `state` 取 good / suspect / candidate (还在攒健康启动) / plain (已出跟踪窗口但没拿到 good). 读本地缓存 (最多 200 条), 没有缓存时是 `[]`; `--refresh` 先从远端刷新

## hako doctor --json

```json
{"level": "warn", "checked_at": "...",
 "checks": [{"id": "nvidia-module", "title": "NVIDIA 内核模块与用户态版本一致", "level": "ok",
             "detail": "nvidia 570.x 已加载, nvidia-utils 570.x", "fix": ""}]}
```

`level` 取 ok / warn / fail / skip; 顶层 `level` 是各项最差的那个 (skip 不算)

- `id` 为 `cfdrive` 的一项 (新增) "冷存储可达": 没配置时 skip; 配了就 `GET /api/v1/me`, 连不上或令牌没有 write 时 warn, 从不 fail (冷存储挂了不该拦住当天的备份)

## hako capture --json [--dry-run] [--only M]

```json
{"dry_run": true, "commit": null, "warnings": [],
 "items": [{"id": "vscode-user", "module": "vscode", "files": 8, "bytes": 15401,
            "secrets": ["settings.json: secret-field"], "skipped": [], "changed": true}],
 "base": {"sha": "5b81d04...", "source": "cache", "refreshed_at": "...", "verified": true}}
```

- `base` (新增, 只有 `--dry-run` 有): 预览对比的那份快照. `source` 为 `cache` 表示用的是本机的 `~/.local/state/hako/snapshot.json` (每次读写数据仓库后更新, 只有路径, git 对象 id, 清单和大文件指针的 sha256, 不含文件内容), `remote` 表示这次刚从远端取的 (本机还没有, 或远端分支已被别的机器推进). `verified` 为 false: 没连上远端 (`git ls-remote` 失败或超时), 按本机记下的那份比较, `warnings` 里有一条说明
- `--dry-run` 不再克隆数据分支: 远端只用来确认分支头 (`git ls-remote`, 和扫描同时进行); 本机没有 snapshot.json 时做一次不检出的深度 1 部分克隆, 只下载 hako.toml 和 `blobs/*.json`. 没改过的文件按 (大小, mtime, ctime, inode) 从 `$XDG_CACHE_HOME/hako/hashes.json` 取结果, 不重读不重算

### 进度事件 (capture --json)

stdout 仍然只有一个 JSON (上面的结果), 读旧格式的程序不受影响. 运行中 stderr 每行一个事件, 都以 `{"event":` 开头, 带 `elapsed` (启动后的秒数); 别的 stderr 行照旧是日志. `HAKO_PROGRESS=0` 关掉

```json
{"event": "progress", "phase": "start", "detail": "capture", "elapsed": 0.0}
{"event": "progress", "phase": "scan", "item": "vscode-user", "module": "vscode",
 "done": 3, "total": 24, "files": 120, "bytes": 51234, "eta": 0.8, "elapsed": 0.31}
{"event": "item", "item": {"id": "vscode-user", "module": "vscode", "files": 8, ...}, "done": 4, "total": 24, "elapsed": 0.4}
{"event": "progress", "phase": "done", "elapsed": 1.1}
```

- `phase` 依次取 `start`, `snapshot` (读本机快照清单), `remote` (从远端取清单; 本机没有或已过期时才有), `scan` (逐个条目), `verify` (等远端分支头), `done`; 真正备份时是 `start`, `clone`, `scan`, `commit`, `push`, `done`. 读者遇到不认识的 `phase` 应当照常显示 `detail`
- `item` 事件在一个条目扫完时发出, `item` 和结果 `items` 里的同一项相同; 远端分支被推进后会重扫一遍, 同一个 `id` 可能再来一次, 以后来的为准
- `done` / `total` 按条目计 (含 packages), `eta` 是按已用时间估的剩余秒数, 还没有条目完成时没有这个字段
- 第一行 (`start`) 在加载其余代码之前写出, 通常 50 ms 内到达
- 取消: 给进程发 SIGTERM, 它结束正在跑的子进程 (code, pacman), 删掉临时克隆, 输出 `{"error": "已取消", "code": 130}`, 退出码 130

## hako restore --dry-run --json [--at REV | --latest] [--only M]

```json
{"rev": "hako/good/20261224-2100-abc1234", "sha": "abc1234",
 "steps": [{"id": "packages", "module": "packages", "action": "安装 72 个包", "required": true},
           {"id": "item:vscode-user", "module": "vscode", "action": "写入 8 个文件, 替换 2 个", "required": true}]}
```

## hako auto --json

```json
{"result": "captured", "doctor_level": "ok", "health": "boot counted", "commit": "abc1234", "detail": ""}
```

`result` 与 `last_auto.result` 同一组取值

## hako show --json [--at REV] [--refresh]

```json
{"rev": "hako/good/20261224-2100-abc1234", "sha": "abc1234...", "is_good": true,
 "date": "...", "subject": "capture rog ...", "captured_at": "...", "host": "rog",
 "has_index": true, "cached": false,
 "summary": {"items": 14, "files": 212, "bytes": 1843200, "secret_skipped": 1},
 "items": [{"id": "vscode-user", "module": "vscode", "kind": "dir", "required": true,
            "store": "files/vscode-user/", "bytes": 15401, "blob": null,
            "files": [{"path": "settings.json", "bytes": 4210, "sha256": "...", "text": true}],
            "secret_skipped": ["mcp.json: secret-field"], "skipped": []}]}
```

快照里存了什么, 读数据分支根目录的 `index.json` (capture 每次提交都写). `--at` 不给时取最新的 `hako/good/*`, 没有就 HEAD; `rev` 是实际用的版本, `is_good` 表示这个提交有 good 标签

- `kind` 取 manifest 的 kind, 另有 `packages` (pacman 清单) 和 `meta` (条目 id 为 `_meta`: hako.toml, apps.txt, meta.json); `summary` 不算 `_meta`
- `store`: 条目文件在树里的前缀, 文件的树路径是 `store + path`
- `blob` 条目: `blob` 为 `{"asset", "sha256", "bytes", "files"}`, `files` 是包里的成员 (`sha256` 为 null, `text` 为 false), 内容在 Release 或冷存储里, 不能 `--file`
- `blob.store` (新增): 大文件放在哪, `release` (数据仓库的 GitHub Release) 或 `cfdrive` (HX-CF-Drive); 旧的 index.json 没有这个字段, 按 `release` 读. `blob.path` (新增, 只有 `cfdrive` 有): 文件在 HX-CF-Drive 里的路径 (相对令牌根), 如 `/rog/firefox-extensions/firefox-extensions-3fa1c09e2b7d.tar.gz`. 条目上的 `store` 是树前缀, 和 `blob.store` 不是一回事
- `secret_skipped`: 疑似密钥, 没写进快照的文件 (`<路径>: <模式>`)
- `has_index` 为 false: 快照早于 index.json, `files` 只有路径, 各处 `bytes`, `sha256`, `text` 为 null
- `cached`: 来自本机缓存 `~/.local/state/hako/index-<sha>.json` (留最近 5 份); 有历史缓存时不联网, `--refresh` 强制读远端

## hako show --json --file ITEM_ID/PATH [--at REV] [--raw]

```json
{"rev": "HEAD", "sha": "...", "item": "vscode-user", "path": "vscode-user/settings.json",
 "bytes": 4210, "text": "{...}", "truncated": false, "binary": false}
```

`text` 最多 256 KB, 超出时 `truncated` 为 true. 二进制文件默认报错; 加 `--raw` 时 `binary` 为 true, `text` 是 base64, 另有 `"encoding": "base64"`

## hako ack --json, hako install-timer --json, hako setup-venv --json

`{"ok": true, "detail": "..."}`
