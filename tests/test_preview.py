"""capture --dry-run without a clone: snapshot.json, the stat cache, progress events, cancel"""

import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import HakoCase, git, head

from hako import capture, cli, hashcache, manifest, snapshot

PROJ = """
[[item]]
id = "proj"
module = "shell"
kind = "dir"
src = "proj"
exclude = ["*.log"]

[[item]]
id = "one"
module = "shell"
kind = "file"
src = "one.conf"

[[item]]
id = "lnk"
module = "agents"
kind = "links"
src = "lnk"

[[item]]
id = "ext"
module = "vscode"
kind = "command"
capture = "code --list-extensions --show-versions"
output = "extensions.txt"
restore = "true"

[[item]]
id = "big"
module = "desktop"
kind = "blob"
src = "big"
"""
OLD = time.time() - 3600  # older than the racy window, so the stat cache keeps it


class Preview(HakoCase):
    def setUp(self) -> None:
        super().setUp()
        self.fake.tools.add("gh")  # blob uploads "work": gh is faked to succeed
        self.put("proj/a.txt", "a")
        self.put("proj/sub/b.txt", 'token = "abcdefghijklmnop1234"\n')  # redacted
        self.put("proj/key.pem", "-----BEGIN RSA PRIVATE KEY-----\n")  # dropped
        self.put("proj/x.log", "ignored")
        self.put("one.conf", "1")
        self.put("big/blob.bin", "B" * 1000)
        (self.home / "lnk").mkdir()
        os.symlink("/nowhere/a", self.home / "lnk/a")
        self.age()

    def age(self, when: float = OLD) -> None:
        for p in self.home.rglob("*"):
            if not p.is_symlink():
                os.utime(p, (when, when))

    def init_proj(self) -> None:
        with mock.patch.object(capture.gh, "slug", lambda url: "o/data"):
            self.init(PROJ)

    def run_json(self, *args: str) -> dict:
        with mock.patch("hako.stores.put", lambda *a: ({"store": "release", "repo": "o/d"}, None)):
            with mock.patch.object(capture.gh, "slug", lambda url: "o/data"):
                code, out = self.hako("capture", "--json", *args)
        self.assertEqual(code, 0, out)
        return json.loads(out)

    @staticmethod
    def changed(result: dict) -> dict:
        return {it["id"]: it["changed"] for it in result["items"]}

    def preview_then_capture(self) -> tuple[dict, dict]:
        dry = self.run_json("--dry-run")
        real = self.run_json()
        return dry, real

    def test_preview_agrees_with_capture_after_each_kind_of_change(self):
        self.init_proj()
        self.run_json()
        dry = self.run_json("--dry-run")
        self.assertEqual(set(self.changed(dry).values()), {False}, dry)

        steps = {
            "edit": lambda: self.put("proj/a.txt", "a2"),
            "add": lambda: self.put("proj/new/c.txt", "c"),
            "delete": lambda: (self.home / "proj/sub/b.txt").unlink(),
            "secret value only": lambda: self.put(
                "proj/sub/b.txt", 'token = "zzzzzzzzzzzzzzzzzz99"\n'
            ),
            "file item": lambda: self.put("one.conf", "2"),
            "link": lambda: os.symlink("/nowhere/b", self.home / "lnk/b"),
            "command output": lambda: self.fake.outputs.__setitem__("pacman -Qqe", "git\nvim\n"),
            "blob": lambda: self.put("big/blob.bin", "C" * 1000),
            "excluded only": lambda: self.put("proj/y.log", "still ignored"),
        }
        for name, change in steps.items():
            with self.subTest(change=name):
                change()
                self.age(time.time() - 1800 + len(name))  # new stamps, outside the racy window
                dry, real = self.preview_then_capture()
                self.assertEqual(self.changed(dry), self.changed(real), name)
                self.assertEqual(
                    [(i["files"], i["bytes"], i["secrets"], i["redacted"]) for i in dry["items"]],
                    [(i["files"], i["bytes"], i["secrets"], i["redacted"]) for i in real["items"]],
                )
                self.assertEqual(dry["base"]["source"], "cache")

    def test_secret_value_change_is_not_a_change(self):
        self.init_proj()
        self.run_json()
        self.put("proj/sub/b.txt", 'token = "yyyyyyyyyyyyyyyyyy77"\n')
        self.age(OLD + 5)
        self.assertFalse(self.changed(self.run_json("--dry-run"))["proj"])

    def test_preview_makes_no_clone_and_works_offline_and_without_hx_git_db(self):
        self.init_proj()
        self.run_json()
        self.put("proj/a.txt", "changed")
        self.age(OLD + 10)
        moved = self.tmp / "away.git"
        self.remote.rename(moved)  # the network is gone

        real_import = __import__

        def no_gitdb(name, *a, **kw):
            if name.startswith("hx_git_db"):
                raise ImportError(name)
            return real_import(name, *a, **kw)

        with mock.patch("builtins.__import__", no_gitdb):
            result = self.run_json("--dry-run")

        self.assertTrue(self.changed(result)["proj"])
        self.assertEqual(result["base"]["source"], "cache")
        self.assertFalse(result["base"]["verified"])
        self.assertTrue(any("没连上数据仓库" in w for w in result["warnings"]), result["warnings"])
        self.assertEqual(self.leftovers(), [])

    def test_cold_preview_fetches_the_snapshot_without_a_checkout(self):
        self.init_proj()
        self.run_json()
        warm = self.run_json("--dry-run")
        snapshot.path().unlink()
        shutil.rmtree(hashcache.path().parent)

        cold = self.run_json("--dry-run")

        self.assertEqual(cold["base"]["source"], "remote")
        self.assertEqual(cold["base"]["sha"], head(self.data))
        self.assertEqual(self.changed(cold), self.changed(warm))
        self.assertEqual(self.leftovers(), [])
        snap = json.loads(snapshot.path().read_text())
        self.assertIn("files/proj/a.txt", snap["tree"])
        self.assertIn("big", snap["pointers"])
        text = snapshot.path().read_text()  # ids and paths only, never contents
        self.assertNotIn("PRIVATE KEY", text)
        self.assertNotIn("BBBB", text)

    def test_branch_moved_elsewhere_is_compared_against_the_new_head(self):
        self.init_proj()
        self.run_json()
        # another machine captures a different proj/a.txt and pushes
        other = self.data
        (other / "files/proj/a.txt").write_text("from the other machine")
        git("commit", "-qam", "capture other 2026", cwd=other)
        git("push", "-q", "origin", "HEAD:hako", cwd=other)

        result = self.run_json("--dry-run")

        self.assertEqual(result["base"]["sha"], head(other))
        self.assertEqual(result["base"]["source"], "remote")
        self.assertTrue(self.changed(result)["proj"])

    def test_unchanged_files_are_not_read_again(self):
        self.init_proj()
        self.run_json()
        self.run_json("--dry-run")  # fills the stat cache
        calls = []
        real = capture.secrets.redact

        def counting(data):
            if not data.startswith(b"ms-python"):  # the command item runs every time
                calls.append(data)
            return real(data)

        with mock.patch.object(capture.secrets, "redact", counting):
            self.run_json("--dry-run")
            self.assertEqual(calls, [])
            edited = self.put("proj/a.txt", "edited")
            os.utime(edited, (OLD + 20, OLD + 20))
            self.assertTrue(self.changed(self.run_json("--dry-run"))["proj"])
            self.assertEqual(calls, [b"edited"])

    def test_racy_files_are_not_cached(self):
        self.init_proj()
        self.run_json()
        self.put("proj/a.txt", "just now")  # mtime is now: same-size rewrites could hide
        self.run_json("--dry-run")
        cache = json.loads(hashcache.path().read_text())
        self.assertNotIn(str(self.home / "proj/a.txt"), cache["files"])
        self.assertIn(str(self.home / "one.conf"), cache["files"])
        self.assertEqual(hashcache.path().stat().st_mode & 0o777, 0o600)


class ProgressStream(HakoCase):
    def test_ndjson_events_then_one_result(self):
        self.put("proj/a.txt", "a")
        self.put("one.conf", "1")
        self.init(PROJ)
        self.hako("capture")
        err, out = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"HAKO_PROGRESS": "1"}):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main(["capture", "--dry-run", "--json"])

        self.assertEqual(code, 0)
        result = json.loads(out.getvalue())
        events = [json.loads(line) for line in err.getvalue().splitlines()]
        self.assertTrue(all(e["event"] in ("progress", "item") for e in events))
        self.assertEqual(events[0]["phase"], "start")
        self.assertEqual(events[-1], {**events[-1], "event": "progress", "phase": "done"})
        items = [e for e in events if e["event"] == "item"]
        self.assertEqual([e["done"] for e in items], list(range(1, len(result["items"]) + 1)))
        self.assertEqual(
            sorted(e["item"]["id"] for e in items), sorted(i["id"] for i in result["items"])
        )
        self.assertEqual({e["total"] for e in items}, {len(result["items"])})
        scans = [e for e in events if e.get("phase") == "scan" and "done" in e]
        self.assertEqual([e["done"] for e in scans], sorted(e["done"] for e in scans))
        elapsed = [e["elapsed"] for e in events]
        self.assertEqual(elapsed, sorted(elapsed))

    def test_other_commands_and_text_mode_stay_quiet(self):
        self.put("proj/a.txt", "a")
        self.init(PROJ)
        for args in (["capture", "--dry-run"], ["status", "--json"]):
            err = io.StringIO()
            with mock.patch.dict(os.environ, {"HAKO_PROGRESS": "1"}):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    cli.main(args)
            self.assertNotIn('"event"', err.getvalue(), args)


class Process(HakoCase):
    """The real process as the GUI runs it: first event latency and SIGTERM cancel"""

    def spawn(self, *args: str, extra_path: Path | None = None) -> subprocess.Popen:
        root = Path(__file__).resolve().parents[1]
        gitdb = Path(os.environ.get("HAKO_GITDB_SRC", "")) / "src"
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(root), str(gitdb), *sys.path]),
            "HAKO_PROGRESS": "1",
        }
        if extra_path:
            env["PATH"] = f"{extra_path}{os.pathsep}{env['PATH']}"
        return subprocess.Popen(
            [sys.executable, "-m", "hako", *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            cwd=self.tmp,
        )

    def test_first_event_comes_before_any_work(self):
        self.put("proj/a.txt", "a")
        self.init(PROJ)
        t0 = time.monotonic()
        p = self.spawn("capture", "--dry-run", "--json")
        first = json.loads(p.stderr.readline())
        latency = time.monotonic() - t0
        rest, _ = p.communicate(timeout=60)
        self.assertEqual((first["event"], first["phase"]), ("progress", "start"))
        self.assertLess(latency, 1.0)  # ~50 ms on a desktop; generous for loaded CI
        self.assertEqual(p.returncode, 0)
        self.assertIn("items", json.loads(rest))

    def test_sigterm_cancels_and_removes_the_temp_clone(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        slow = bin_dir / "code"
        slow.write_text("#!/bin/sh\nsleep 30\n")
        slow.chmod(0o755)
        self.put("proj/a.txt", "a")
        self.init(PROJ)
        p = self.spawn("capture", "--json", extra_path=bin_dir)  # a real capture clones
        for line in p.stderr:
            if json.loads(line).get("phase") == "scan":
                break
        self.assertTrue(self.leftovers(), "the temp clone exists while capturing")
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 130)
        self.assertEqual(json.loads(out), {"error": "已取消", "code": 130})
        self.assertEqual(self.leftovers(), [])


class WalkPruning(unittest.TestCase):
    """The pruned walk finds exactly what testing every file against every pattern finds"""

    @staticmethod
    def brute(root: Path, include, exclude) -> list[str]:
        excl = manifest.GLOBAL_EXCLUDE + tuple(exclude)
        out = []
        for p in root.rglob("*"):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and any(manifest.match(i, rel) for i in include):
                if not manifest.is_excluded(rel, excl):
                    out.append(rel)
        return sorted(out)

    def test_firefox_like_tree(self):
        import tempfile

        root = Path(tempfile.mkdtemp(prefix="hako-walk-"))
        self.addCleanup(shutil.rmtree, root, True)
        for rel in (
            "profiles.ini",
            "installs.ini",
            "x.default-release/prefs.js",
            "x.default-release/user.js",
            "x.default-release/chrome/a/b/userChrome.css",
            "x.default-release/extensions/e1.xpi",
            "x.default-release/storage/default/site/idb/1.sqlite",
            "x.default-release/storage/default/site/ls/data",
            "x.default-release/cache/x",
            "x.default-release/logins.json",
            "other.default/prefs.js",
            "deep/a/b/c/d.txt",
        ):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("x")
        items = {i.id: i for i in manifest.load(manifest.DEFAULT_MANIFEST)}
        cases = [
            (items["firefox"].include, items["firefox"].exclude),
            (items["firefox-extensions"].include, ()),
            (("**",), ()),
            (("deep/**/d.txt", "*.ini"), ("installs.ini",)),
            (("**/prefs.js",), ("other.default",)),
        ]
        for include, exclude in cases:
            with self.subTest(include=include):
                self.assertEqual(
                    manifest.walk(root, include, exclude), self.brute(root, include, exclude)
                )


if __name__ == "__main__":
    unittest.main()
