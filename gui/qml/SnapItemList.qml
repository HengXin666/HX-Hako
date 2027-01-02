// SnapItemList: a snapshot's items (show --json) in HxUi's DetailList, grouped by module: a faint module row
// (icon, name, item count) and under it one row per item: id, 必装 / secret marks, file count and size.
// Keyboard and selection are DetailList's (Up / Down, type-ahead on the id, focus ring); picking a module row
// picks its first item.
//   SnapItemList { items: snap.items; selectedId: id; onPicked: it => ... }
import QtQuick
import HxUi
import "fmt.js" as Fmt

DetailList {
    id: root
    property var items: []
    property string selectedId: ""
    signal picked(var item)

    readonly property var flat: Fmt.snapshotRows(items)
    multiSelect: false
    resizableColumns: false
    headerColor: Theme.card
    titleTitle: "条目"
    keyRole: "key"
    typeAheadRole: "title"
    // the mark and size columns fit their widest value ("密钥 12", "530.8 MB"): fixed widths cut them to "密…", "530.8…"
    property var fitWidths: [52, 72]
    columns: [
        { role: "marks", title: "", width: fitWidths[0] },
        { role: "sizeText", title: "大小", width: fitWidths[1], align: "right" }
    ]
    // measures a cell as DetailListRow draws it: fontSmall, tabular digits, 12 px padding each side
    TextMetrics { id: cellText; font.pixelSize: Theme.fontSmall; font.features: { "tnum": 1 } }
    function fitColumn(role, title, floor) {
        cellText.text = title;
        let w = cellText.advanceWidth;
        for (let i = 0; i < rows.count; ++i) {
            cellText.text = rows.get(i)[role];
            w = Math.max(w, cellText.advanceWidth);
        }
        return Math.max(floor, Math.ceil(w) + 24 + 2);
    }
    model: ListModel { id: rows }

    onFlatChanged: fill()
    Component.onCompleted: fill()
    function fill() {
        rows.clear();
        for (let i = 0; i < flat.length; ++i) {
            const r = flat[i];
            if (r.kind === "group") {
                rows.append({ key: "group:" + r.module, idx: i, dim: true, iconName: Fmt.moduleIcon(r.module),
                              title: Fmt.moduleText(r.module), marks: r.count + " 项", sizeText: Fmt.size(r.bytes) });
            } else {
                const it = r.item, secrets = (it.secret_skipped || []).length;
                rows.append({ key: it.id, idx: i, dim: false, iconName: secrets ? "key" : "file-text", title: it.id,
                              marks: secrets ? "密钥 " + secrets : it.required ? "必装" : "",
                              sizeText: Fmt.size(it.bytes) });
            }
        }
        fitWidths = [fitColumn("marks", "", 40), fitColumn("sizeText", "大小", 56)];
        Qt.callLater(syncSelection); // after the view has taken the new rows
    }
    onSelectedIdChanged: Qt.callLater(syncSelection)
    function rowOf(id) {
        for (let i = 0; i < rows.count; ++i) if (rows.get(i).key === id) return i;
        return -1;
    }
    function syncSelection() {
        const i = rowOf(selectedId);
        if (i < 0 || (selection.length === 1 && selection[0] === i)) return;
        setSelection([i]);
        currentIndex = i;
        positionViewAtIndex(i, ListView.Contain);
    }
    onSelectionChanged: {
        if (selection.length !== 1) return;
        let i = selection[0];
        while (i < rows.count && rows.get(i).dim) ++i; // a module row: its first item
        if (i >= rows.count) return;
        const r = flat[rows.get(i).idx];
        if (r && r.item && r.item.id !== selectedId) picked(r.item);
    }
}
