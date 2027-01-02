// HX-Hako window: AppWindow (HX-UI-Qt modern shell: glass Sidebar, flat Codex title bar, Ctrl+K palette) with
// the pages in a PageHost (crossfade + rise, new pages incubated off the click, the last few kept alive) under
// the updater's UpdateBanner. Also the screenshot script (shotList / prepareShot / finishShot) the C++ Shooter drives.
import QtQuick
import QtQuick.Layouts
import QtCore
import HxUi
import "fmt.js" as Fmt

AppWindow {
    id: win
    required property QtObject hako
    property string startPage: "overview"
    property string startTheme: ""
    property bool shooting: false
    property string updateOwner: ""
    property int page: 0

    readonly property var pages: [
        { key: "overview", title: "概览", icon: "layout-dashboard", keywords: "overview backup 备份" },
        { key: "snapshots", title: "快照", icon: "git-branch", keywords: "snapshots history restore 恢复" },
        { key: "browse", title: "快照内容", icon: "folder-open", keywords: "browse files show 文件" },
        { key: "doctor", title: "自检", icon: "shield-check", keywords: "doctor check 检查" },
        { key: "content", title: "下次备份预览", icon: "package", keywords: "capture preview dry-run 预览" },
        { key: "settings", title: "设置", icon: "settings", keywords: "settings theme update 主题 更新" }
    ]
    readonly property string docLevel: appStore.doctor ? appStore.doctor.level : ""
    readonly property Item currentPage: pageHost.currentItem

    width: shooting ? 1268 : 1180
    height: shooting ? 828 : 780
    minimumWidth: 900
    minimumHeight: 600
    visible: true
    title: "HX-Hako"
    titleCrumbs: ["HX-Hako", pages[page].title]
    titleSize: Theme.fontSmall
    titleTopMargin: Theme.titleContentOffset
    commandPalette: palette

    function go(key) {
        for (let i = 0; i < pages.length; ++i) if (pages[i].key === key) page = i;
    }

    Settings {
        id: prefs
        property string themeMode: "system"
    }
    Component.onCompleted: {
        // preset, material and edits from 设置 → 外观 survive a restart; shots always start from the default look
        if (!shooting) Theme.engine.persistent = true;
        Theme.mode = startTheme !== "" ? startTheme : prefs.themeMode;
        go(startPage);
        appStore.refreshAll();
    }
    function setThemeMode(mode) { Theme.mode = mode; prefs.themeMode = mode; }
    // dark <-> light as a circular wave from (x, y) in window coordinates; none = the window centre
    function toggleTheme(x, y) {
        themeFx.run(x, y, () => win.setThemeMode(Theme.dark ? "light" : "dark"));
    }
    ThemeTransition { id: themeFx }
    Shortcut { sequences: ["Ctrl+Shift+L"]; onActivated: win.toggleTheme() }
    Shortcut { sequences: ["Ctrl+B"]; onActivated: win.toggleSidebar() }
    Shortcut { sequences: ["F5", "Ctrl+R"]; onActivated: appStore.refreshRemote() }
    Shortcut { sequences: ["Ctrl+,"]; onActivated: win.go("settings") }

    Store {
        id: appStore
        hako: win.hako
        onNotify: (text, kind) => { if (!win.shooting) win.toast(text, kind); }
    }

    HxUpdater {
        id: hxUpdater
        owner: win.updateOwner
        repo: "HX-Hako"
        currentVersion: Qt.application.version
        assetPattern: "HX-Hako-{version}-{arch}.AppImage"
        tagPrefix: "gui-v"
        urlEnv: "HX_HAKO_UPDATE_URL"
        settingsGroup: "update"
        Component.onCompleted: if (win.updateOwner !== "" && !win.shooting) checkOnStartup()
    }

    titleActions: [
        TitleBarButton {
            size: Theme.controlHeightSm
            iconSize: Theme.sidebarIconSize
            iconName: "refresh-cw"
            tip: "刷新 (F5)"
            onClicked: appStore.refreshRemote()
        },
        TitleBarButton {
            size: Theme.controlHeightSm
            iconSize: Theme.sidebarIconSize
            iconName: Theme.dark ? "sun" : "moon"
            tip: (Theme.dark ? "浅色" : "深色") + " (Ctrl+Shift+L)"
            onClicked: { const p = mapToItem(null, width / 2, height / 2); win.toggleTheme(p.x, p.y); }
        }
    ]

    sidebar: Sidebar {
        appName: "HX-Hako"
        appVersion: "v" + Qt.application.version
        appIcon: "qrc:/icons/hx-hako.png"
        paletteIcon: "search"
        SidebarSection { text: "备份" }
        Repeater {
            model: win.pages.slice(0, 5)
            delegate: SidebarItem {
                required property var modelData
                required property int index
                text: modelData.title
                iconName: modelData.icon
                selected: win.page === index
                count: modelData.key === "snapshots" ? appStore.history.length
                     : modelData.key === "content" && appStore.capture ? appStore.capture.items.length
                     : modelData.key === "browse" && appStore.snapshot && appStore.snapshot.summary ? appStore.snapshot.summary.items : -1
                badge: modelData.key === "doctor" && (win.docLevel === "warn" || win.docLevel === "fail")
                       ? Fmt.levelText(win.docLevel) : modelData.key === "overview" && appStore.status && appStore.status.paused
                       ? "已暂停" : ""
                badgeTone: modelData.key === "doctor" ? Fmt.levelTone(win.docLevel) : "warning"
                status: modelData.key === "overview" && appStore.isBusy("backup") ? "busy"
                      : modelData.key === "content" && appStore.isBusy("preview") ? "busy" : ""
                onClicked: win.page = index
            }
        }
        footer: [
            SidebarItem {
                text: "设置"
                iconName: "settings"
                selected: win.page === 5
                badge: hxUpdater.state === "available" || hxUpdater.state === "ready" ? "新版" : ""
                badgeTone: "brand"
                onClicked: win.page = 5
            }
        ]
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        UpdateBanner {
            Layout.fillWidth: true
            updater: win.updateOwner !== "" && !win.shooting ? hxUpdater : null
            onNotesRequested: win.go("settings")
        }
        // the page area: crossfade + rise between pages, new pages incubate off the click, the last three stay alive
        // hidden; shots create synchronously and keep nothing, so every shot starts from a fresh page
        PageHost {
            id: pageHost
            Layout.fillWidth: true
            Layout.fillHeight: true
            current: win.pages[win.page].key
            order: win.pages.map(p => p.key)
            asynchronous: !win.shooting
            cacheSize: win.shooting ? 0 : 3
            pages: ({ overview: overview, snapshots: snapshots, browse: browse, doctor: doctor, content: content,
                      settings: settings })
        }
    }
    Component { id: overview; OverviewPage { store: appStore; onNavigate: key => win.go(key) } }
    Component {
        id: snapshots
        SnapshotsPage { store: appStore; onBrowse: sha => { appStore.loadSnapshot(sha); win.go("browse"); } }
    }
    Component { id: browse; BrowsePage { store: appStore } }
    Component { id: doctor; DoctorPage { store: appStore } }
    Component { id: content; ContentPage { store: appStore } }
    Component {
        id: settings
        PrefsPage {
            store: appStore
            updater: win.updateOwner !== "" ? hxUpdater : null
            onThemeChosen: mode => win.setThemeMode(mode)
        }
    }

    CommandPalette {
        id: palette
        placeholderText: "搜索页面和命令…"
        model: {
            const out = win.pages.map((p, i) => ({ group: "页面", title: p.title, icon: p.icon, keywords: p.keywords,
                                                  action: () => win.page = i }));
            out.push({ group: "命令", title: "立即备份", icon: "save", keywords: "backup capture commit",
                       enabled: !appStore.isBusy("backup"), action: () => appStore.backupNow() });
            out.push({ group: "命令", title: "预览备份", icon: "eye", keywords: "preview dry-run",
                       action: () => { win.go("overview"); Qt.callLater(() => { if (win.currentPage && win.currentPage.openPreview) win.currentPage.openPreview(); }); } });
            out.push({ group: "命令", title: "重新自检", icon: "shield-check", keywords: "doctor check",
                       action: () => { win.go("doctor"); appStore.refreshDoctor(); } });
            out.push({ group: "命令", title: "刷新", icon: "refresh-cw", shortcut: "F5", keywords: "refresh reload",
                       action: () => appStore.refreshRemote() });
            out.push({ group: "命令", title: Theme.dark ? "切换到浅色" : "切换到深色", icon: Theme.dark ? "sun" : "moon",
                       keywords: "theme dark light 主题 明暗", shortcut: "Ctrl+Shift+L", action: () => win.toggleTheme() });
            out.push({ group: "命令", title: win.sidebar.collapsed ? "展开侧栏" : "收起侧栏", icon: "panel-left",
                       keywords: "sidebar", shortcut: "Ctrl+B", action: () => win.toggleSidebar() });
            for (const s of appStore.history.slice(0, 8))
                out.push({ group: "快照", title: Fmt.short(s.sha) + "  " + Fmt.when(s.date), subtitle: Fmt.stateText(s.state),
                           icon: "git-branch", keywords: s.sha + " " + (s.changed || []).join(" "),
                           action: () => { appStore.loadSnapshot(s.sha); win.go("browse"); } });
            return out;
        }
    }

    // ---- screenshot script ----
    function shotList() {
        const out = [];
        for (const theme of ["dark", "light"]) {
            for (let i = 0; i < pages.length; ++i)
                out.push({ theme: theme, page: i, file: theme + "-" + String(i + 1).padStart(2, "0") + "-" + pages[i].key });
            const extras = [
                { page: 0, extra: "preview", file: "preview-dialog", wait: 3500 }, // fixture progress replays first
                { page: 0, extra: "preview-progress", file: "preview-progress" },
                { page: 1, extra: "restore", file: "restore-dialog" },
                { page: 1, extra: "running", file: "restore-running" },
                { page: 2, extra: "kdeglobals", file: "browse-kdeglobals" },
                { page: 0, extra: "paused", file: "paused" },
                { page: 5, extra: "appearance", file: "settings-appearance" },
                { page: 0, extra: "palette", file: "command-palette" },
                { page: 0, extra: "liquid", file: "liquid-glass" }
            ];
            extras.forEach((e, k) => out.push(Object.assign({}, e, { theme: theme,
                file: theme + "-" + String(pages.length + k + 1).padStart(2, "0") + "-" + e.file })));
        }
        return out;
    }
    // the shooter waits for this before each grab: with real data the pages fill in from slow commands
    function shotReady() {
        for (const k in appStore.pending) return false;
        return true;
    }
    property var savedStatus: null
    function prepareShot(shot) {
        Theme.mode = shot.theme;
        page = shot.page;
        const it = pageHost.currentItem;
        if (shot.extra === "preview") it.openPreview();
        else if (shot.extra === "preview-progress") showPreviewProgress();
        else if (shot.extra === "restore") it.openRestore(3);
        else if (shot.extra === "running") it.showRunning(3);
        else if (shot.extra === "kdeglobals") it.pickFile("kde-look", "kdeglobals");
        else if (shot.extra === "appearance") it.showSection(1);
        else if (shot.extra === "palette") palette.open();
        else if (shot.extra === "liquid") Theme.engine.applyPreset("Liquid Glass");
        else if (shot.extra === "paused") {
            savedStatus = appStore.status;
            appStore.status = Object.assign({}, appStore.status || {}, { paused: true,
                paused_reason: "12月24日那次启动没有正常关机, 期间的快照 e21d7b3 已标为可疑",
                last_auto: { at: appStore.status && appStore.status.last_auto ? appStore.status.last_auto.at : "", result: "skipped", detail: "自动备份已暂停" } });
        }
    }
    // mid-scan: the first half of the recorded events, frozen (the replay itself is timing-bound)
    function showPreviewProgress() {
        const evs = hako.fixtureEvents("capture-dry-run");
        const b = Object.assign({}, appStore.busy); b["preview"] = true; appStore.busy = b;
        appStore.previewError = "";
        appStore.previewProgress = null;
        const stop = evs.findIndex(e => e.event === "item" && e.done >= Math.ceil(e.total * 0.55));
        for (const ev of evs.slice(0, stop < 0 ? evs.length : stop + 2)) appStore.applyProgress("preview", ev);
        pageHost.currentItem.showPreview();
    }
    function finishShot(shot) {
        if (shot.extra === "preview-progress") {
            const b = Object.assign({}, appStore.busy); delete b["preview"]; appStore.busy = b;
        }
        const it = pageHost.currentItem;
        if (it && it.closeAll) it.closeAll();
        if (shot.extra === "palette") palette.close();
        if (shot.extra === "liquid") Theme.engine.applyPreset("HX");
        if (savedStatus) { appStore.status = savedStatus; savedStatus = null; }
        clearToasts();
    }
}
