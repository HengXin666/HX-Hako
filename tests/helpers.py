"""Temp HOME, temp data repo and a fake process layer for hako tests"""

import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from hako import cli


class FakeSh:
    """Stands in for pacman, paru, code and the restore shell commands"""

    def __init__(self) -> None:
        self.tools = {"pacman", "paru", "code"}
        self.calls: list = []
        self.shell_rc = 0
        self.outputs = {
            "pacman -Qqe": "git\nnvidia-open-dkms\nplasma-meta\n",
            "pacman -Qqm": "paru\n",
        }

    def which(self, name: str) -> str | None:
        return f"/usr/bin/{name}" if name in self.tools else None

    def run(self, args, capture=True, cwd=None, timeout=None):
        self.calls.append(list(args))
        out = self.outputs.get(" ".join(args[:2]), "")
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    def shell(self, cmd: str):
        self.calls.append(cmd)
        if cmd.startswith("code --list-extensions"):
            return subprocess.CompletedProcess(cmd, 0, stdout="ms-python.python@1.0.0\n", stderr="")
        return subprocess.CompletedProcess(cmd, self.shell_rc, stdout="", stderr="boom")


def _offline(url):
    raise urllib.error.URLError("offline in tests")


class HakoCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="hako-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.data = self.tmp / "data"
        self.boot = "boota"
        self.fake = FakeSh()
        env = {"HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1"}
        patches = [
            mock.patch.dict(os.environ, env),
            mock.patch("hako.sh.which", self.fake.which),
            mock.patch("hako.sh.run", self.fake.run),
            mock.patch("hako.sh.shell", self.fake.shell),
            mock.patch("hako.software.fetch_json", _offline),
            mock.patch("hako.health.read_boot_id", lambda: self.boot),
        ]
        os.environ.pop("HAKO_DATA", None)
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def put(self, rel: str, text: str) -> Path:
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def hako(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main([*args, "--data", str(self.data)])
        return code, out.getvalue()

    def init(self, manifest_text: str | None = None) -> None:
        code, out = self.hako("init")
        self.assertEqual(code, 0, out)
        if manifest_text is not None:
            (self.data / "hako.toml").write_text(manifest_text, encoding="utf-8")
