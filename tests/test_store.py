import json
import os
import shutil
import unittest
from unittest import mock

from helpers import HakoCase, git, head
from hx_git_db import sync as gitdb_sync

from hako import capture, config, gitstore, state

PROJ = '[[item]]\nid = "proj"\nmodule = "shell"\nkind = "dir"\nsrc = "proj"\n'


class Store(HakoCase):
    def remote_rev(self, ref: str) -> str:
        return git("--git-dir", str(self.remote), "rev-parse", ref)

    def remote_tags(self) -> list[str]:
        out = git("--git-dir", str(self.remote), "tag", "--list")
        return sorted(out.splitlines())

    def test_init_makes_orphan_branch_with_seeds_and_leaves_main(self):
        main = self.remote_rev("main")

        code, out = self.hako("init", str(self.remote))

        self.assertEqual(code, 0, out)
        self.assertEqual(self.remote_rev("main"), main)
        gd = ["--git-dir", str(self.remote)]
        self.assertEqual(git(*gd, "rev-list", "--count", "hako"), "1")
        self.assertEqual(git(*gd, "log", "-1", "--format=%s", "hako"), "init hako data")
        files = git(*gd, "ls-tree", "-r", "--name-only", "hako").splitlines()
        for rel in ("hako.toml", "packages/required.txt", "packages/wanted.txt", "apps.txt"):
            self.assertIn(rel, files)
        self.assertNotIn("README.md", files)
        saved = json.loads(config.path().read_text())
        self.assertEqual(saved, {"remote": str(self.remote), "branch": "hako"})
        self.assertEqual(self.leftovers(), [])
        # A second init keeps the branch as it is
        self.assertEqual(self.hako("init")[0], 0)
        self.assertEqual(git(*gd, "rev-list", "--count", "hako"), "1")

    def test_custom_branch(self):
        code, out = self.hako("init", str(self.remote), "--branch", "hako-test")
        self.assertEqual(code, 0, out)
        self.assertEqual(config.load().branch, "hako-test")
        self.remote_rev("hako-test")

    def test_capture_leaves_no_temp_dir_even_when_it_raises(self):
        self.put("proj/a.txt", "x")
        self.init(PROJ)
        self.assertEqual(self.hako("capture")[0], 0)
        self.assertEqual(self.leftovers(), [])
        before = self.remote_rev("hako")
        self.put("proj/a.txt", "y")

        with (
            mock.patch("hako.capture.capture_packages", side_effect=RuntimeError("boom")),
            self.assertRaises(RuntimeError),
        ):
            capture.run(self.cfg())

        self.assertEqual(self.leftovers(), [])
        self.assertEqual(self.remote_rev("hako"), before)

    def test_only_hako_tags_are_fetched_and_pushed(self):
        self.init()
        peek = self.data
        git("tag", "-a", "release-1", "-m", "release-1", head(peek), cwd=peek)
        git("push", "-q", "origin", "refs/tags/release-1", cwd=peek)
        r = self.cfg()

        with gitstore.session(r.url, r.branch, write=True) as s:
            self.assertNotIn("release-1", s.db.tags())
            sha = s.db.head()
            s.db.tag("other/x", sha)
            s.db.tag("hako/good/20260101-0000-x", sha)

        self.assertEqual(self.remote_tags(), ["hako/good/20260101-0000-x", "release-1"])

    def test_restore_picks_newest_good_tag(self):
        self.put("proj/a.txt", "v1")
        self.init(PROJ)
        shas = []
        for v in ("v1", "v2", "v3"):
            self.put("proj/a.txt", v)
            self.hako("capture")
            shas.append(self.remote_rev("hako"))
        self.tag("hako/good/a-new", shas[0], date="2026-01-02T00:00:00+08:00")
        self.tag("hako/good/b-old", shas[1], date="2026-01-01T00:00:00+08:00")

        code, out = self.hako("restore", "--dry-run", "--json")

        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["rev"], "hako/good/a-new")
        self.assertEqual(json.loads(out)["sha"], shas[0])

    def test_status_and_history_read_cache_offline_and_refresh(self):
        self.put("proj/a.txt", "x")
        self.init(PROJ)
        self.hako("capture")
        head = self.remote_rev("hako")
        away = self.tmp / "away.git"
        shutil.move(self.remote, away)

        code, out = self.hako("status", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["head"]["sha"], head)
        code, out = self.hako("history", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)[0]["sha"], head)
        self.assertNotEqual(self.hako("status", "--refresh", "--json")[0], 0)

        shutil.move(away, self.remote)
        self.write_files({"apps.txt": "x a/b\n"})
        newer = self.remote_rev("hako")
        os.remove(state.state_dir() / "history.json")
        self.assertIsNone(json.loads(self.hako("status", "--json")[1])["head"])
        self.assertEqual(json.loads(self.hako("history", "--json")[1]), [])

        code, out = self.hako("status", "--refresh", "--json")

        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["head"]["sha"], newer)
        self.assertEqual(json.loads(self.hako("history", "--json")[1])[0]["sha"], newer)

    def test_push_conflict_rebases_and_retries(self):
        self.put("proj/a.txt", "1")
        self.init(PROJ)
        self.hako("capture")
        self.put("proj/a.txt", "2")
        self.boot = "bootb"  # meta.json differs from the first capture even within one second
        real = gitdb_sync._run_git
        calls = []

        def racing(args, cwd, **kw):
            branch = args[-1]
            if args[0] != "push" or branch.startswith("refs/tags/"):
                return real(args, cwd, **kw)
            calls.append(branch)
            if len(calls) == 1:
                other = self.tmp / "other"
                git("clone", "-q", "--branch", branch, str(self.remote), str(other))
                (other / "other.txt").write_text("from another machine\n")
                (other / "meta.json").write_text('{"host": "other"}\n')
                git("add", "-A", cwd=other)
                git("commit", "-q", "-m", "capture other now", cwd=other)
                git("push", "-q", "origin", f"HEAD:refs/heads/{branch}", cwd=other)
            return real(args, cwd, **kw)

        # Another machine pushes between this clone's fetch and its first push
        with (
            mock.patch.object(gitdb_sync, "_run_git", racing),
            mock.patch.object(gitdb_sync, "RETRY_DELAY", 0),
        ):
            code, out = self.hako("capture", "--json")

        self.assertEqual(code, 0, out)
        self.assertEqual(len(calls), 2)
        head = self.remote_rev("hako")
        self.assertEqual(json.loads(out)["commit"], head)
        self.assertIn(head, state.load()["health"])
        data = self.data
        subjects = git("log", "-3", "--format=%s", cwd=data).splitlines()
        self.assertTrue(subjects[0].startswith("capture "))
        self.assertEqual(subjects[1], "capture other now")
        self.assertEqual((data / "files/proj/a.txt").read_text(), "2")
        self.assertTrue((data / "other.txt").is_file())
        # This machine's newer meta.json wins the conflicting hunk
        self.assertNotEqual(json.loads((data / "meta.json").read_text())["host"], "other")
        self.assertEqual(self.leftovers(), [])

    def test_hako_data_is_ignored_with_a_warning(self):
        self.init()
        with mock.patch.dict(os.environ, {"HAKO_DATA": str(self.tmp / "old")}):
            code, out = self.hako("status")
        self.assertEqual(code, 0, out)
        self.assertIn("HAKO_DATA 已废弃", out)
        self.assertFalse((self.tmp / "old").exists())


if __name__ == "__main__":
    unittest.main()
