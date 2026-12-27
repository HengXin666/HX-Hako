// HX-Hako window: AppWindow + Sidebar + one page at a time. Also the screenshot script (shotList /
// prepareShot / finishShot) the C++ Shooter drives.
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
        { key: "overview", title: "概览", icon: "layout-dashboard" },
        { key: "snapshots", title: "快照", icon: "git-branch" },
        { key: "browse", title: "快照内容", icon: "folder-open" },
        { key: "doctor", title: "自检", icon: "shield-check" },
        { key: "content", title: "下次备份预览", icon: "package" },
        { key: "settings", title: "设置", icon: "settings" }
    ]
    readonly property string docLevel: appStore.doctor ? appStore.doctor.level : ""

    width: shooting ? 1268 : 1180
    height: shooting ? 828 : 780
    minimumWidth: 900
    minimumHeight: 600
    visible: true
    title: "HX-Hako"
    titleText: "HX-Hako · 环境备份与恢复"

    function go(key) {
        for (let i = 0; i < pages.length; ++i) if (pages[i].key === key) page = i;
    }

    Settings {
        id: prefs
        property string themeMode: "system"
    }
    Component.onCompleted: {
        Theme.mode = startTheme !== "" ? startTheme : prefs.themeMode;
        go(startPage);
        appStore.refreshAll();
    }
    function setThemeMode(mode) { Theme.mode = mode; prefs.themeMode = mode; }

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
        IconButton {
            iconName: "refresh-cw"
            tip: "刷新"
            onClicked: appStore.refreshRemote()
        },
        IconButton {
            iconName: Theme.dark ? "sun" : "moon"
            tip: Theme.dark ? "浅色" : "深色"
            onClicked: win.setThemeMode(Theme.dark ? "light" : "dark")
        }
    ]

    sidebar: Sidebar {
        appName: "HX-Hako"
        appVersion: "v" + Qt.application.version
        appIcon: "qrc:/icons/hx-hako.png"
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
                onClicked: win.page = index
            }
        }
        footer: [
            SidebarItem {
                text: "设置"
                iconName: "settings"
                selected: win.page === 5
                onClicked: win.page = 5
            }
        ]
    }

    Loader {
        id: pageLoader
        anchors.fill: parent
        sourceComponent: [overview, snapshots, browse, doctor, content, settings][win.page]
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
        SettingsPage {
            store: appStore
            updater: win.updateOwner !== "" ? hxUpdater : null
            onThemeChosen: mode => win.setThemeMode(mode)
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
                { page: 0, extra: "paused", file: "paused" }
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
        if (shot.extra === "preview") pageLoader.item.openPreview();
        else if (shot.extra === "preview-progress") showPreviewProgress();
        else if (shot.extra === "restore") pageLoader.item.openRestore(3);
        else if (shot.extra === "running") pageLoader.item.showRunning(3);
        else if (shot.extra === "kdeglobals") pageLoader.item.pickFile("kde-look", "kdeglobals");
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
        pageLoader.item.showPreview();
    }
    function finishShot(shot) {
        if (shot.extra === "preview-progress") {
            const b = Object.assign({}, appStore.busy); delete b["preview"]; appStore.busy = b;
        }
        if (pageLoader.item && pageLoader.item.closeAll) pageLoader.item.closeAll();
        if (savedStatus) { appStore.status = savedStatus; savedStatus = null; }
        clearToasts();
    }
}
