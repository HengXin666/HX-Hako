// ItemRow: one capture item: id, change and secret badges, file count, size. Secret hits list under it.
//   ItemRow { item: { id, module, files, bytes, secrets, skipped, changed } }
import QtQuick
import QtQuick.Layouts
import HxUi

ColumnLayout {
    id: root
    property var item: ({})
    readonly property var secrets: item.secrets || []
    readonly property var skipped: item.skipped || []
    spacing: 2
    Layout.fillWidth: true

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 30
        spacing: Theme.space2
        Icon {
            name: root.secrets.length ? "key" : "file-text"
            size: 15
            color: root.secrets.length ? Theme.warning : Theme.mutedForeground
        }
        Text {
            text: root.item.id || ""
            color: Theme.foreground
            font.pixelSize: Theme.fontBody
            font.family: Theme.fontMono
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        Badge { visible: root.secrets.length > 0; text: "含密钥, 未备份"; tone: "warning"; iconName: "triangle-alert" }
        Badge { visible: root.skipped.length > 0; text: "跳过 " + root.skipped.length; tone: "neutral" }
        Badge { visible: !!root.item.changed; text: "有变化"; tone: "brand"; dot: true }
        Text {
            text: (root.item.files || 0) + " 个文件"
            color: Theme.mutedForeground
            font.pixelSize: Theme.fontSmall
            Layout.preferredWidth: 70
            horizontalAlignment: Text.AlignRight
        }
        Text {
            text: HxUtil.formatBytes(root.item.bytes || 0)
            color: Theme.foreground
            font.pixelSize: Theme.fontSmall
            font.family: Theme.fontMono
            Layout.preferredWidth: 76
            horizontalAlignment: Text.AlignRight
        }
    }
    Repeater {
        model: root.secrets
        delegate: Text {
            required property string modelData
            Layout.fillWidth: true
            Layout.leftMargin: 23
            text: "命中: " + modelData
            color: Theme.warning
            font.pixelSize: Theme.fontSmall
            elide: Text.ElideRight
        }
    }
}
