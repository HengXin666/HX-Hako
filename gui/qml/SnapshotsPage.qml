// 快照: the time line and table of history --json; pick one to see it and restore it.
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Page {
    id: page
    required property Store store
    property int sel: -1
    signal browse(string sha)
    readonly property var snap: sel >= 0 && sel < store.history.length ? store.history[sel] : null

    title: "快照"
    subtitle: "每次备份是一个快照. 恢复时默认用最近的「可靠」快照; 「可疑」是抓取后那次启动没有正常关机"
    actions: [
        Button {
            size: "sm"
            text: "刷新"
            iconName: "refresh-cw"
            loading: page.store.isBusy("history")
            onClicked: page.store.refreshRemote()
        }
    ]

    function indexOf(sha) {
        for (let i = 0; i < store.history.length; ++i) if (store.history[i].sha === sha) return i;
        return -1;
    }
    function pick(i) { sel = i; table.selectedRow = i; }
    function focusRow(i) { pick(i); if (i >= 0) Qt.callLater(() => page.scrollTo(detail)); }
    Component.onCompleted: if (store.focusSha !== "") { focusRow(indexOf(store.focusSha)); store.focusSha = ""; }
    function openRestore(i) { pick(i); restore.ask(store.history[i]); }
    function showRunning(i) { pick(i); restore.showRun(store.history[i]); }
    function closeAll() { restore.closeAll(); }

    Card {
        Layout.fillWidth: true
        visible: page.store.history.length > 0
        title: "时间线"
        actions: [
            Badge { text: "可靠"; tone: "success"; dot: true },
            Badge { text: "观察中"; tone: "neutral"; dot: true },
            Badge { text: "可疑"; tone: "danger"; dot: true }
        ]
        SnapshotStrip {
            snapshots: page.store.history
            selectedSha: page.snap ? page.snap.sha : ""
            onPicked: sha => page.focusRow(page.indexOf(sha))
        }
    }

    EmptyState {
        Layout.fillWidth: true
        visible: page.store.history.length === 0 && !page.store.isBusy("history")
        iconName: "inbox"
        title: "还没有快照"
        text: "在概览页点「立即备份」创建第一个"
    }

    DataTable {
        id: table
        Layout.fillWidth: true
        visible: page.store.history.length > 0
        implicitHeight: 40 + Math.min(page.store.history.length, 8) * rowHeight
        rows: page.store.history
        sortLocally: false
        columns: [
            { key: "date", title: "时间", width: 150, format: v => Fmt.when(v) },
            { key: "sha", title: "提交", width: 96, mono: true, format: v => Fmt.short(v) },
            { key: "host", title: "主机", width: 80 },
            { key: "state", title: "状态", width: 96, format: v => Fmt.stateText(v), badge: v => Fmt.stateTone(v) },
            { key: "changed", title: "变化的条目", flex: 1, format: v => (v || []).join(", ") },
            { key: "browse", icon: "eye", tip: "查看内容", width: 40 }
        ]
        onCellAction: (row, key, data) => page.browse(data.sha)
        onSelectedRowChanged: page.sel = selectedRow
        onRowActivated: (row, data) => page.openRestore(row)
    }

    Card {
        id: detail
        Layout.fillWidth: true
        visible: !!page.snap
        title: page.snap ? "快照 " + Fmt.short(page.snap.sha) : ""
        subtitle: page.snap ? Fmt.when(page.snap.date) + " · " + Fmt.ago(page.snap.date) : ""
        actions: [
            Button {
                text: "查看内容"
                iconName: "eye"
                onClicked: page.browse(page.snap.sha)
            },
            Button {
                kind: page.snap && page.snap.state === "suspect" ? "danger" : "primary"
                text: "恢复这个快照"
                iconName: "rotate-ccw"
                onClicked: page.openRestore(page.sel)
            }
        ]
        Banner {
            Layout.fillWidth: true
            visible: !!(page.snap && page.snap.state === "suspect")
            tone: "error"
            title: "这个快照可疑"
            text: "抓取它之后的那次启动没有正常关机, 恢复它可能把问题带回来."
        }
        KeyValueRow { key: "状态"; value: page.snap ? Fmt.stateText(page.snap.state) : "" }
        KeyValueRow { key: "主机"; value: page.snap ? page.snap.host : "" }
        KeyValueRow { key: "标签"; value: page.snap && page.snap.tags.length ? page.snap.tags.join(", ") : "无"; mono: true }
        KeyValueRow { key: "变化的条目"; value: page.snap ? page.snap.changed.join(", ") : ""; wrap: true }
        KeyValueRow { key: "提交说明"; value: page.snap ? page.snap.subject : ""; mono: true; copyable: true }
    }

    RestoreDialog { id: restore; store: page.store }
}
