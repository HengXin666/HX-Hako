// SnapFileList: the files of one snapshot item (HxUi DetailList). Text files open in the viewer; a blob item lists the
// members of its 大文件包 (kept as a Release asset, not viewable); secret hits that were not backed up last.
//   SnapFileList { item: it; selectedPath: p; onOpened: path => store.openFile(it.id + "/" + path) }
import QtQuick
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

    // the files in HxUi's DetailList: a text file opens in the viewer when picked (click, Up / Down, Enter);
    // binary and blob members are faint and do not open
    DetailList {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        multiSelect: false
        resizableColumns: false
        headerColor: Theme.card
        titleTitle: "文件"
        keyRole: "path"
        typeAheadRole: "title"
        // the size column fits its widest value (as SnapItemList's): a fixed width cut "530.8 MB" to "530.8…"
        property real sizeWidth: 78
        columns: [{ role: "sizeText", title: "大小", width: sizeWidth, align: "right" }]
        TextMetrics { id: cellText; font.pixelSize: Theme.fontSmall; font.features: { "tnum": 1 } }
        function fitSize() {
            cellText.text = "大小";
            let w = cellText.advanceWidth;
            for (let i = 0; i < fileRows.count; ++i) {
                cellText.text = fileRows.get(i).sizeText;
                w = Math.max(w, cellText.advanceWidth);
            }
            sizeWidth = Math.max(56, Math.ceil(w) + 24 + 2);
        }
        model: ListModel { id: fileRows }
        function fill() {
            fileRows.clear();
            for (const f of root.files) {
                const viewable = !root.isBlob && f.text !== false;
                fileRows.append({ path: f.path, title: f.path, sizeText: Fmt.size(f.bytes), dim: !viewable,
                                  iconName: root.isBlob ? "package" : viewable ? "file-text" : "lock" });
            }
            fitSize();
            Qt.callLater(sync);
        }
        function sync() {
            for (let i = 0; i < fileRows.count; ++i)
                if (fileRows.get(i).path === root.selectedPath) {
                    if (!(selection.length === 1 && selection[0] === i)) { setSelection([i]); currentIndex = i; }
                    return;
                }
        }
        Connections {
            target: root
            function onFilesChanged() { list.fill(); }
            function onSelectedPathChanged() { Qt.callLater(list.sync); }
        }
        Component.onCompleted: fill()
        onSelectionChanged: {
            if (selection.length !== 1) return;
            const r = fileRows.get(selection[0]);
            if (!r.dim && r.path !== root.selectedPath) root.opened(r.path);
        }
    }

    Text {
        visible: root.item !== null && root.files.length === 0
        text: "这个条目在快照里没有文件"
        color: Theme.textSecondary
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
            Icon { name: "key"; size: 14; color: Theme.textSecondary }
            Text {
                text: "密钥值已换成占位符, 恢复时保留本机的值: " + modelData
                color: Theme.textSecondary
                font.pixelSize: Theme.fontCaption
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }
    }
}
