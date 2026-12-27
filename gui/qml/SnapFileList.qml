// SnapFileList: the files of one snapshot item. Text files open in the viewer; a blob item lists the
// members of its 大文件包 (kept as a Release asset, not viewable); secret hits that were not backed up last.
//   SnapFileList { item: it; selectedPath: p; onOpened: path => store.openFile(it.id + "/" + path) }
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

ColumnLayout {
    id: root
    property var item: null
    property string selectedPath: ""
    readonly property bool isBlob: !!(item && item.blob)
    readonly property var files: item ? item.files || [] : []
    readonly property var secrets: item ? item.secret_skipped || [] : []
    readonly property var redacted: item ? item.redacted || [] : []
    signal opened(string path)
    spacing: Theme.space2

    Banner {
        Layout.fillWidth: true
        visible: root.isBlob
        tone: "info"
        title: "大文件包 · " + (root.isBlob ? root.item.blob.files + " 个文件, " + Fmt.size(root.item.blob.bytes) : "")
        text: root.isBlob ? "存在 Release 资产 " + root.item.blob.asset + " 里, 不进 git; 这里只列成员, 不能直接打开" : ""
    }

    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: root.files
        B.ScrollBar.vertical: ScrollBar {}
        delegate: Rectangle {
            id: row
            required property var modelData
            readonly property bool viewable: !root.isBlob && row.modelData.text !== false
            readonly property bool selected: modelData.path === root.selectedPath
            width: ListView.view.width
            height: 34
            radius: Theme.radiusMd
            color: selected ? Theme.brandSoft : hover.hovered && viewable ? Theme.hover : "transparent"
            HoverHandler { id: hover; cursorShape: row.viewable ? Qt.PointingHandCursor : Qt.ArrowCursor }
            TapHandler { enabled: row.viewable; onTapped: root.opened(row.modelData.path) }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.space2
                anchors.rightMargin: Theme.space3
                spacing: Theme.space2
                Icon {
                    name: root.isBlob ? "package" : row.viewable ? "file-text" : "lock"
                    size: 14
                    color: row.selected ? Theme.brand : Theme.mutedForeground
                }
                Text {
                    text: row.modelData.path
                    color: row.viewable ? (row.selected ? Theme.brand : Theme.foreground) : Theme.mutedForeground
                    font.pixelSize: Theme.fontSmall
                    font.family: Theme.fontMono
                    elide: Text.ElideMiddle
                    Layout.fillWidth: true
                }
                Text {
                    text: Fmt.size(row.modelData.bytes)
                    color: Theme.mutedForeground
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontMono
                }
            }
        }
    }

    Text {
        visible: root.item !== null && root.files.length === 0
        text: "这个条目在快照里没有文件"
        color: Theme.mutedForeground
        font.pixelSize: Theme.fontSmall
    }

    Repeater {
        model: root.secrets
        delegate: RowLayout {
            required property string modelData
            Layout.fillWidth: true
            spacing: Theme.space2
            Icon { name: "triangle-alert"; size: 14; color: Theme.warning }
            Text {
                text: "疑似密钥, 没备份: " + modelData
                color: Theme.warning
                font.pixelSize: Theme.fontCaption
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }
    }
    Repeater {
        model: root.redacted
        delegate: RowLayout {
            required property string modelData
            Layout.fillWidth: true
            spacing: Theme.space2
            Icon { name: "key"; size: 14; color: Theme.mutedForeground }
            Text {
                text: "密钥值已换成占位符, 恢复时保留本机的值: " + modelData
                color: Theme.mutedForeground
                font.pixelSize: Theme.fontCaption
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }
    }
}
