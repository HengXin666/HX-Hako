<p align="center">
  <img src="docs/assets/hero.svg" alt="HX-Hako: Arch + KDE 开发机的每日备份与一行重装, 看板娘给熬过三次健康启动的快照箱盖上薄荷色的章, 崩过的箱子被锁链锁在一边" width="100%">
</p>

<p align="center">
  <a href="../../actions/workflows/gui.yml"><img alt="gui" src="https://img.shields.io/github/actions/workflow/status/HengXin666/HX-Hako/gui.yml?style=flat-square&label=gui&color=5eead4"></a>
  <a href="../../actions/workflows/pages.yml"><img alt="bootstrap" src="https://img.shields.io/badge/bootstrap-curl%20%7C%20bash-ff8fa3?style=flat-square"></a>
  <img alt="Arch Linux" src="https://img.shields.io/badge/Arch%20Linux-KDE%20Plasma%206-1793d1?style=flat-square&logo=archlinux&logoColor=white">
  <img alt="Python 3.12+" src="https://img.shields.io/badge/Python-3.12%2B%20%C2%B7%20HX--Git--DB-bc8cff?style=flat-square&logo=python&logoColor=white">
  <img alt="Qt 6 / QML" src="https://img.shields.io/badge/Qt%206-QML%20%2B%20HX--UI--Qt-41cd52?style=flat-square&logo=qt&logoColor=white">
  <img alt="可靠快照: 3 次健康启动" src="https://img.shields.io/badge/%E5%8F%AF%E9%9D%A0%E5%BF%AB%E7%85%A7-3%20%E6%AC%A1%E5%81%A5%E5%BA%B7%E5%90%AF%E5%8A%A8-5eead4?style=flat-square">
  <a href="LICENSE"><img alt="license MIT" src="https://img.shields.io/badge/license-MIT-5eead4?style=flat-square"></a>
</p>

<p align="center">
  <b>箱 (hako): 每天把开发与桌面环境装进一个箱子, 系统坏了一行命令从箱子里把机器搬回来</b><br>
  每日自动备份 · 可靠 / 可疑快照 · 不恢复坏状态 · 自检显卡与内核 · Arch ISO 一行重装<br>
  <sub>Daily backup of an Arch + KDE dev machine, restore only snapshots that survived three healthy boots, rebuild from the Arch ISO with one curl</sub>
</p>

<p align="center">
  <a href="#这是什么">这是什么</a> ·
  <a href="#它是怎么工作的">工作原理</a> ·
  <a href="#截图">截图</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#防循环暴毙">防循环暴毙</a> ·
  <a href="#裸机重装">裸机重装</a> ·
  <a href="#日常用法">日常用法</a> ·
  <a href="#自动备份">自动备份</a> ·
  <a href="#自检">自检</a> ·
  <a href="#图形界面">图形界面</a> ·
  <a href="#路线图">路线图</a> ·
  <a href="docs/design.md">设计</a>
</p>

<p align="center"><img src="docs/assets/terminal.svg" alt="终端卡: hako status 显示两份快照在观察中, 健康启动 0/3, 最早一天后可成为 good; hako history 列出 candidate 与 plain 提交和改了哪些条目" width="100%"></p>
<p align="center"><sub>在容器里用演示 HOME 和本地裸仓库 <code>/tmp/hako-data.git</code> 跑两次 <code>hako capture</code> 之后的真实输出</sub></p>

---

## 这是什么

重装一次 Arch, 真正花时间的不是系统, 是 "我的环境": VS Code 的设置和插件, Agent 的全局提示词和 skill, 输入法和用户词库, Firefox, KDE 的主题字体面板, 还有一堆 AppImage。更糟的是, 如果备份的时候系统已经坏了, 恢复只会把坏状态原样搬回来, 再崩一次, 这就是循环暴毙

HX-Hako 只做两件事:

- **备份**: 一个命令 (或每天的定时器) 把体验层抓进私有数据仓库, 每次一个快照; 系统层 (驱动, 内核, fstab, 引导, `/etc`) 永远不进备份
- **恢复**: 默认只取最近一份 **可靠** 快照, 也就是抓取之后健康启动过 3 次, 且超过 24 小时的那份; 抓取后崩过的快照标为 **可疑**, 恢复时不会选它

电脑彻底坏了, 在官方 Arch ISO 里一行 `curl` 装好新系统, 首次登录时自动把最近的可靠快照恢复回来。设计见 [docs/design.md](docs/design.md), 清单来源见 [docs/inventory.md](docs/inventory.md)

<p align="center"><img src="docs/img/screens/overview.webp" alt="概览: 上次备份, 最新可靠快照, 下一个可靠快照还差几次健康启动, 时间线, 自检, 自动备份" width="88%"></p>
<p align="center"><sub>概览: 上次备份, 最新可靠快照, 下一份还差几次健康启动, 时间线上绿色是可靠, 红色是可疑</sub></p>

## 它是怎么工作的

<p align="center"><img src="docs/assets/flow.svg" alt="一个快照的一生: 1 抓取, 2 观察 (健康启动 0/3), 3 可靠 (hako/good/*), 4 在 Arch ISO 里重装, 5 首次登录恢复最近的 good" width="100%"></p>

1. **抓取**: `hako-auto.timer` 触发 `hako auto`, 自检通过且距上次超过 20 小时才抓体验层, 一天最多一次提交, 没有变化就不提交
2. **观察**: 新提交先是 candidate, `hako status` 里显示 "健康启动 0/3" 和最早什么时候能成为 good
3. **可靠**: 抓取后健康启动满 3 次且超过 24 小时打 `hako/good/<日期>`; 这期间没正常关机就打 `hako/suspect/<日期>` 并暂停抓取, 直到 `hako ack`
4. **重装**: 机器坏了, 在官方 Arch ISO 里 `curl -L <owner>.github.io/HX-Hako | bash`, 认出旧分区, 输入 `yes` 才动盘
5. **恢复**: 首次登录接着跑 `hako restore`, 默认取最近的 `hako/good/*`, 必装项最先, 中断后从断点继续

## 特性

<p align="center"><img src="docs/assets/features.svg" alt="六张特性卡: 只备份体验层, 只恢复可靠快照, 每天自动备份, Arch ISO 一行重装, 密钥不进仓库, Qt Quick 界面" width="100%"></p>

## 截图

界面是 Qt Quick, 组件全部来自 HX-UI-Qt, 只通过 `hako <命令> --json` 读写, 不碰数据仓库; 截图用的是 `gui/fixtures` 里的样例数据

<table>
  <tr>
    <td width="50%"><img src="docs/img/screens/snapshots.webp" alt="快照: 时间线和表格, 每个提交的状态和改了哪些条目"></td>
    <td width="50%"><img src="docs/img/screens/restore.webp" alt="恢复前先看计划: 每个模块要装几个包, 写几个文件, 替换几个"></td>
  </tr>
  <tr>
    <td align="center"><sub>快照: 时间线 + 表格, 可靠 / 普通 / 可疑 / 观察中</sub></td>
    <td align="center"><sub>恢复前先看计划: 必需项在前, 被换下的文件移到 ~/.hako-displaced/</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/img/screens/browse.webp" alt="快照内容: 条目, 文件, 只读查看文本, 疑似密钥的文件没备份"></td>
    <td width="50%"><img src="docs/img/screens/doctor.webp" alt="自检: 内核, 显卡驱动, 启动日志, 磁盘, pacman"></td>
  </tr>
  <tr>
    <td align="center"><sub>快照内容: 存了什么, 多大, 哪些因疑似密钥没备份</sub></td>
    <td align="center"><sub>自检: 每项 ok / warn / fail / skip 和修复建议</sub></td>
  </tr>
</table>

## 快速开始

已经装好的 Arch + KDE 上, 三条命令之后每天自动备份 (需要 Python 3.12 以上; 详见 [日常用法](#日常用法)):

```bash
python3 -m hako setup-venv        # 在仓库根目录跑一次: 建 venv, 装 hx-git-db, 写 ~/.local/bin/hako
hako init <数据仓库地址>           # 记下数据仓库和分支, 远端没有 hako 分支就新建
hako install-timer                # 每天自动备份
```

电脑坏了要重装: 见 [裸机重装](#裸机重装), 在 Arch ISO 里一行 `curl`. 图形界面在 [Releases](../../releases/latest) 下载 AppImage

## 防循环暴毙

<table>
  <tr>
    <td width="28%" align="center"><img src="docs/img/avatar.png" alt="看板娘坐在发光的箱子上, 旁边两张可靠快照, 一张锁起来的可疑快照, 自检盾牌, 键帽和编辑器" width="200"></td>
    <td>

四层, 由外到内:

1. **只备份体验层**: 系统层每次重建都用发行版默认值; 清单里写到这些路径会被代码里的拒收表直接拒掉
2. **只恢复可靠快照**: 恢复默认取最近的 `hako/good/*`, 不取最新提交. 健康启动 = 上一次启动以 `Journal stopped` 正常结束, 且本次登录 15 分钟后 plasmashell 还在跑; 抓取后满 3 次且超过 24 小时才打 good
3. **崩过就锁起来**: 上一次启动没有正常关机, 那次启动期间的提交打 `hako/suspect/*`, 并暂停自动抓取, 直到 `hako ack`
4. **自检红灯不备份**: `hako doctor` 有 fail 时当天不抓取 ("自检不通过, 今天不备份")

</td>
  </tr>
</table>

恢复按模块分段, 每段完成写入进度文件, 中断后重跑从断点继续; 某个模块恢复后出问题, `hako restore --only <模块> --at <提交>` 单独退回

## 裸机重装

电脑坏了, 换新电脑, 或系统坏了要重装时用. 在官方 Arch ISO 里联网后:

```bash
curl -L <owner>.github.io/HX-Hako | bash
```

`<owner>` 是 GitHub 用户名的小写, `HX-Hako` 大小写照写; 不用任何参数, 屏幕上全是英文 (ISO 的控制台显示不了中文)

- 自动认出旧系统的根分区, home 分区和 EFI 分区, 默认方案是 `Reinstall: format ROOT, keep HOME, keep ESP`, 回车接受
- 最后输入 `yes` 才动盘, 之前什么都不改; 中途只问 root 和用户的密码, 之后无人值守直到重启
- 首次登录时在 Konsole 里接着恢复: 登录 gh, 拉回最近的可靠快照; 已完成的阶段重跑时跳过
- 先演练: `curl -L <owner>.github.io/HX-Hako | bash -s -- --dry-run`

菜单, 参数 (`--root` `--home` `--efi` `--user` `--host` `--data` `--yes` `--dry-run`) 和首次登录流程见 [bootstrap/README.md](bootstrap/README.md)

## 日常用法

需要 Python 3.12 以上和 [HX-Git-DB](https://pypi.org/project/hx-git-db/) (`hx-git-db>=0.2`); Arch 的系统 Python 不让 `pip --user`, 在仓库根目录运行一次 `python3 -m hako setup-venv`, 它建 `~/.local/share/hako/venv` 装好依赖并写 `~/.local/bin/hako`, 之后用 `hako`. 除 `init` 外每个命令都支持 `--json` (格式见 [docs/cli-json.md](docs/cli-json.md), 出错时也是 `{"error", "code"}`)

```bash
hako init <数据仓库地址>   # 一次: 记下数据仓库和分支, 远端没有 hako 分支就新建
hako install-timer        # 一次: 之后每天自动备份, 不用再手动
hako status               # 现在怎么样: 最新可靠快照, 是否暂停, 上次自动运行
```

<details>
<summary>全部命令</summary>

```
hako init URL [--branch hako]
                             记下数据仓库地址和分支; 远端没有这个分支就新建为孤儿分支, 写入模板并推送
hako capture [--dry-run] [--only vscode,ime]
                             抓取体验层并提交; 命中密钥的文件不写入并列出; 暂停时拒绝 (退出码 3)
hako restore [--at REV | --latest] [--only MODULES] [--dry-run]
                             默认恢复最新的 hako/good/* 快照; 必装项最先, 再软件, AppImage, 其余体验层;
                             被覆盖的文件移到 ~/.hako-displaced/<时间>/; 中断后重跑从断点继续
hako auto [--force]          每日定时器调用: 健康检查, 自检, 能备份就抓取 (见下)
hako doctor                  自检内核, 显卡驱动, 启动日志, 磁盘, pacman; 有 fail 时退出码 1
hako history [-n 30] [--refresh]
                             快照历史: 每个提交的状态 (good / suspect / candidate / plain) 和改了哪些条目
hako show [--at REV] [--file ID/PATH [--raw]] [--refresh]
                             快照里存了什么: 每个条目的文件, 大小, 疑似密钥没备份的文件 (读 index.json);
                             --file 打印一个文件的内容, 二进制要 --raw
hako status [--refresh]      数据仓库和分支, HEAD, 最新 good, 是否暂停, 观察中的提交, 定时器, 上次自动运行;
                             status 和 history 读本地缓存 (~/.local/state/hako/history.json, 只有提交元数据,
                             每次读写数据仓库后更新), 不联网; --refresh 先从远端刷新
hako health                  健康启动计数, 满 3 次且超过 24 小时打 hako/good/*; 上次没正常关机就打 hako/suspect/* 并暂停抓取
hako ack                     确认系统正常, 恢复自动抓取
hako install-timer           安装并启用 hako-auto.timer (用户级 systemd), 删掉旧的 hako-health 和 hako-capture
hako setup-venv              建 ~/.local/share/hako/venv 装 hx-git-db, 写 ~/.local/bin/hako (install-timer 也会做)
```

</details>

### 数据放在哪

数据存在私有聚合仓库 `__HX-Data__` 的 `hako` 分支上 (一个应用一个分支, main 不放数据). 本机不留数据仓库的副本: 每个命令把分支克隆进临时目录 (`$XDG_RUNTIME_DIR`, 权限 700), 读写, 提交推送 (冲突时 `pull --rebase` 重试 3 次), 然后删掉

- 地址和分支在 `~/.config/hako/config.json`, 可用 `HAKO_REMOTE` / `HAKO_BRANCH` 临时覆盖; 旧的 `--data` 和 `HAKO_DATA` 已去掉 (设了 `HAKO_DATA` 只打印一行警告)
- 本机只留状态: `~/.local/state/hako/` 下的暂停与健康计数, 恢复进度, 只含提交元数据的 `history.json`, 和给预览用的 `snapshot.json` (上次快照里每个路径的 git 对象 id 与清单, 不含文件内容); `~/.cache/hako/hashes.json` 记没变的文件的哈希, 删了只是下次预览慢一点
- `capture --dry-run` (预览) 不克隆: 和本机的 snapshot.json 比, 同时用一次 `git ls-remote` 确认远端没有更新的快照, 通常一两秒; `--json` 时 stderr 逐行输出进度事件 (格式见 [docs/cli-json.md](docs/cli-json.md))
- 健康标记是 git 标签 `hako/good/<日期>` 与 `hako/suspect/<日期>`, 只拉取和推送 `hako/*`

三层存放, 按丢了能不能再拿回来分:

| 层 | 放什么 |
|---|---|
| git 分支 `hako` | 文本配置, 大文件指针, index.json |
| GitHub Release `hako-blobs` (`store = "release"`, 默认) | 重要的大文件: np-imed 内核与 BuildIn, 自制 vsix |
| HX-CF-Drive 冷存储 (`store = "cfdrive"`) | 大而能重新获取的: 火狐扩展 (AMO 能重下), 可选的壁纸 |

#### 配置冷存储 (HX-CF-Drive)

1. 在 HX-CF-Drive 后台的令牌页新建一个受限令牌: 权限 `read,write`, 根目录 `/hako` (令牌只能看到这个目录), 不要用管理员令牌. 也可以用接口 `POST /api/v1/admin/tokens {"name":"hako","scopes":["read","write"],"rootPath":"/hako"}`
2. 写配置并收紧权限, 然后自检:

```bash
mkdir -p ~/.config/hako
install -m 600 /dev/null ~/.config/hako/cfdrive.json
printf '%s\n' '{"base": "https://drive.example.com", "token": "hxd_...", "root": "/"}' \
  > ~/.config/hako/cfdrive.json
hako doctor     # "冷存储可达" 一项应为 ok
```

- `root` 是令牌根下的目录, 默认 `/`; 文件放在 `<root>/<主机名>/<条目>/<包名>`, 用上面的令牌就是网盘里的 `/hako/<主机名>/...`
- 文件不是 600 (组或其他用户可读) 时拒绝使用并警告; 也可用环境变量 `HXD_BASE` / `HXD_TOKEN` 代替文件
- 没配置时 `store = "cfdrive"` 的条目跳过并警告 ("冷存储未配置"), 其余照常备份, `hako status` 也会显示; 恢复时同样跳过这些条目, 配好后重跑 `hako restore` 会补上

## 自动备份

`hako install-timer` 之后不用再手动备份. `hako-auto.timer` 在两个时机触发 `hako auto`:

- 开机 45 分钟后: 晚于 15 分钟的健康窗口, 开机就崩的会话来不及被抓进去; 不常开机的日子也能备份一次
- 每天 21:00 (随机延后最多 10 分钟): 一天的改动基本都做完了, 一直开着的机器也有一次
- `Persistent=true`: 错过的 21:00 在下次开机时补跑; 这时开机还不到 15 分钟, `hako auto` 会自己跳过, 等 45 分钟那次

`hako auto` 依次做: 健康检查 (计本次启动), 自检, 然后在这些情况下跳过抓取并记下原因: 自动抓取已暂停; 自检有 fail ("自检不通过, 今天不备份"); 距上次成功抓取不足 20 小时; 开机不足 15 分钟. 所以一天最多提交一次, 没有变化就不提交. `--force` 忽略后两条. 结果写进状态文件, `hako status` 能看到上次自动运行

## 自检

`hako doctor` 只读不改, 每项给出 ok / warn / fail / skip 和修复建议, 缺工具的项是 skip:

| 检查 | 看什么 |
|---|---|
| 内核 | 正在运行的内核和已装的内核包一致, `/usr/lib/modules/$(uname -r)` 还在 (不在说明升级后没重启) |
| 内核头文件 | 与内核同版本 (有 dkms 驱动时不一致算 fail) |
| NVIDIA (装了才查) | dkms 已为当前内核构建, 模块已加载且版本等于 nvidia-utils, `nvidia-smi` 能跑, mkinitcpio 的 HOOKS 里有 `kms` 时提示黑屏风险 |
| 启动 | 失败的 systemd 单元 (系统和用户), 本次启动 err 级以上日志超过 20 条, 上次启动没有正常关机 |
| 磁盘 | `/` 和 `/home` 剩余空间 (低于 10% warn, 低于 5% fail) |
| pacman | `pacman -Dk` 依赖检查, 残留的数据库锁 |
| 显卡 | `lspci -k` 里有显卡没有驱动在用 |
| 冷存储 (配了才查) | HX-CF-Drive 能连上且令牌有 write; 只给 warn, 不拦备份 |

## 备份了什么

### 必装模块

清单里 `required = true` 的条目和 `packages/required.txt` 最先恢复, 输出里单独列出:

- 输入法 (`ime`): wxv-ime 配置, fcitx5, np-imed 用户词库和启动脚本, np-imed 内核与 BuildIn (blob); 恢复时没有 `~/wxv-ime` 就用 gh 克隆当前 gh 账号的 wxv-ime 仓库并运行 `./install.sh`, 最后把 np-imed-live.sh 改成直接运行恢复出来的内核
- ROG (`rog`): `~/.config/rog`; asusctl 等包写在 `packages/required.<主机名>.txt`
- VS Code (`vscode`): Code, Code - OSS, VSCodium 哪个目录在就用哪个, 命令也自动选 code / code-oss / codium; 自制插件放进 `~/.local/share/hako/vsix/`, 恢复时先装这些 .vsix 再按清单装商店插件
- Firefox (`firefox`): profiles.ini 和 `*.default-release` 里的设置, 扩展走 blob (放冷存储); 从不备份 logins.json, key4.db, cookies, 历史和缓存; 恢复保持原来的配置目录名

Wine 跑的 Office (`office`): 启动器 `~/.local/bin/ms-office`, 它的设置 `~/.config/ms-office/env` 和三个菜单项; Wine 前缀, 运行时和 Office 登录令牌不进备份. 恢复后装好 TuxOffice 和自己的 Office, 再跑 [HX-Office-on-Linux](https://github.com/HengXin666/HX-Office-on-Linux) 的 `scripts/install.sh` 重装去阴影小工具与注册表设置, 见 [docs/inventory.md](docs/inventory.md#五-wine-跑的-microsoft-office)

其余体验层 (Agent 全局提示词与 skill, KDE 主题字体面板, Konsole, shell 配置, 软件清单) 见 [docs/inventory.md](docs/inventory.md). 抓取时每个文本文件都做密钥扫描 (API key, token, password 字段, 私钥头), 命中的文件不写入并列出

### 大文件 (blob)

`kind = "blob"` 的条目打成 tar.gz 上传, git 里只存指针 `blobs/<id>.json`. 默认 (`store = "release"`) 传到数据仓库 GitHub 远端的 `hako-blobs` Release, 指针记着仓库 `repo`; `store = "cfdrive"` 传到 HX-CF-Drive 冷存储, 指针记着网盘路径 `path` (见 [数据放在哪](#数据放在哪)). 内容哈希没变就不上传; 存不了时 (没有 gh 或远端, 冷存储未配置) 保留旧指针并给出警告. 恢复按指针里的 `store` 取回: Release 用 `gh release download` (旧指针没有 `repo` 就用当前远端), 冷存储用 Range 续传下载并校验 sha256

### 手工维护的文件

数据分支里这些文件 capture 不会覆盖:

| 文件 | 作用 |
|---|---|
| `hako.toml` | 备份清单, src 只能是 $HOME 下的相对路径 |
| `packages/required.txt`, `packages/required.<主机名>.txt` | 必装的软件, 最先安装 |
| `packages/wanted.txt`, `packages/wanted.<主机名>.txt` | 其余要装的软件 |
| `apps.txt` | 每行 `名字 仓库`, 仓库不写 owner 时取 gh 登录的账号 (`gh api user`), 也可写 `owner/repo`; 恢复时下载最新 Release 里的 x86_64.AppImage 到 ~/Apps |

## 图形界面

<p align="center"><a href="../../releases/latest"><b>⬇ 下载 AppImage</b></a></p>

`hx-hako` 是 Qt Quick 桌面界面: 概览 (立即备份 / 预览备份 / 暂停时恢复自动备份), 快照 (时间线, 表格, 先看计划再恢复), 快照内容, 自检, 下次备份预览, 设置. 它按 `$HAKO_BIN`, PATH 上的 `hako`, `~/.local/bin/hako` (从桌面菜单启动时 PATH 里常常没有它), `python3 -m hako` 的顺序找命令行, AppImage 自带一份 hako 和 hx-git-db

```bash
cmake -S gui -B build/gui -G Ninja
cmake --build build/gui && ctest --test-dir build/gui
HAKO_FIXTURES=gui/fixtures build/gui/hx-hako          # 用样例数据跑
gui/packaging/build-appimage.sh                       # gui/dist/HX-Hako-<版本>-x86_64.AppImage
```

发版: 改 `gui/CMakeLists.txt` 的 `project(VERSION)`, 推 `gui-v<版本>` 标签, CI 打 AppImage 并发 Release, 界面里的更新检查读它. 详见 [gui/README.md](gui/README.md)

## 路线图

- [x] 每日自动备份与自检, Arch ISO 短命令恢复, Qt 界面 (#2)
- [x] 预览备份不克隆, 实时进度可停止, 失败不再一直转圈 (#3, #4)
- [x] 图标换成 Q 版看板娘头像 (#5, #6)
- [x] 收入 Wine 跑的 Office 的启动器, 设置与菜单项 (#8)
- [x] README 换成看板娘头图与动画卡片 (#9)
- [ ] 还没有排期, 欢迎开 issue

## 开发

```bash
python3 -m unittest discover -s tests     # 命令行
bash bootstrap/build.sh /tmp/hako.sh      # 把 bootstrap 拼成一个脚本并检查语法与 ASCII
```

| 路径 | 作用 |
|---|---|
| [hako/](hako/) | 命令行 (Python, 依赖 HX-Git-DB) |
| [gui/](gui/README.md) | Qt Quick 图形界面与 AppImage 打包 |
| [bootstrap/](bootstrap/README.md) | Arch ISO 里的一行重装与首次登录恢复, 由 pages 工作流部署成 `<owner>.github.io/HX-Hako` |
| [docs/design.md](docs/design.md) | 设计: 数据布局, 防循环暴毙, 密钥, 裸机一条命令 |
| [docs/cli-json.md](docs/cli-json.md) | `--json` 输出格式, GUI 只读这个 |
| [docs/inventory.md](docs/inventory.md) | 备份清单从哪来 |

## 参与贡献

- 先开 issue 说清要改什么, 再从 `main` 开分支 (`feat/<slug>`, `fix/<slug>`, `docs/<slug>`)
- 提交与 PR 标题用 Conventional Commits, 如 `feat(hako): 说明`; PR 正文写 `## Why` 与 `Closes #N`
- 合入前跑 `python3 -m unittest discover -s tests`, 改了 `gui/` 再跑 `ctest --test-dir build/gui`; CI 绿后 squash 合入
- README 的卡片 (`docs/assets/*.svg`) 由 `docs/assets/showcase.json` 生成: 改 json, 再按 HX-Home 的 hx-readme-showcase skill 跑 `showcase.py` 重新生成, 不手改 SVG

## 许可

[MIT](LICENSE)

<p align="center"><img src="docs/assets/art/sticker.png" alt="看板娘把一台小笔记本从箱子里举出来" width="96"><br><sub>看板娘在把重装好的机器从箱子里搬回来; 头图与头像是 HXLoLi 博客的同一位看板娘</sub></p>
