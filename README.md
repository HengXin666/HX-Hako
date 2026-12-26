# HX-Hako

一个命令备份开发与桌面环境 (VS Code, Agent 全局提示词, KDE 个性化, 软件清单), 重装后一个命令恢复到最近一份验证过的快照. 设计见 docs/design.md, 清单来源见 docs/inventory.md

## 用法

需要 Python 3.11 以上, 无第三方依赖; 在仓库根目录用 `python3 -m hako`, 或 `pip install -e .` 后用 `hako`

```
hako init [GIT_URL]          克隆或新建数据仓库 (默认 ~/.local/share/hako/data, 可用 --data 或 HAKO_DATA 改)
hako capture [--dry-run] [--json] [--only vscode,agents]
                             抓取体验层并提交; 命中密钥的文件不写入并列出; 暂停时拒绝 (退出码 3)
hako restore [--at REV | --latest] [--only MODULES] [--dry-run]
                             默认恢复最新的 good/* 快照; 先软件再体验层; 被覆盖的文件移到 ~/.hako-displaced/<时间>/; 中断后重跑从断点继续
hako health                  由定时器在开机 15 分钟后调用: 健康启动计数, 满 3 次且超过 24 小时打 good/*; 上次没正常关机就打 suspect/* 并暂停抓取
hako ack                     确认系统正常, 恢复自动抓取
hako status [--json]         数据仓库, HEAD, 最新 good, 是否暂停, 观察中的提交
hako install-timer           安装并启用 hako-health.timer 和 hako-capture.timer (用户级 systemd)
```

数据仓库里手工维护的文件, capture 不会覆盖:

- `hako.toml` 备份清单, src 只能是 $HOME 下的相对路径
- `packages/wanted.txt` 和 `packages/wanted.<主机名>.txt` 恢复时安装的软件
- `apps.txt` 每行 `名字 owner/repo`, 恢复时下载最新 Release 里的 x86_64.AppImage 到 ~/Apps

测试: `python3 -m unittest discover -s tests`
