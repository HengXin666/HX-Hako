"""hako doctor: read-only self check of kernel, GPU driver, boot and pacman health

Each check is (id, title, fn); fn reads the machine only through Sys, so tests swap in a fake.
A check whose tool is missing returns skip, which never decides the overall level
"""

import os
import re
import shutil
import subprocess
from collections.abc import Callable
from datetime import datetime
from functools import cached_property
from pathlib import Path

from . import cfdrive, health, sh

LEVELS = ("ok", "warn", "fail")
Verdict = tuple[str, str, str]
BOOT_ERRORS_WARN = 20
# Lines that show up on healthy boots and say nothing about this machine's state
NOISE = (
    "bluetooth",
    "ACPI BIOS Error",
    "ACPI Error",
    "Bluetooth: hci",
    "tpm",
    "pcieport",
    "AER:",
)


class Sys:
    """Probe layer; every method returns None when the tool or file is missing"""

    def cmd(self, args: list[str], timeout: float = 10) -> subprocess.CompletedProcess | None:
        if not sh.which(args[0]):
            return None
        return sh.run(args, timeout=timeout)

    def read(self, path: str) -> str | None:
        try:
            return Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def exists(self, path: str) -> bool:
        return Path(path).exists()

    def free(self, path: str) -> float | None:
        try:
            u = shutil.disk_usage(path)
        except OSError:
            return None
        return u.free / u.total if u.total else None

    def kernel(self) -> str:
        return os.uname().release

    def prev_boot(self) -> tuple[str | None, bool | None]:
        return health.read_prev_boot()

    @cached_property
    def packages(self) -> dict[str, str] | None:
        p = self.cmd(["pacman", "-Q"])
        if p is None or p.returncode:
            return None
        return dict(ln.split(None, 1) for ln in p.stdout.splitlines() if " " in ln)


def _norm_ver(v: str) -> str:
    return re.sub(r"[^0-9a-z]+", ".", v.lower()).strip(".")


def kernel_pkg(release: str) -> tuple[str, str]:
    """Package name and the release normalised to compare with its version"""
    for flavor in ("zen", "lts", "hardened", "rt"):
        if release.endswith("-" + flavor):
            return f"linux-{flavor}", _norm_ver(release[: -len(flavor) - 1])
    return "linux", _norm_ver(release)


def check_kernel(s: Sys) -> Verdict:
    rel = s.kernel()
    pkg, want = kernel_pkg(rel)
    have = (s.packages or {}).get(pkg)
    if not s.exists(f"/usr/lib/modules/{rel}"):
        return (
            "warn",
            f"正在运行 {rel}, 但 /usr/lib/modules/{rel} 已不在 (内核升级过)",
            "重启进入新内核",
        )
    if have and _norm_ver(have) != want:
        return "warn", f"正在运行 {rel}, 已安装 {pkg} {have}", "重启进入新内核"
    return "ok", f"{rel}" + (f", {pkg} {have}" if have else ""), ""


def check_headers(s: Sys) -> Verdict:
    pkgs = s.packages
    if pkgs is None:
        return "skip", "没有 pacman", ""
    pkg, _ = kernel_pkg(s.kernel())
    kver, hver = pkgs.get(pkg), pkgs.get(f"{pkg}-headers")
    needs = any(n.endswith("-dkms") for n in pkgs)
    if not hver:
        if needs:
            return "fail", f"装了 dkms 驱动但没有 {pkg}-headers", f"sudo pacman -S {pkg}-headers"
        return "skip", f"没装 {pkg}-headers, 也没有 dkms 驱动", ""
    if kver and kver != hver:
        level = "fail" if needs else "warn"
        return level, f"{pkg} {kver}, {pkg}-headers {hver}", f"sudo pacman -S {pkg} {pkg}-headers"
    return "ok", f"{pkg}-headers {hver}", ""


def _nvidia(s: Sys) -> dict[str, str] | None:
    return {n: v for n, v in (s.packages or {}).items() if "nvidia" in n}


def check_dkms(s: Sys) -> Verdict:
    nv = _nvidia(s)
    if not any(n.endswith("-dkms") for n in nv or {}):
        return "skip", "没装 nvidia dkms 驱动", ""
    p = s.cmd(["dkms", "status"])
    if p is None:
        return "skip", "没有 dkms 命令", ""
    rel = s.kernel()
    lines = [ln for ln in p.stdout.splitlines() if "nvidia" in ln and rel in ln]
    if lines and all(ln.rstrip().endswith("installed") for ln in lines):
        return "ok", "; ".join(lines), ""
    detail = "; ".join(lines) or f"没有为 {rel} 构建的 nvidia 模块"
    return "fail", detail, "sudo dkms autoinstall, 不行就重装 nvidia dkms 包和内核头文件"


def check_nvidia_module(s: Sys) -> Verdict:
    nv = _nvidia(s)
    if not nv:
        return "skip", "没装 NVIDIA 驱动", ""
    if not s.exists("/sys/module/nvidia"):
        return (
            "fail",
            "nvidia 内核模块没加载",
            "看 journalctl -b -k | grep -i nvidia; 多半要重装驱动或重启",
        )
    mod = (s.read("/sys/module/nvidia/version") or "").strip()
    utils = nv.get("nvidia-utils", "").split("-")[0]
    if mod and utils and mod != utils:
        return (
            "fail",
            f"nvidia {mod} 已加载, nvidia-utils {utils}",
            "驱动升级后没重启, 或模块与用户态不同步; 重启, 仍不一致就重装",
        )
    return "ok", f"nvidia {mod or '?'} 已加载, nvidia-utils {utils or '?'}", ""


def check_nvidia_smi(s: Sys) -> Verdict:
    if not _nvidia(s):
        return "skip", "没装 NVIDIA 驱动", ""
    p = s.cmd(["nvidia-smi"], timeout=5)
    if p is None:
        return "skip", "没有 nvidia-smi", ""
    if p.returncode:
        why = "超时" if p.returncode == 124 else (p.stdout or p.stderr or "").strip()[:160]
        return (
            "fail",
            f"nvidia-smi 失败: {why}",
            "驱动和模块不匹配时常见; 先看 nvidia-module 这一项",
        )
    return "ok", "nvidia-smi 正常", ""


def check_kms_hook(s: Sys) -> Verdict:
    if not _nvidia(s):
        return "skip", "没装 NVIDIA 驱动", ""
    text = s.read("/etc/mkinitcpio.conf")
    if text is None:
        return "skip", "没有 /etc/mkinitcpio.conf", ""
    hooks = next((ln for ln in text.splitlines() if ln.strip().startswith("HOOKS=")), "")
    if re.search(r"\bkms\b", hooks):
        return (
            "warn",
            "mkinitcpio 的 HOOKS 里有 kms, 和 nvidia 一起常见黑屏",
            "从 HOOKS 删掉 kms 后 sudo mkinitcpio -P",
        )
    return "ok", "HOOKS 里没有 kms", ""


def check_failed_units(s: Sys) -> Verdict:
    found, ran = [], False
    for scope in ([], ["--user"]):
        p = s.cmd(["systemctl", *scope, "--failed", "--no-legend", "--plain"])
        if p is None:
            continue
        ran = True
        tag = "用户 " if scope else ""
        found += [tag + ln.split()[0] for ln in p.stdout.splitlines() if ln.strip()]
    if not ran:
        return "skip", "没有 systemctl", ""
    if found:
        return "warn", "失败的单元: " + ", ".join(found), "systemctl status <单元> 看原因"
    return "ok", "没有失败的单元", ""


def check_boot_errors(s: Sys) -> Verdict:
    p = s.cmd(["journalctl", "-b", "-p", "3", "-o", "cat", "--no-pager"])
    if p is None:
        return "skip", "没有 journalctl", ""
    lines = [ln for ln in p.stdout.splitlines() if ln.strip()]
    real = [ln for ln in lines if not any(n.lower() in ln.lower() for n in NOISE)]
    detail = f"本次启动 {len(real)} 条错误 (忽略常见噪声 {len(lines) - len(real)} 条)"
    if len(real) > BOOT_ERRORS_WARN:
        return "warn", detail, "journalctl -b -p 3 看具体是哪些"
    return "ok", detail, ""


def check_prev_boot(s: Sys) -> Verdict:
    bid, clean = s.prev_boot()
    if bid is None or clean is None:
        return "skip", "读不到上次启动的日志", ""
    if not clean:
        return "warn", f"上次启动 {bid[:8]} 没有正常关机", "journalctl -b -1 -e 看最后发生了什么"
    return "ok", f"上次启动 {bid[:8]} 正常关机", ""


def _disk(path: str) -> Callable[[Sys], Verdict]:
    def check(s: Sys) -> Verdict:
        free = s.free(path)
        if free is None:
            return "skip", f"读不到 {path}", ""
        detail = f"{path} 剩余 {free:.0%}"
        if free < 0.05:
            return "fail", detail, "清理空间: paccache -r, 清 ~/.cache, 删旧日志"
        if free < 0.10:
            return "warn", detail, "该清理了: paccache -r, 清 ~/.cache"
        return "ok", detail, ""

    return check


def check_pacman_deps(s: Sys) -> Verdict:
    p = s.cmd(["pacman", "-Dk"])
    if p is None:
        return "skip", "没有 pacman", ""
    if p.returncode:
        out = (p.stdout or p.stderr or "").strip().splitlines()
        return "fail", "依赖不完整: " + "; ".join(out[:3]), "sudo pacman -Syu 补齐, 不要部分升级"
    return "ok", "依赖完整", ""


def check_pacman_lock(s: Sys) -> Verdict:
    if not s.exists("/var/lib/pacman/db.lck"):
        return "ok", "没有残留的数据库锁", ""
    p = s.cmd(["pgrep", "-x", "pacman"])
    if p is not None and p.returncode == 0:
        return "ok", "pacman 正在运行", ""
    return "warn", "/var/lib/pacman/db.lck 还在但 pacman 没运行", "sudo rm /var/lib/pacman/db.lck"


def check_gpu_driver(s: Sys) -> Verdict:
    p = s.cmd(["lspci", "-k"])
    if p is None:
        return "skip", "没有 lspci (pciutils)", ""
    devices, cur = [], None
    for ln in p.stdout.splitlines():
        if ln and not ln[0].isspace():
            gpu = re.search(r"VGA compatible|3D controller|Display controller", ln)
            cur = {"name": ln.split(": ", 1)[-1], "driver": None} if gpu else None
            if cur:
                devices.append(cur)
        elif cur and "Kernel driver in use:" in ln:
            cur["driver"] = ln.split(":", 1)[1].strip()
    if not devices:
        return "skip", "没找到显卡设备", ""
    bad = [d["name"] for d in devices if not d["driver"]]
    detail = "; ".join(f"{d['name'][:40]} -> {d['driver'] or '无驱动'}" for d in devices)
    if bad:
        return "fail", detail, "显卡没有驱动在用: 检查驱动包和 nvidia-module 这一项"
    return "ok", detail, ""


def check_cfdrive(s: Sys) -> Verdict:
    """Cold storage reachable; never fail, an unreachable drive must not stop the backup"""
    conf, warn = cfdrive.load()
    if not conf:
        if warn == cfdrive.NOT_CONFIGURED:
            return "skip", warn, ""
        return "warn", warn, "见 README 的 数据放在哪 一节"
    try:
        scopes = cfdrive.me(conf).get("scopes") or []
    except cfdrive.CfError as e:
        return "warn", f"{conf.base} 连不上: {e}", "检查网络, HX-CF-Drive 地址和令牌是否过期"
    if "write" not in scopes:
        return "warn", f"令牌权限只有 {','.join(scopes) or '无'}", "换一个带 read,write 的受限令牌"
    return "ok", f"{conf.base} 可达, 令牌权限 {','.join(scopes)}", ""


CHECKS: list[tuple[str, str, Callable[[Sys], Verdict]]] = [
    ("kernel", "正在运行的内核和已安装的一致", check_kernel),
    ("linux-headers", "内核头文件和内核版本一致", check_headers),
    ("nvidia-dkms", "NVIDIA dkms 模块已为当前内核构建", check_dkms),
    ("nvidia-module", "NVIDIA 内核模块与用户态版本一致", check_nvidia_module),
    ("nvidia-smi", "nvidia-smi 能运行", check_nvidia_smi),
    ("mkinitcpio-kms", "mkinitcpio 没有和 nvidia 冲突的 kms 钩子", check_kms_hook),
    ("failed-units", "没有失败的 systemd 单元", check_failed_units),
    ("boot-errors", "本次启动错误日志不多", check_boot_errors),
    ("prev-boot", "上次启动正常关机", check_prev_boot),
    ("disk-root", "/ 剩余空间", _disk("/")),
    ("disk-home", "/home 剩余空间", _disk("/home")),
    ("pacman-deps", "软件包依赖完整", check_pacman_deps),
    ("pacman-lock", "没有残留的 pacman 锁", check_pacman_lock),
    ("gpu-driver", "显卡有驱动在用", check_gpu_driver),
    ("cfdrive", "冷存储可达", check_cfdrive),
]


def worst(levels: list[str]) -> str:
    """Worst of ok/warn/fail; skip never counts"""
    ranked = [LEVELS.index(lv) for lv in levels if lv in LEVELS]
    return LEVELS[max(ranked)] if ranked else "ok"


def run(probes: Sys | None = None, checks=None) -> dict:
    s = probes or Sys()
    rows = []
    for cid, title, fn in checks or CHECKS:
        try:
            level, detail, fix = fn(s)
        except Exception as e:  # one broken probe must not hide the others
            level, detail, fix = "skip", f"检查本身出错: {e}", ""
        rows.append({"id": cid, "title": title, "level": level, "detail": detail, "fix": fix})
    return {
        "level": worst([r["level"] for r in rows]),
        "checked_at": datetime.now().astimezone().replace(microsecond=0).isoformat(),
        "checks": rows,
    }


MARKS = {"ok": "[ ok ]", "warn": "[warn]", "fail": "[FAIL]", "skip": "[skip]"}


def format_text(result: dict) -> str:
    lines = [f"自检 {result['checked_at']}: 总体 {result['level']}"]
    for c in result["checks"]:
        lines.append(f"{MARKS[c['level']]} {c['id']:<15} {c['title']}: {c['detail']}")
        if c["fix"] and c["level"] in ("warn", "fail"):
            lines.append(f"{'':<23}修复: {c['fix']}")
    return "\n".join(lines)
