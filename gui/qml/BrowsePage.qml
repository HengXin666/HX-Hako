// 快照内容: what one snapshot holds (hako show --json): items by module, the files of the picked item, and
// a read-only viewer for a text file (hako show --file). The selector picks the snapshot; the 快照 page's
// 查看内容 opens this page at a sha through store.loadSnapshot.
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Page {
    id: page
    required property Store store
    readonly property var snap: store.snapshot
    readonly property var sum: snap && snap.summary ? snap.summary : null
    property var item: null
    readonly property var fv: store.fileView

    title: "快照内容"
    subtitle: "一份快照里实际存了哪些文件; 点文本文件看内容. 疑似含密钥的文件不会进快照"
    scrollable: false
    actions: [
        Button {
            id: pickBtn
            size: "sm"
            iconName: "git-branch"
            text: page.snap && page.snap.sha ? "快照 " + Fmt.short(page.snap.sha) + (page.snap.is_good ? " · 可靠" : "")
                                             : "选择快照"
            onClicked: snapMenu.open()
            Menu {
                id: snapMenu
                y: pickBtn.height + 4
                MenuItem { text: "最新的可靠快照"; iconName: "shield-check"; onTriggered: page.store.loadSnapshot("") }
                MenuSeparator {}
                Instantiator {
                    model: page.store.history
                    onObjectAdded: (i, obj) => snapMenu.insertItem(i + 2, obj)
                    onObjectRemoved: (i, obj) => snapMenu.removeItem(obj)
                    delegate: MenuItem {
                        required property var modelData
                        text: Fmt.short(modelData.sha) + "  " + Fmt.when(modelData.date) + "  " + Fmt.stateText(modelData.state)
                        checkable: true
                        checked: !!(page.snap && page.snap.sha && page.snap.sha.indexOf(modelData.sha) === 0)
                        onTriggered: page.store.loadSnapshot(modelData.sha)
                    }
                }
            }
        },
        Button {
            size: "sm"
            text: "刷新"
            iconName: "refresh-cw"
            loading: page.store.isBusy("show")
            onClicked: page.store.loadSnapshot(page.store.browseSha)
        }
    ]

    Component.onCompleted: {
        if (!store.snapshot && !store.isBusy("show")) return store.loadSnapshot(store.browseSha);
        const id = store.fileSpec.split("/")[0];
        item = (snap && snap.items || []).find(i => i.id === id) || null;
        if (!item) pickFirst();
    }
    onSnapChanged: pickFirst()

    function pickFirst() {
        item = null;
        const items = snap && snap.items ? snap.items : [];
        const rows = Fmt.snapshotRows(items).filter(r => r.kind === "item");
        if (rows.length) pick(rows[0].item);
    }
    function pick(it) {
        item = it;
        const first = (it.files || []).find(f => f.text !== false);
        if (!it.blob && first) store.openFile(it.id + "/" + first.path);
    }
    // screenshot hook: open one item's file
    function pickFile(id, path) {
        const it = (snap && snap.items || []).find(i => i.id === id);
        if (!it) return;
        item = it;
        store.openFile(id + "/" + path);
    }

    RowLayout {
        Layout.fillWidth: true
        visible: !page.snap
        spacing: Theme.space2
        Spinner { running: !page.snap && page.visible }
        Text { text: "正在读取快照…"; color: Theme.mutedForeground; font.pixelSize: Theme.fontBody }
    }

    Banner {
        Layout.fillWidth: true
        visible: !!(page.snap && page.snap.error)
        tone: "error"
        title: "读不了这份快照"
        text: page.snap && page.snap.error ? page.snap.error : ""
    }

    Card {
        Layout.fillWidth: true
        visible: !!page.sum
        padding: Theme.space4
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space3
            Icon { name: "hard-drive"; size: 18; color: Theme.brand }
            Text {
                Layout.fillWidth: true
                text: !page.sum ? "" : "这份快照共 " + page.sum.items + " 项 / " + page.sum.files + " 个文件 / "
                      + Fmt.size(page.sum.bytes) + ", 其中 " + page.sum.secret_skipped + " 个文件因疑似密钥未备份"
                color: Theme.foreground
                font.pixelSize: Theme.fontBody
                wrapMode: Text.Wrap
            }
            Badge {
                visible: !!page.snap
                text: page.snap && page.snap.is_good ? "可靠" : "未验证"
                tone: page.snap && page.snap.is_good ? "success" : "neutral"
                dot: true
            }
            Text {
                text: page.snap ? Fmt.when(page.snap.captured_at || page.snap.date) + (page.snap.host ? " · " + page.snap.host : "") : ""
                color: Theme.mutedForeground
                font.pixelSize: Theme.fontSmall
            }
        }
        Text {
            visible: !!(page.snap && page.snap.has_index === false)
            Layout.fillWidth: true
            text: "这份快照早于内容索引, 只有文件名, 没有大小; 下次备份后就有了"
            color: Theme.warning
            font.pixelSize: Theme.fontSmall
            wrapMode: Text.Wrap
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: !!page.sum
        spacing: Theme.space4

        Card {
            Layout.preferredWidth: 300
            Layout.fillWidth: false
            Layout.fillHeight: true
            fillContent: true
            padding: Theme.space3
            title: "条目"
            SnapItemList {
                Layout.fillWidth: true
                Layout.fillHeight: true
                items: page.snap && page.snap.items ? page.snap.items : []
                selectedId: page.item ? page.item.id : ""
                onPicked: it => page.pick(it)
            }
        }

        Card {
            Layout.preferredWidth: 300
            Layout.fillWidth: false
            Layout.fillHeight: true
            fillContent: true
            padding: Theme.space3
            title: page.item ? page.item.id : "文件"
            subtitle: page.item ? (page.item.files || []).length + " 个文件 · " + Fmt.size(page.item.bytes) : ""
            SnapFileList {
                Layout.fillWidth: true
                Layout.fillHeight: true
                item: page.item
                selectedPath: page.item && page.store.fileSpec.indexOf(page.item.id + "/") === 0
                              ? page.store.fileSpec.slice(page.item.id.length + 1) : ""
                onOpened: path => page.store.openFile(page.item.id + "/" + path)
            }
        }

        Card {
            Layout.fillWidth: true
            Layout.fillHeight: true
            fillContent: true
            padding: Theme.space3
            title: page.store.fileSpec || "内容"
            subtitle: page.fv && !page.fv.error ? Fmt.size(page.fv.bytes) + (page.fv.truncated ? " · 只显示前 256 KB" : "") + " · 只读" : ""
            Text {
                visible: page.store.fileSpec === ""
                text: "在中间选一个文本文件"
                color: Theme.mutedForeground
                font.pixelSize: Theme.fontSmall
            }
            Spinner { visible: page.store.fileSpec !== "" && !page.fv; running: visible }
            Text {
                visible: !!(page.fv && page.fv.error)
                Layout.fillWidth: true
                text: page.fv && page.fv.error ? page.fv.error : ""
                color: Theme.mutedForeground
                font.pixelSize: Theme.fontSmall
                wrapMode: Text.Wrap
            }
            CodeEditor {
                visible: !!(page.fv && !page.fv.error)
                Layout.fillWidth: true
                Layout.fillHeight: true
                readOnly: true
                text: page.fv && !page.fv.error ? page.fv.text || "" : ""
            }
        }
    }
}
