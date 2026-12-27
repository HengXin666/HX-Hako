# 总入口方案 (HX Hub)

目标: 只开一个软件就能用博客搜音乐, 看运行内存, 管 hx-pxy 代理, 处理 ArchGuard 审批, 看 Hako 备份; 各模块仍分仓维护

## 现状

| 模块 | 仓库 | 形态 |
|---|---|---|
| HXLoLi Studio (博客, 搜音乐) | HXLoLi-Studio | Qt Quick AppImage, HX-UI-Qt |
| 运行内存查看 | mimonitor-toolbox / HX-Top | AppImage |
| hx-pxy 客户端 | hx-pxy `client/qt` | Qt Quick AppImage, HX-UI-Qt |
| 权限审批 | HX-ArchGuard | Qt 6 QML 常驻 agent |
| 备份 | HX-Hako `gui/` | Qt Quick, HX-UI-Qt |

五个里四个已经是 Qt Quick + HX-UI-Qt, 视觉和组件一致, 差的只是一个壳

## 方案: 壳 + 模块包

1. 每个仓库除了自己的 AppImage, 额外产出一个「模块包」: 一个 QML 模块 (静态插件或 .so) 和 `hx-module.json` (id, 名称, 图标, 入口 QML 类型, 版本, 需要的后台服务)
2. HX Hub 是一个独立仓库的 AppImage: `AppWindow` + `Sidebar`, 启动时读 `~/.local/share/hx-hub/modules/*/hx-module.json`, 每个模块一个侧栏项, 点到才 `Loader` 进来 (不用的模块不占内存)
3. 安装与更新: Hub 用 HxUpdater 同样的 GitHub Release 逻辑, 按模块各自的 Release 拉模块包; 模块包版本钉 HX-UI-Qt 主版本, 不一致时 Hub 提示而不加载
4. 常驻的东西 (ArchGuard 审批, hx-pxy 守护, Hako 定时器) 仍是各自的 systemd 服务, Hub 只是前端; 关掉 Hub 不影响它们. 托盘只留 Hub 一个图标, 审批弹窗由 ArchGuard 发通知, 点开跳进 Hub 对应页
5. 各模块独立 AppImage 继续发, Hub 是可选入口, 不强迫迁移

## 为什么不是一个大仓库

模块各有发版节奏和 CI (hx-pxy 有 Go 后端, Studio 有博客数据); 合仓后一个模块的构建失败会挡住全部. 模块包 + 清单让维护分开, 使用集中

## 先做什么

1. HX-UI-Qt 加 `ModuleHost` (按清单加载 QML 模块的 Loader 封装)
2. Hako 的 `gui/` 先拆成「页面 QML 模块 + 薄 main」, 当第一个模块包试点
3. 新开 HX-Hub 仓库, 先接 Hako 和 hx-pxy 两个
