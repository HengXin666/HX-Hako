// Text helpers shared by the pages: times, states, levels and module names in Chinese.
.pragma library

function date(iso) { return iso ? new Date(iso) : null; }

// "12月26日 21:00"
function when(iso) {
    const d = date(iso);
    if (!d || isNaN(d)) return "—";
    return (d.getMonth() + 1) + "月" + d.getDate() + "日 " + String(d.getHours()).padStart(2, "0") + ":"
        + String(d.getMinutes()).padStart(2, "0");
}

// "3 小时前", "2 天后"
function ago(iso) {
    const d = date(iso);
    if (!d || isNaN(d)) return "—";
    const s = Math.round((Date.now() - d.getTime()) / 1000);
    const a = Math.abs(s), tail = s >= 0 ? "前" : "后";
    if (a < 60) return "刚刚";
    if (a < 3600) return Math.floor(a / 60) + " 分钟" + tail;
    if (a < 86400) return Math.floor(a / 3600) + " 小时" + tail;
    return Math.floor(a / 86400) + " 天" + tail;
}

function stateText(s) {
    return { good: "可靠", suspect: "可疑", candidate: "观察中", plain: "普通" }[s] || s;
}
function stateTone(s) {
    return { good: "success", suspect: "danger", candidate: "neutral", plain: "neutral" }[s] || "neutral";
}

function levelText(l) { return { ok: "正常", warn: "注意", fail: "异常", skip: "跳过" }[l] || l; }
function levelTone(l) { return { ok: "success", warn: "warning", fail: "danger", skip: "neutral" }[l] || "neutral"; }

function resultText(r) {
    return { captured: "备份成功", unchanged: "没有变化", skipped: "已跳过", failed: "备份失败" }[r] || r;
}
function resultTone(r) {
    return { captured: "success", unchanged: "success", skipped: "warning", failed: "danger" }[r] || "neutral";
}

const MODULE_ORDER = ["vscode", "agents", "ime", "firefox", "desktop", "shell", "packages", "rog", "apps", "meta"];
function moduleText(m) {
    return { vscode: "VS Code", agents: "Agent 上下文", ime: "输入法", firefox: "火狐", desktop: "桌面", shell: "Shell",
             packages: "软件包", rog: "ROG", apps: "应用", meta: "仓库自身" }[m] || m;
}
function moduleIcon(m) {
    return { vscode: "code", agents: "sparkles", ime: "pencil", firefox: "globe", desktop: "monitor", shell: "terminal",
             packages: "package", rog: "cpu", apps: "layers", meta: "settings" }[m] || "folder";
}

// show --json items -> flat rows for one ListView: a { group } row per module, then its { item } rows
function snapshotRows(items) {
    const by = {};
    for (const it of items || []) {
        const g = by[it.module] || (by[it.module] = { module: it.module, items: [], files: 0, bytes: 0 });
        g.items.push(it);
        g.files += (it.files || []).length;
        g.bytes += it.bytes || 0;
    }
    const rank = m => { const i = MODULE_ORDER.indexOf(m); return i < 0 ? 99 : i; };
    const out = [];
    for (const g of Object.values(by).sort((a, b) => rank(a.module) - rank(b.module))) {
        out.push({ kind: "group", module: g.module, count: g.items.length, files: g.files, bytes: g.bytes });
        for (const it of g.items) out.push({ kind: "item", item: it });
    }
    return out;
}

// a commit for display: 8 chars (the CLI's JSON keeps the full sha)
function short(sha) { return sha ? String(sha).slice(0, 8) : ""; }

// "233.7 MB"; null (a snapshot from before index.json) -> "?"
function size(n) {
    if (n === null || n === undefined) return "?";
    if (n >= 1048576) return (n / 1048576).toFixed(1) + " MB";
    if (n >= 1024) return (n / 1024).toFixed(1) + " KB";
    return n + " B";
}

// capture items -> [{ module, items, bytes, files, secrets }], biggest module first
function groupItems(items) {
    const by = {};
    for (const it of items || []) {
        const g = by[it.module] || (by[it.module] = { module: it.module, items: [], bytes: 0, files: 0, secrets: 0 });
        g.items.push(it);
        g.bytes += it.bytes || 0;
        g.files += it.files || 0;
        g.secrets += (it.secrets || []).length;
    }
    return Object.values(by).sort((a, b) => b.bytes - a.bytes);
}

function sum(items, key) { let s = 0; for (const it of items || []) s += it[key] || 0; return s; }

// every secret hit as "item: file: pattern"
function secretHits(items) {
    const out = [];
    for (const it of items || []) for (const s of it.secrets || []) out.push(it.id + " · " + s);
    return out;
}

// capture --json progress events (cli-json.md) folded into one object for the views:
//   { phase, detail, done, total, files, bytes, eta, elapsed, item, items: [rows in arrival order] }
function foldProgress(p, ev) {
    const out = Object.assign({ phase: "start", done: 0, total: 0, files: 0, bytes: 0, items: [] }, p || {});
    if (ev.event === "item") {
        const rows = out.items.filter(r => r.id !== ev.item.id); // a rescan sends an item again
        rows.push(ev.item);
        out.items = rows;
    } else {
        for (const k of ["phase", "detail", "done", "total", "files", "bytes", "eta", "item", "module"])
            if (ev[k] !== undefined) out[k] = ev[k];
        if (ev.phase !== "scan" && ev.phase !== "done") out.item = "";
    }
    out.elapsed = ev.elapsed || out.elapsed || 0;
    return out;
}

// 0..1 for a determinate bar: a little for start-up and the snapshot, the scan by items, the rest for the end
function progressValue(p) {
    if (!p) return 0;
    switch (p.phase) {
    case "start": return 0.02;
    case "snapshot": return 0.04;
    case "remote": case "clone": return p.total ? 0.06 + 0.84 * p.done / p.total : 0.06;
    case "scan": return p.total ? 0.06 + 0.84 * p.done / p.total : 0.06;
    case "verify": return 0.92;
    case "commit": return 0.94;
    case "push": return 0.97;
    case "done": return 1;
    }
    return 0;
}

function phaseText(p) {
    if (!p) return "正在启动…";
    const t = { start: "正在启动…", snapshot: "读上次快照的清单", remote: "从数据仓库取清单", clone: "克隆数据分支",
                scan: "扫描要备份的文件", verify: "确认远端没有新快照", commit: "写索引并提交", push: "推送", done: "完成" }[p.phase];
    if (p.phase === "scan" && p.item) return t + " · " + p.item;
    return t || p.detail || p.phase;
}

// "12 / 24 个条目 · 340 个文件 · 52 KB · 约剩 3 秒"
function progressLine(p, formatBytes) {
    if (!p || !p.total) return "";
    let s = p.done + " / " + p.total + " 个条目 · " + p.files + " 个文件 · " + formatBytes(p.bytes);
    if (p.phase === "scan" && p.eta !== undefined && p.eta !== null && p.done < p.total)
        s += " · " + (p.eta < 1 ? "马上完成" : "约剩 " + Math.round(p.eta) + " 秒");
    return s;
}

// capture --dry-run's base: which snapshot the preview compared against
function baseText(base) {
    if (!base || !base.sha) return "";
    const from = base.source === "remote" ? "刚从数据仓库取的" : "本机记下的";
    return "对比的是" + from + "快照 " + base.sha.substring(0, 8) + (base.verified === false ? " (没连上远端, 未确认是最新)" : "");
}
