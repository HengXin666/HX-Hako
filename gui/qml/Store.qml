// Store: the GUI's data and actions. Every value comes from `hako <cmd> --json` through HakoClient.
//   Store { id: store; hako: win.hako; onNotify: (text, kind) => win.toast(text, kind) }
//   store.refreshAll(); store.backupNow(); store.planRestore(sha)
import QtQuick
import "fmt.js" as Fmt

QtObject {
    id: store
    required property QtObject hako

    property var status: null
    property var history: []
    property var doctor: null
    property var capture: null       // capture --dry-run
    property var previewProgress: null // capture --dry-run progress events folded by Fmt.foldProgress
    property var backupProgress: null  // the same for 立即备份
    property string previewError: ""   // why the last preview failed ("" = it did not)
    property int previewId: -1
    property int backupId: -1
    property var restorePlan: null   // restore --dry-run for restoreSha
    property string restoreSha: ""
    property string restoreLog: ""
    property string restoreState: "" // "" | running | done | failed
    property string lastError: ""
    property string focusSha: ""     // snapshot to select when the 快照 page opens
    property var snapshot: null      // show --json for browseSha ("" = newest good, else HEAD)
    property string browseSha: ""
    property var fileView: null      // show --file for fileSpec
    property string fileSpec: ""

    // what is in flight, by kind
    property var busy: ({})
    property var pending: ({})       // request id -> kind

    signal notify(string text, string kind)

    readonly property bool loaded: status !== null
    readonly property var tracked: status && status.tracked && status.tracked.length ? status.tracked[0] : null

    function isBusy(kind) { return !!busy[kind]; }
    function start(kind, cmd, args) {
        const b = Object.assign({}, busy); b[kind] = true; busy = b;
        const id = hako.run(cmd, args || []);
        const p = Object.assign({}, pending); p[id] = kind; pending = p;
        return id;
    }
    function done(id) {
        const kind = pending[id];
        const p = Object.assign({}, pending); delete p[id]; pending = p;
        const b = Object.assign({}, busy); delete b[kind]; busy = b;
        return kind;
    }

    function refreshAll() { refreshStatus(); refreshHistory(); refreshDoctor(); }
    function refreshStatus() { start("status", "status"); }
    // Manual refresh re-reads the data branch; startup and post-action refreshes use the local cache
    function refreshRemote() { start("status", "status", ["--refresh"]); refreshHistory(); refreshDoctor(); }
    function refreshHistory() { start("history", "history", ["-n", "30"]); }
    function refreshDoctor() { start("doctor", "doctor"); }
    // a preview takes about a second against the local snapshot, so every open runs a fresh one
    function preview() {
        if (isBusy("preview")) return;
        previewError = "";
        previewProgress = Fmt.foldProgress(null, { event: "progress", phase: "start" });
        previewId = start("preview", "capture", ["--dry-run"]);
    }
    function cancelPreview() { if (isBusy("preview")) hako.cancel(previewId); }
    function backupNow() {
        if (isBusy("backup")) return;
        backupProgress = Fmt.foldProgress(null, { event: "progress", phase: "start" });
        backupId = start("backup", "capture");
    }
    function applyProgress(kind, ev) {
        if (kind === "preview") previewProgress = Fmt.foldProgress(previewProgress, ev);
        else if (kind === "backup") backupProgress = Fmt.foldProgress(backupProgress, ev);
    }
    function ack() { start("ack", "ack"); }
    function installTimer() { start("timer", "install-timer"); }
    function planRestore(sha) {
        restoreSha = sha;
        restorePlan = null;
        start("plan", "restore", ["--dry-run", "--at", sha]);
    }
    function restore(sha) {
        restoreLog = "$ hako restore --at " + sha + "\n";
        restoreState = "running";
        start("restore", "restore", ["--at", sha]);
    }

    function loadSnapshot(sha) {
        browseSha = sha || "";
        snapshot = null;
        fileSpec = "";
        fileView = null;
        start("show", "show", browseSha ? ["--at", browseSha] : []);
    }
    function openFile(spec) {
        fileSpec = spec;
        fileView = null;
        start("file", "show", (browseSha ? ["--at", browseSha] : []).concat(["--file", spec]));
    }
    function wants(args, key, value) { return value === "" ? args.indexOf(key) < 0 : args.indexOf(value) >= 0; }

    function changedCount(items) { let n = 0; for (const it of items || []) if (it.changed) n++; return n; }

    property Connections conn: Connections {
        target: store.hako
        function onFinished(id, cmd, args, json) {
            const kind = store.done(id);
            switch (kind) {
            case "status": store.status = json; store.lastError = ""; break;
            case "history": store.history = json || []; break;
            case "doctor": store.doctor = json; break;
            case "preview": store.capture = json; store.previewError = ""; break;
            case "show": if (store.wants(args, "--at", store.browseSha)) store.snapshot = json; break;
            case "file": if (args.indexOf(store.fileSpec) >= 0) store.fileView = json; break;
            case "backup":
                store.notify(json && json.commit ? "已备份, " + store.changedCount(json.items) + " 项有变化"
                                                  : "已检查, 没有变化", "success");
                store.capture = Object.assign({}, json, { dry_run: true });
                store.refreshStatus(); store.refreshHistory();
                break;
            case "ack": store.notify("已恢复自动备份", "success"); store.refreshStatus(); break;
            case "timer": store.notify(json.detail || "定时器已启用", "success"); store.refreshStatus(); break;
            case "plan": if (args.indexOf(store.restoreSha) >= 0) store.restorePlan = json; break;
            case "restore":
                store.restoreLog += "\n恢复完成: " + (json && json.rev ? json.rev : store.restoreSha) + "\n";
                store.restoreState = "done";
                store.refreshStatus();
                break;
            }
        }
        function onFailed(id, cmd, args, error) {
            const kind = store.done(id);
            if (kind === "preview") store.previewError = error; // the dialog shows it instead of spinning
            if (kind === "status") store.lastError = error;
            if (kind === "restore") {
                store.restoreLog += "\n失败: " + error + "\n";
                store.restoreState = "failed";
            }
            if (kind === "plan") store.restorePlan = { error: error, steps: [] };
            if (kind === "show" && store.wants(args, "--at", store.browseSha)) store.snapshot = { error: error, items: [] };
            if (kind === "file" && args.indexOf(store.fileSpec) >= 0) {
                store.fileView = { error: error, path: store.fileSpec };
                return; // shown in the viewer, e.g. a binary file
            }
            if (kind !== "status") store.notify(error, "error");
        }
        function onCancelled(id, cmd, args) {
            const kind = store.done(id);
            if (kind === "preview") { store.previewProgress = null; store.notify("已停止预览", "info"); }
            if (kind === "backup") { store.backupProgress = null; store.notify("已停止备份, 没有提交", "info"); }
        }
        function onProgress(id, ev) { store.applyProgress(store.pending[id], ev); }
        function onOutput(id, line) {
            if (store.pending[id] === "restore") store.restoreLog += line + "\n";
        }
    }
}
