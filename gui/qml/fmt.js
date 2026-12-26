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
