// 概览: last backup, newest good snapshot, progress to the next good one, pause banner, doctor and timer,
// and the two main buttons: 立即备份 and 预览备份.
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Page {
    id: page
    required property Store store
    signal navigate(string key)

    readonly property var st: store.status
    readonly property var last: st ? st.last_auto : null
    // the last capture that made a commit; an auto run that was skipped or unchanged is not one
    readonly property string lastCapAt: st && st.head ? st.head.date : store.history.length ? store.history[0].date : ""
    readonly property bool lastFailed: !!(last && last.result === "failed")
    readonly property var good: st ? st.newest_good : null
    readonly property var tr: store.tracked
    readonly property var doc: store.doctor

    title: "概览"
    subtitle: "一键备份开发与桌面环境; 重装后恢复到最近一份「可靠」快照"
    actions: [
        Button {
            id: previewBtn
            text: "预览备份"
            iconName: "eye"
            loading: page.store.isBusy("preview")
            onClicked: page.openPreview()
        },
        Button {
            kind: "primary"
            text: page.store.isBusy("backup") ? "正在备份…" : "立即备份"
            iconName: "save"
            loading: page.store.isBusy("backup")
            onClicked: page.store.backupNow()
        }
    ]

    // every open scans again: against the local snapshot it takes about a second
    function openPreview() { store.preview(); preview.open(); }
    function showPreview() { preview.open(); } // opens without starting a scan (screenshot script)
    function closeAll() { preview.close(); }

    Banner {
        Layout.fillWidth: true
        visible: page.store.lastError !== ""
        tone: "error"
        title: "读不到 hako 的状态"
        text: page.store.lastError
        actionText: "重试"
        onAction: page.store.refreshAll()
    }
    Banner {
        Layout.fillWidth: true
        visible: !!(page.st && page.st.paused)
        tone: "warning"
        title: "自动备份已暂停"
        text: (page.st && page.st.paused_reason ? page.st.paused_reason + ". " : "")
              + "确认系统用着没问题后再恢复, 这样坏状态不会被当成可靠快照."
        actionText: "我确认没事, 恢复自动备份"
        onAction: page.store.ack()
    }

    // headline: last backup
    Card {
        Layout.fillWidth: true
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space4
            StatusLine {
                Layout.fillWidth: true
                iconName: page.lastFailed ? "circle-x" : page.lastCapAt ? "circle-check" : "circle-dot"
                text: page.lastFailed ? "上次自动备份失败 " + Fmt.ago(page.last.at)
                    : page.lastCapAt ? "上次备份 " + Fmt.ago(page.lastCapAt)
                    : page.store.loaded ? "还没有备份过" : "正在读取…"
                tone: page.lastFailed ? "danger" : page.lastCapAt ? "success" : "neutral"
            }
            Badge {
                visible: !!(page.st && page.st.timers && page.st.timers.auto)
                text: "每天自动备份"
                tone: "success"
                dot: true
            }
        }
        Text {
            Layout.fillWidth: true
            visible: !!(page.last && page.last.result === "skipped")
            text: page.last ? "今天的自动备份已跳过: " + (page.last.detail || "原因未知") + " (" + Fmt.ago(page.last.at) + ")" : ""
            color: Theme.textSecondary
            font.pixelSize: Theme.fontSmall
            wrapMode: Text.Wrap
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space6
            StatTile {
                Layout.fillWidth: true
                value: page.lastCapAt ? Fmt.when(page.lastCapAt) : "—"
                caption: page.st && page.st.head ? "上次备份 · " + Fmt.short(page.st.head.sha) : "上次备份"
            }
            StatTile {
                Layout.fillWidth: true
                value: page.good ? Fmt.when(page.good.date) : "暂无"
                caption: page.good ? "最新可靠快照 · " + Fmt.short(page.good.sha) : "最新可靠快照"
                tint: page.good ? Theme.success : Theme.textSecondary
            }
            StatTile {
                Layout.fillWidth: true
                value: String(page.store.history.length)
                caption: "快照总数"
            }
        }
    }

    // progress to the next good snapshot + recent timeline
    Card {
        Layout.fillWidth: true
        title: "下一个可靠快照"
        subtitle: "抓取后至少 3 次健康启动, 且超过 24 小时, 才会标为可靠"
        RowLayout {
            Layout.fillWidth: true
            visible: !!page.tr
            spacing: Theme.space4
            Text {
                text: page.tr ? Fmt.short(page.tr.sha) : ""
                color: Theme.textPrimary
                font.family: Theme.fontMono
                font.pixelSize: Theme.fontBody
            }
            ProgressBar {
                Layout.fillWidth: true
                thickness: 10
                tone: "success"
                value: page.tr ? Math.min(1, page.tr.healthy_boots / Math.max(1, page.tr.needed_boots)) : 0
            }
            Text {
                text: page.tr ? "健康启动 " + page.tr.healthy_boots + " / " + page.tr.needed_boots : ""
                color: Theme.textPrimary
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
            }
        }
        Text {
            Layout.fillWidth: true
            visible: !!page.tr
            text: page.tr ? "最早 " + Fmt.when(page.tr.good_after) + " (" + Fmt.ago(page.tr.good_after) + ") 成为可靠快照" : ""
            color: Theme.textSecondary
            font.pixelSize: Theme.fontSmall
            wrapMode: Text.Wrap
        }
        Text {
            visible: !page.tr
            text: "没有正在观察的快照"
            color: Theme.textSecondary
            font.pixelSize: Theme.fontBody
        }
        SnapshotStrip {
            visible: page.store.history.length > 0
            Layout.topMargin: Theme.space2
            snapshots: page.store.history
            onPicked: sha => { page.store.focusSha = sha; page.navigate("snapshots"); }
        }
    }

    // the lower row is built after the page switch has settled (first screen at once, this fills in)
    Staged {
        stage: 1
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space4
            Card {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.fillHeight: true
                title: "自检"
                subtitle: page.doc ? "检查于 " + Fmt.when(page.doc.checked_at) : ""
                actions: [ Button { size: "sm"; kind: "ghost"; text: "查看"; iconName: "chevron-right"; onClicked: page.navigate("doctor") } ]
                StatusLine {
                    Layout.fillWidth: true
                    iconName: "shield-check"
                    tone: page.doc ? Fmt.levelTone(page.doc.level) : "neutral"
                    readonly property var problems: page.doc ? page.doc.checks.filter(c => c.level === "warn" || c.level === "fail") : []
                    text: !page.doc ? "正在检查…" : problems.length === 0 ? "一切正常"
                        : problems[0].detail + (problems.length > 1 ? " 等 " + problems.length + " 项" : "")
                }
            }
            Card {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.fillHeight: true
                title: "自动备份"
                subtitle: "开机 45 分钟后与每天 21:00, 自检红灯就跳过"
                AutoTimerRow { store: page.store }
            }
        }
    }

    PreviewDialog {
        id: preview
        store: page.store
        motion: "expand"
        origin: previewBtn
        onShowAll: page.navigate("content")
    }
}
