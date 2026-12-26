# HX-Hako 设计

一个命令备份开发与桌面环境, 重装后一个命令恢复到「最舒适的那份」

## 数据形状

- 清单 `hako.toml`: 条目登记表, 每条 `id`, `module` (vscode / agents / desktop / shell / packages / apps), `kind` (file / dir / command), `src` (相对 `~`), `include` / `exclude` 通配, `secret_scan` (默认开), `hosts` (空表示所有主机)
- 数据仓库: 一个私有 git 仓库, 树里是 `files/<id>/...` 和 `packages/*.txt`, `apps.txt`, `meta.json` (主机名, 内核, 抓取时间, 本次启动 id). 每次 capture 是一个提交; git 就是版本库
- 健康标记: git 标签. `good/<日期>` 表示这份经过验证, `suspect/<日期>` 表示抓取后那次启动没有正常关机

## 防循环暴毙

三层, 由外到内

1. 只备份体验层. 系统层 (驱动, 内核, fstab, 引导, `/etc`) 不进备份, 每次重建都用发行版默认值; 清单里写到这些路径会被代码里的拒收表直接拒掉
2. 恢复默认取最近的 `good/*`, 不取最新提交. 一份提交要变成 good, 需要: 抓取之后至少 3 次健康启动, 且距抓取超过 24 小时. 健康启动 = 上一次启动以 `Journal stopped` 正常结束, 且本次登录 15 分钟后 plasmashell 还在跑. `hako health` 由用户级 systemd 定时器调用
3. 上一次启动异常结束时: 那次启动期间产生的提交打 `suspect/*`, 并暂停自动抓取, 直到 `hako ack`. 这样坏状态进不了 good, 恢复也不会选到它

恢复按模块分段, 每段完成写入进度文件, 重跑从断点继续 (幂等). 某个模块恢复后出问题, `hako restore --only <模块> --at <提交>` 单独退回

## 密钥

capture 对每个文本文件做模式扫描 (API key, token, password 字段, 私钥头). 命中的文件不写入, 在输出里列出; 清单里可以给单个条目写 `secret_scan = false`. 凭据文件 (`auth.json` 等) 在默认排除表里. 加密存储留给后续接 HX-DataLock

## 裸机一条命令

```
curl -fsSL https://raw.githubusercontent.com/BileCig518/HX-Hako/main/bootstrap/install.sh | bash -s -- --root /dev/nvme1n1p4 --keep-home /dev/nvme1n1p3 --data git@github.com:BileCig518/hx-hako-data.git
```

在 Arch ISO 里跑, 只用 bash 和 ISO 自带工具

1. 确认目标盘 (列出分区, 要求输入分区名确认); 只格式化 `--root`, `--keep-home` 原样挂载
2. pacstrap 最小系统 (base linux linux-firmware intel-ucode grub efibootmgr os-prober networkmanager sudo zsh git python)
3. chroot: 时区, locale zh_CN.UTF-8, 主机名, 用户, GRUB (带 os-prober 找 Windows), 启用 NetworkManager 与 sddm
4. `--keep-home` 时 `/home` 不格式化, 但体验层仍从 good 快照覆盖, 被换下的文件移到 `~/.hako-displaced/<时间>/`; 坏状态如果在 `/home` 里也会被换掉
5. 装一个一次性的首启用户单元: 第一次登录后跑 `hako restore` (软件清单, 再体验层), 完成后自删

`--dry-run` 只打印将执行的命令

## 以后

- 总的 QML AppImage (用 HX-UI-Qt): 把博客搜音乐, 运行内存查看, hx-pxy, ArchGuard 审批和 Hako 备份放进一个壳; Hako 现在的 CLI 输出 JSON (`--json`), 方便壳直接调用
