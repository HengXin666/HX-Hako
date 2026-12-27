"""Temp HOME, a local bare repo as the data remote and a fake process layer for hako tests"""

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

try:
    import hx_git_db  # noqa: F401
except ImportError:
    # No network for pip: a local HX-Git-DB checkout, HAKO_GITDB_SRC=<its root>
    sys.path.insert(0, str(Path(os.environ.get("HAKO_GITDB_SRC", "")) / "src"))

from hako import cli, config, gitstore  # noqa: E402

IDENT = ["-c", "user.name=t", "-c", "user.email=t@localhost"]


def git(*args: str, cwd: Path | None = None, env: dict | None = None) -> str:
    e = {**os.environ, **(env or {})}
    p = subprocess.run(["git", *IDENT, *args], cwd=cwd, capture_output=True, text=True, env=e)
    if p.returncode:
        raise AssertionError(f"git {args}: {p.stderr}")
    return p.stdout.strip()


def head(repo: Path) -> str:
    return git("rev-parse", "HEAD", cwd=repo)


def tags(repo: Path, prefix: str) -> list[str]:
    """Tags under prefix, newest first"""
    return git("tag", "--list", f"{prefix}*", "--sort=-creatordate", cwd=repo).splitlines()


def commit_of(repo: Path, rev: str) -> str:
    return git("rev-parse", f"{rev}^{{commit}}", cwd=repo)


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
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir(mode=0o700)
        self.remote = self.tmp / "remote.git"
        self.boot = "boota"
        self.fake = FakeSh()
        self._peeks = 0
        env = {
            "HOME": str(self.home),
            "GIT_CONFIG_NOSYSTEM": "1",
            "XDG_RUNTIME_DIR": str(self.run_dir),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            # stderr is captured together with stdout here; tests that read the stream enable it
            "HAKO_PROGRESS": "0",
        }
        patches = [
            mock.patch.dict(os.environ, env),
            mock.patch("hako.sh.which", self.fake.which),
            mock.patch("hako.sh.run", self.fake.run),
            mock.patch("hako.sh.shell", self.fake.shell),
            mock.patch("hako.software.fetch_json", _offline),
            mock.patch("hako.health.read_boot_id", lambda: self.boot),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for key in ("HAKO_DATA", "HAKO_REMOTE", "HAKO_BRANCH", "HXD_BASE", "HXD_TOKEN", "HXD_ROOT"):
            os.environ.pop(key, None)
        # The aggregate repo: main holds only a README, apps live on their own branches
        git("init", "-q", "--bare", "-b", "main", str(self.remote))
        seed = self.tmp / "seed"
        git("clone", "-q", str(self.remote), str(seed))
        (seed / "README.md").write_text("main holds no data\n", encoding="utf-8")
        git("add", "-A", cwd=seed)
        git("commit", "-q", "-m", "readme", cwd=seed)
        git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=seed)
        shutil.rmtree(seed)

    @property
    def data(self) -> Path:
        """A fresh clone of the hako branch with its tags, for looking only"""
        self._peeks += 1
        dest = self.tmp / f"peek-{self._peeks}"
        git("clone", "-q", "--single-branch", "--branch", "hako", str(self.remote), str(dest))
        git("fetch", "-q", "origin", "+refs/tags/*:refs/tags/*", cwd=dest)
        return dest

    def cfg(self) -> config.Remote:
        return config.load()

    def tag(self, name: str, sha: str, date: str | None = None) -> None:
        repo = self.data
        env = {"GIT_COMMITTER_DATE": date} if date else None
        git("tag", "-a", name, "-m", name, sha, cwd=repo, env=env)
        git("push", "-q", "origin", f"refs/tags/{name}", cwd=repo)

    def write_files(self, files: dict[str, str]) -> None:
        r = self.cfg()
        with gitstore.session(r.url, r.branch, write=True) as s:
            for rel, text in files.items():
                (s.path / rel).parent.mkdir(parents=True, exist_ok=True)
                (s.path / rel).write_text(text, encoding="utf-8")
            s.db.commit("edit")

    def leftovers(self) -> list[str]:
        return sorted(p.name for p in self.run_dir.iterdir())

    def put(self, rel: str, text: str) -> Path:
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def hako(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(list(args))
        return code, out.getvalue()

    def init(self, manifest_text: str | None = None) -> None:
        code, out = self.hako("init", str(self.remote))
        self.assertEqual(code, 0, out)
        if manifest_text is not None:
            self.write_files({"hako.toml": manifest_text})
