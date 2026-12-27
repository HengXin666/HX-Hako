import json
import subprocess
import unittest
from datetime import UTC, datetime, timedelta
from unittest import mock

from helpers import HakoCase

from hako import auto, doctor, health, state

REL = "6.12.4-arch1-1"


class FakeSys(doctor.Sys):
    def __init__(self, packages=None, cmds=None, files=None, missing=()):
        self._packages = packages
        self.cmds = cmds or {}
        self.files = files or {}
        self.missing = set(missing)

    def cmd(self, args, timeout=10):
        if args[0] in self.missing:
            return None
        rc, out = self.cmds.get(" ".join(args), (0, ""))
        return subprocess.CompletedProcess(args, rc, stdout=out, stderr="")

    def read(self, path):
        return self.files.get(path)

    def exists(self, path):
        return path in self.files

    def free(self, path):
        return 0.5

    def kernel(self):
        return REL

    def prev_boot(self):
        return "abcdef12", True

    @property
    def packages(self):
        return self._packages


NVIDIA = {
    "linux": "6.12.4.arch1-1",
    "linux-headers": "6.12.4.arch1-1",
    "nvidia-open-dkms": "570.86.16-1",
    "nvidia-utils": "570.86.16-1",
}


def by_id(result):
    return {c["id"]: c["level"] for c in result["checks"]}


class Doctor(unittest.TestCase):
    def sys(self, **kw):
        files = {f"/usr/lib/modules/{REL}": "", "/sys/module/nvidia": "", **kw.pop("files", {})}
        cmds = {"dkms status": (0, f"nvidia/570.86.16, {REL}, x86_64: installed\n")}
        cmds.update(kw.pop("cmds", {}))
        return FakeSys(packages=kw.pop("packages", NVIDIA), cmds=cmds, files=files, **kw)

    def test_healthy_nvidia_machine_is_ok(self):
        s = self.sys(files={"/sys/module/nvidia/version": "570.86.16\n"})
        result = doctor.run(s)
        self.assertEqual(result["level"], "ok", result)
        self.assertEqual(by_id(result)["nvidia-module"], "ok")
        self.assertEqual(sorted(result), ["checked_at", "checks", "level"])
        self.assertEqual(sorted(result["checks"][0]), ["detail", "fix", "id", "level", "title"])

    def test_module_and_userspace_mismatch_fails(self):
        s = self.sys(files={"/sys/module/nvidia/version": "565.77\n"})
        result = doctor.run(s)
        self.assertEqual(by_id(result)["nvidia-module"], "fail")
        self.assertEqual(result["level"], "fail")

    def test_missing_tool_is_skip(self):
        s = self.sys(
            files={"/sys/module/nvidia/version": "570.86.16"}, missing={"nvidia-smi", "lspci"}
        )
        levels = by_id(doctor.run(s))
        self.assertEqual(levels["nvidia-smi"], "skip")
        self.assertEqual(levels["gpu-driver"], "skip")

    def test_gpu_without_driver_and_kms_hook(self):
        lspci = "01:00.0 VGA compatible controller: NVIDIA AD107M\n\tSubsystem: ASUS\n"
        s = self.sys(
            files={
                "/sys/module/nvidia/version": "570.86.16",
                "/etc/mkinitcpio.conf": "HOOKS=(base udev autodetect kms modconf block)\n",
            },
            cmds={"lspci -k": (0, lspci)},
        )
        levels = by_id(doctor.run(s))
        self.assertEqual(levels["gpu-driver"], "fail")
        self.assertEqual(levels["mkinitcpio-kms"], "warn")

    def test_no_nvidia_skips_nvidia_checks(self):
        s = self.sys(packages={"linux": "6.12.4.arch1-1"})
        levels = by_id(doctor.run(s))
        for cid in ("nvidia-dkms", "nvidia-module", "nvidia-smi", "mkinitcpio-kms"):
            self.assertEqual(levels[cid], "skip", cid)

    def test_worst_level_ignores_skip(self):
        self.assertEqual(doctor.worst(["ok", "skip", "warn"]), "warn")
        self.assertEqual(doctor.worst(["warn", "fail", "ok"]), "fail")
        self.assertEqual(doctor.worst(["skip", "skip"]), "ok")


def hprobes(uptime=3600.0):
    return health.Probes(
        boot_id=lambda: "bootx",
        uptime=lambda: uptime,
        prev_boot=lambda: ("prev", True),
        session_ok=lambda up: True,
    )


class Auto(HakoCase):
    def setUp(self) -> None:
        super().setUp()
        self.level = "ok"
        self.captures = 0
        p = mock.patch("hako.doctor.run", lambda probes=None: self.doctor())
        p.start()
        self.addCleanup(p.stop)

    def doctor(self):
        check = {"id": "nvidia-module", "title": "", "level": self.level, "detail": "", "fix": ""}
        return {"level": self.level, "checked_at": "", "checks": [check]}

    def fake_capture(self, remote):
        self.captures += 1
        return 0, {"commit": "abc1234", "items": [{"changed": True}], "warnings": []}

    def go(self, **kw):
        return auto.run(
            self.cfg(), probes=hprobes(kw.pop("uptime", 3600.0)), capture_fn=self.fake_capture, **kw
        )

    def test_doctor_fail_skips(self):
        self.level = "fail"
        code, out = self.go()
        self.assertEqual((code, out["result"], self.captures), (0, "skipped", 0))
        self.assertIn("自检不通过, 今天不备份", out["detail"])
        self.assertEqual(state.load()["last_auto"]["result"], "skipped")

    def test_paused_skips(self):
        st = state.load()
        st["paused"], st["paused_reason"] = True, "上次没正常关机"
        state.save(st)
        _, out = self.go()
        self.assertEqual((out["result"], self.captures), ("skipped", 0))
        self.assertIn("暂停", out["detail"])

    def test_recent_capture_skips_unless_forced(self):
        st = state.load()
        st["last_capture_at"] = (datetime.now(UTC) - timedelta(hours=5)).isoformat()
        state.save(st)
        _, out = self.go()
        self.assertEqual((out["result"], self.captures), ("skipped", 0))
        _, out = self.go(force=True)
        self.assertEqual((out["result"], self.captures), ("captured", 1))

    def test_early_boot_skips(self):
        _, out = self.go(uptime=60.0)
        self.assertEqual((out["result"], self.captures), ("skipped", 0))

    def test_captures_and_records_last_auto(self):
        self.level = "warn"
        code, out = self.go()
        self.assertEqual(code, 0)
        self.assertEqual(sorted(out), ["commit", "detail", "doctor_level", "health", "result"])
        self.assertEqual(
            (out["result"], out["commit"], out["doctor_level"]), ("captured", "abc1234", "warn")
        )
        last = state.load()["last_auto"]
        self.assertEqual((last["result"], last["detail"]), ("captured", "1 项有变化"))
        datetime.fromisoformat(last["at"])

    def test_real_capture_sets_gap_and_status_shows_last_auto(self):
        self.put(".zshrc", "x")
        self.init()
        code, out = auto.run(self.cfg(), probes=hprobes())
        self.assertEqual(out["result"], "captured", out)
        code, out = auto.run(self.cfg(), probes=hprobes())
        self.assertEqual(out["result"], "skipped")
        code, out = self.hako("status", "--json")
        self.assertEqual(json.loads(out)["last_auto"]["result"], "skipped")


if __name__ == "__main__":
    unittest.main()
