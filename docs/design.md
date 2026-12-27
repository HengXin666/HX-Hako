# HX-Hako 设计

一个命令备份开发与桌面环境, 重装后一个命令恢复到「最舒适的那份」

## 数据形状

- 清单 `hako.toml`: 条目登记表, 每条 `id`, `module` (vscode / agents / desktop / shell / packages / apps), `kind` (file / dir / command), `src` (相对 `~`), `include` / `exclude` 通配, `secret_scan` (默认开), `hosts` (空表示所有主机)
- 数据仓库: 私有聚合仓库 `__HX-Data__` 的 `hako` 分支 (孤儿分支, 一个应用一个分支, main 只放 README). 树里是 `files/<id>/...` 和 `packages/*.txt`, `apps.txt`, `meta.json` (主机名, 内核, 抓取时间, 本次启动 id), `index.json` (每个条目的文件, 大小, sha256, 因疑似密钥没备份的文件; 部分克隆读不到大小, 所以抓取时写下, `hako show` 只读它). 每次 capture 是一个提交; git 就是版本库
- 只临时读写: 每个命令把分支 `--filter=blob:none --single-branch` 克隆进临时目录 (`$XDG_RUNTIME_DIR`, 权限 700), 写的命令提交后推送 (被别的机器抢先就 `pull --rebase` 重试 3 次, 同一处改动以本机这次为准), 结束时删掉临时目录, 出错也删. 为什么: 聚合仓库的约定是主分支不放数据, 任何时候只临时读写; 私域内容不在本机留副本, 换机器或重装时也没有一份旧克隆需要同步
- 本机只留状态: `~/.local/state/hako/` 下的 state.json (暂停, 健康计数), 恢复进度, 以及元数据缓存 history.json (提交的 sha, 时间, 标题, 主机, 标签, 改了哪些条目; 不含文件内容). 每次会话结束刷新缓存, `status` / `history` 默认读它, 不联网 (GUI 靠它秒开), `--refresh` 才去远端
- 预览不克隆: 每次会话结束还写 `snapshot.json`, 记 HEAD 的 sha, 树里 `files/ commands/ links/ packages/` 下每个路径的 git blob id, hako.toml 原文和 `blobs/*.json` 里的 sha256 与 store (仍然不含文件内容). `capture --dry-run` 把这次会写进去的内容算成 git blob id 和它比, 所以不用克隆; 同时跑一次 `git ls-remote` 确认分支头没被别的机器推进, 推进了就重取清单再比一次. 本机没有 snapshot.json 时 (换机器, 第一次), 做一次 `--no-checkout --depth 1 --filter=blob:none` 克隆, 只按需下载 hako.toml 和 `blobs/*.json`. 为什么: 一次临时克隆在 GitHub 上要 5 秒以上, 而预览要的只是 "和上次比变了什么"
- 没变的文件不重读: `$XDG_CACHE_HOME/hako/hashes.json` (600) 按绝对路径记 (大小, mtime, ctime, inode) 和算出的结果 (要写入的内容的 git blob id, 密钥命中的模式名), blob 条目整体记一个指纹; 2 秒内改过的文件不记 (同一 mtime 刻度里的再次写入看不出来, 同 git 的 racy 检查). 只有哈希, 大小和模式名, 删掉它只是下一次慢一点
- 条目之间互不相干 (各写各的 `files/<id>` 等路径), 抓取时放进 4 个线程的池子; 等子进程的 (code --list-extensions, pacman) 和大 blob 先开始. 遍历目录时只进入 include 还可能匹配的子目录, 火狐的 `storage/` 这类大目录不再逐个文件判断
- 健康标记: git 标签, 带 `hako/` 前缀以免和聚合仓库里别的应用冲突, 也只拉取和推送 `hako/*`. `hako/good/<日期>` 表示这份经过验证, `hako/suspect/<日期>` 表示抓取后那次启动没有正常关机
- 大文件: 按条目的 `store` 分两处. `release` (默认): 同一个远端仓库的 Release `hako-blobs`, 指针里记 `repo` (owner/name); `cfdrive`: HX-CF-Drive 冷存储, 指针里记 `path` 和整包的 `tar_sha256`. 新指针都带 `store`, 没有这个字段的旧指针按 release 读

数据仓库的读写全部走 HX-Git-DB (`hako/gitstore.py` 只是一层薄适配): `make_database(..., partial=True, tag_prefix="hako/", prefer_local=True)` 做临时部分克隆, 只同步 `hako/` 标签, 推送冲突时 rebase 重试, 历史读取 (`log`, `read_at`, `export`) 也用它. HX-Git-DB 是作者给 `__HX-Data__` 这类数据仓库写的库, 各个应用共用同一套临时读写和标签约定, 不再各自实现一遍. 系统 Python 不让 `pip --user`, 所以 `hako setup-venv` (`install-timer` 和首启脚本都会调用) 把它装进 `~/.local/share/hako/venv`

## 防循环暴毙

三层, 由外到内

1. 只备份体验层. 系统层 (驱动, 内核, fstab, 引导, `/etc`) 不进备份, 每次重建都用发行版默认值; 清单里写到这些路径会被代码里的拒收表直接拒掉
2. 恢复默认取最近的 `hako/good/*`, 不取最新提交. 一份提交要变成 good, 需要: 抓取之后至少 3 次健康启动, 且距抓取超过 24 小时. 健康启动 = 上一次启动以 `Journal stopped` 正常结束, 且本次登录 15 分钟后 plasmashell 还在跑. `hako health` 由用户级 systemd 定时器调用
3. 上一次启动异常结束时: 那次启动期间产生的提交打 `hako/suspect/*`, 并暂停自动抓取, 直到 `hako ack`. 这样坏状态进不了 good, 恢复也不会选到它

恢复按模块分段, 每段完成写入进度文件, 重跑从断点继续 (幂等). 某个模块恢复后出问题, `hako restore --only <模块> --at <提交>` 单独退回

## 密钥

capture 对每个文本文件做模式扫描 (API key, token, password 字段, 私钥头). 命中的文件不写入, 在输出里列出; 清单里可以给单个条目写 `secret_scan = false`. 凭据文件 (`auth.json` 等) 在默认排除表里. 加密存储留给后续接 HX-DataLock

## 裸机一条命令

```
curl -L <owner>.github.io/HX-Hako | bash
```

HX-Hako 公开, GitHub Pages 把 `bootstrap/install.sh` 当首页发布 (部署时替换仓库主人); 数据仓库仍私有, 首次登录在桌面里 `gh auth login` 后再拉. 脚本只输出 ASCII (ISO 控制台显示不了中文), 不要求任何参数: 自动认出旧根分区和 home, 回车接受「格式化根, 保留 home 和 ESP」, 最后输入 yes. UEFI 与 BIOS, Intel 与 AMD 都支持

系统层装发行版默认值加必装组件 (Plasma, 火狐, VS Code, fcitx5, 华硕机器上的 ROG 工具), 恢复挂了也是一台能用的机器. 首次登录弹 Konsole 跑 `hako restore`, sudo 在窗口里问密码

## 必装模块

`required = true` 的条目先恢复, 单独报告: 微信输入法 (wxv-ime + np-imed 内核与 BuildIn 数据, 用户词库), ROG, VS Code (设置, 插件, 自制 vsix), 火狐 (偏好, 容器, 搜索, 扩展; 不含密码和 cookie)

## 大文件与冷存储

数据分三层, 按 "丢了能不能再拿回来" 分:

| 层 | 放什么 | 例子 |
|---|---|---|
| git 分支 `hako` | 文本配置, 指针, index.json | VS Code 设置, KDE 配置 |
| GitHub Release `hako-blobs` (`store = "release"`, 默认) | 重要的大文件, 别处拿不回来 | np-imed 内核与 BuildIn (220 MB, 输入法离不开它), 自制 vsix |
| HX-CF-Drive (`store = "cfdrive"`) | 大而能重新获取的东西 | 火狐扩展 (AMO 上能重下), 可选的壁纸 |

kind = blob: 打包后按内容算 sha256 (只看路径和内容, 不看 tar 字节和 mtime), 变了或换了 store 才上传, git 里只存指针 `blobs/<id>.json`. 恢复按指针里的 `store` 取回, 和清单现在写什么无关, 所以改 store 不影响旧快照

HX-CF-Drive 是基于 Cloudflare Worker + Telegram 的网盘. `hako/cfdrive.py` 只用标准库 (urllib): 先带 sha256 调 `POST /api/v1/uploads` 试秒传; 不中且 ≤ 19 MiB 时 `POST /api/v1/upload` 一次传完, 更大的按服务端给的 chunkSize 逐片 `PUT /uploads/chunk` 收回执, 多于 256 片时每满一组 256 片 fold 一次, 最后 commit; 下载用 Range 循环续拉 (单次响应有上限, 断线也从已写的字节接着要), 有 `tar_sha256` 就校验. 429 / 503 按 `Retry-After` 等待后重试, 最多 6 次, 单次最多等 60 秒. 文件放在令牌根下的 `<root>/<主机名>/<条目>/<包名>`. 带自定义 User-Agent (CF 会质询默认 UA)

凭据: 环境变量 `HXD_BASE` / `HXD_TOKEN` (可选 `HXD_ROOT`), 否则 `~/.config/hako/cfdrive.json` `{"base", "token", "root"}`. 文件必须是 600, 组或其他用户可读就拒绝使用并警告. 令牌只进请求头, 不进日志, 报错和 `repr`. 没配置时 cfdrive 条目跳过并警告 ("冷存储未配置"), 保留旧指针, 其余条目照常抓取提交; `hako status` 显示配置状态, `hako doctor` 配了才查 "冷存储可达"

## 每天自动备份与自检

`hako-auto.timer`: 开机 45 分钟后跑一次, 每天 21:00 补跑 (错过了开机补). 45 分钟是为了排在 15 分钟健康窗口之后, 正在崩的会话不会被抓进去. `hako auto` = 记健康启动 → `hako doctor` → 不是红灯且没暂停才 capture, 20 小时内抓过就跳过

`hako doctor` 查: 内核与模块目录, headers, NVIDIA 的 dkms / 模块版本 / nvidia-smi, mkinitcpio kms 钩子, 失败的 systemd 单元, 本次启动错误日志数, 上次是否正常关机, 磁盘余量, pacman 依赖与锁. 红灯当天不备份, 这是防循环暴毙的第四层

## 图形界面

`gui/`: Qt Quick + HX-UI-Qt, 只通过 `hako <命令> --json` 读写 (契约见 cli-json.md). capture 的 stderr 进度事件实时显示成阶段, 进度条和逐个填进来的模块, 可以停止 (SIGTERM); 失败时预览框显示错误和重试, 不会一直转圈. 概览, 快照时间线, 快照内容 (`hako show`, 逐个文件看), 自检, 下次备份预览 (`capture --dry-run`), 设置; CI 出 AppImage

## 以后

- 总的 QML AppImage (用 HX-UI-Qt): 把博客搜音乐, 运行内存查看, hx-pxy, ArchGuard 审批和 Hako 备份放进一个壳; Hako 现在的 CLI 输出 JSON (`--json`), 方便壳直接调用
