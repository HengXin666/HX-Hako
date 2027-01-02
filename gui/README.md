# hx-hako (GUI)

Qt Quick 桌面界面, 组件全部来自 HX-UI-Qt (0.25 现代界面: 玻璃侧栏, Codex 标题栏, PageHost 切页, Ctrl+K 命令面板, 设置页可选实色 / 毛玻璃 / 液态玻璃). 只通过 `hako <命令> --json` (见 `../docs/cli-json.md`) 读写, 不碰数据仓库

快捷键: Ctrl+K 命令面板 (页面, 立即备份, 预览, 自检, 最近的快照), Ctrl+Shift+L 深浅色, Ctrl+B 侧栏, F5 刷新, Ctrl+, 设置

页面: 概览 (立即备份 / 预览备份 / 暂停时恢复自动备份), 快照 (时间线, 表格, 先看计划再恢复, 查看内容), 快照内容 (`hako show`: 条目, 文件, 只读查看文本), 自检, 下次备份预览 (`capture --dry-run`), 设置

```sh
cmake -S gui -B build/gui -G Ninja   # HX-UI-Qt 地址由 origin 推出; 推不出时加 -DHXUI_GIT=<url>
cmake --build build/gui && ctest --test-dir build/gui
HAKO_FIXTURES=gui/fixtures build/gui/hx-hako                     # 用样例数据跑
QT_QPA_PLATFORM=offscreen HAKO_FIXTURES=gui/fixtures build/gui/hx-hako --screenshot-dir shots --screenshot-all
gui/packaging/build-appimage.sh      # gui/dist/HX-Hako-<版本>-x86_64.AppImage
```

找 hako 的顺序: `$HAKO_BIN`, PATH 上的 `hako`, `~/.local/bin/hako` (setup-venv 写的, 从桌面菜单启动时 PATH 里常常没有), 最后 `python3 -m hako` (AppImage 自带的包在 `usr/share/hx-hako`, 连同 hx-git-db; 字节码缓存放 `~/.cache/hx-hako/pycache`). 子进程的 stdin 是关着的, 并设 `GIT_TERMINAL_PROMPT=0`, 要密码时立刻报错而不是挂住.
预览备份和立即备份读 capture 的 stderr 进度事件 (cli-json.md): 阶段, 进度条, 扫完的模块逐个出现, 可以停止. 样例数据模式下 `<命令>[-dry-run].progress.ndjson` 会按 `HAKO_FIXTURE_STEP_MS` (默认 40 ms) 的间隔回放.
发版: 改 `CMakeLists.txt` 的 `project(VERSION)`, 推 `gui-v<版本>` 标签
