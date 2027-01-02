// RestoreDialog: two steps. First the plan (restore --dry-run --at <sha>) with required steps marked;
// only after 开始恢复 the real restore runs, its output streamed into a log.
//   RestoreDialog { id: restore; store: store }  restore.ask(snapshotRow)
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import HxUi
import "fmt.js" as Fmt

Item {
    id: root
    required property Store store
    property var snap: null
    readonly property var plan: store.restorePlan
    readonly property bool planReady: !!(plan && !plan.error && plan.steps)
    readonly property bool suspect: !!(snap && snap.state === "suspect")

    function ask(s) { snap = s; store.planRestore(s.sha); confirm.open(); }
    function showRun(s) {   // screenshots: the log view with a plan's steps as output
        snap = s;
        store.restoreState = "running";
        store.restoreLog = "$ hako restore --at " + s.sha + "\n"
            + "[1/8] packages: 安装 72 个包 … 完成\n[2/8] apps: 安装 5 个 Flatpak 应用 … 完成\n"
            + "[3/8] vscode-user: 写入 8 个文件, 替换 2 个 … 完成\n[4/8] vscode-extensions: 安装 41 个扩展 …\n";
        run.open();
    }
    function start() { confirm.close(); store.restore(snap.sha); run.open(); }
    function closeAll() { confirm.close(); run.close(); store.restoreState = ""; }

    Dialog {
        id: confirm
        title: root.snap ? "恢复到 " + Fmt.short(root.snap.sha) + " (" + Fmt.when(root.snap.date) + ")?" : ""
        text: "下面是将要执行的步骤. 被换下的文件会移到 ~/.hako-displaced/, 中断后重跑会从断点继续."
        iconName: root.snap && root.snap.state === "suspect" ? "triangle-alert" : "rotate-ccw"
        iconColor: root.snap && root.snap.state === "suspect" ? Theme.destructive : Theme.brand
        dialogWidth: 600

        RowLayout {
            visible: !root.plan
            spacing: Theme.space2
            Spinner { running: !root.plan && confirm.visible }
            Text { text: "正在生成恢复计划…"; color: Theme.textSecondary; font.pixelSize: Theme.fontBody }
        }
        Banner {
            Layout.fillWidth: true
            visible: !!(root.plan && root.plan.error)
            tone: "error"
            title: "生成计划失败"
            text: root.plan && root.plan.error ? root.plan.error : ""
        }
        Banner {
            Layout.fillWidth: true
            visible: !!(root.snap && root.snap.state === "suspect")
            tone: "warning"
            title: "这是可疑快照"
            text: "建议改用最近的可靠快照. 仍要恢复就按住「按住恢复」."
        }
        Repeater {
            model: root.planReady ? root.plan.steps : []
            delegate: RowLayout {
                id: step
                required property var modelData
                required property int index
                Layout.fillWidth: true
                spacing: Theme.space3
                Text {
                    text: String(step.index + 1)
                    color: Theme.textFaint
                    font.family: Theme.fontMono
                    font.pixelSize: Theme.fontSmall
                    Layout.preferredWidth: 16
                }
                Icon { name: Fmt.moduleIcon(step.modelData.module); size: 15; color: Theme.textSecondary }
                Text {
                    text: step.modelData.action
                    color: Theme.textPrimary
                    font.pixelSize: Theme.fontBody
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                Text {
                    text: step.modelData.id.replace(/^item:/, "")
                    color: Theme.textSecondary
                    font.family: Theme.fontMono
                    font.pixelSize: Theme.fontSmall
                }
                Badge {
                    text: step.modelData.required ? "必需" : "可选"
                    tone: step.modelData.required ? "brand" : "neutral"
                }
            }
        }
        buttons: [
            Button { text: "取消"; onClicked: confirm.close() },
            Button {
                visible: !root.suspect
                kind: "primary"
                text: "开始恢复"
                iconName: "rotate-ccw"
                enabled: root.planReady && !root.store.isBusy("restore")
                onClicked: root.start()
            },
            // a suspect snapshot may bring the problem back: hold to confirm instead of one click
            HoldButton {
                visible: root.suspect
                kind: "danger"
                text: "按住恢复"
                iconName: "rotate-ccw"
                enabled: root.planReady && !root.store.isBusy("restore")
                onConfirmed: root.start()
            }
        ]
    }

    Dialog {
        id: run
        readonly property string st: root.store.restoreState
        title: st === "running" ? "正在恢复…" : st === "done" ? "恢复完成" : st === "failed" ? "恢复失败" : "恢复"
        text: st === "running" ? "请不要关机; 窗口可以关, 恢复会在后台继续"
            : st === "done" ? "注销重新登录后桌面设置全部生效" : ""
        iconName: st === "done" ? "circle-check" : st === "failed" ? "circle-x" : "rotate-ccw"
        iconColor: st === "done" ? Theme.success : st === "failed" ? Theme.destructive : Theme.brand
        dialogWidth: 640
        closePolicy: st === "running" ? T.Popup.NoAutoClose : T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutside

        ProgressBar { Layout.fillWidth: true; indeterminate: run.st === "running"; visible: run.st === "running" }
        CodeEditor {
            Layout.fillWidth: true
            implicitHeight: 240
            readOnly: true
            text: root.store.restoreLog
        }
        buttons: [
            Button { text: "关闭"; kind: run.st === "running" ? "secondary" : "primary"; onClicked: run.close() }
        ]
    }
}
