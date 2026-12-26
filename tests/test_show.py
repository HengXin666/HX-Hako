import hashlib
import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import HakoCase

from hako import show, state

ITEMS = """
[[item]]
id = "conf"
module = "vscode"
kind = "dir"
src = "conf"
required = true

[[item]]
id = "big"
module = "ime"
kind = "blob"
src = "big"
"""

SETTINGS = '{"editor.fontSize": 14}\n'
SECRET = "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n"


class Show(HakoCase):
    def setUp(self) -> None:
        super().setUp()
        self.release = self.tmp / "release"
        self.release.mkdir()
        self.fake.tools.add("gh")
        for target, fn in (
            ("hako.gh.upload", lambda repo, p: shutil.copy(p, self.release / p.name) and None),
            ("hako.gh.slug", lambda url: "me/data" if url else None),
        ):
            p = mock.patch(target, fn)
            p.start()
            self.addCleanup(p.stop)
        self.put("conf/settings.json", SETTINGS)
        self.put("conf/token.conf", SECRET)
        (self.home / "conf/icon.png").write_bytes(b"\x89PNG\0\0binary")
        self.put("big/kern.dat", "kernel-data")
        self.put("big/sub/dict.txt", "dict")
        self.init(ITEMS)

    def capture(self) -> None:
        code, out = self.hako("capture")
        self.assertEqual(code, 0, out)

    def show(self, *args: str) -> dict:
        code, out = self.hako("show", "--json", *args)
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def test_capture_writes_index_with_sizes_hashes_and_secret_hits(self):
        self.capture()

        idx = json.loads((self.data / "index.json").read_text())

        self.assertTrue(idx["captured_at"])
        items = {i["id"]: i for i in idx["items"]}
        conf = items["conf"]
        self.assertEqual((conf["module"], conf["kind"], conf["required"]), ("vscode", "dir", True))
        files = {f["path"]: f for f in conf["files"]}
        self.assertEqual(sorted(files), ["icon.png", "settings.json"])
        st = files["settings.json"]
        self.assertEqual(st["bytes"], len(SETTINGS))
        self.assertEqual(st["sha256"], hashlib.sha256(SETTINGS.encode()).hexdigest())
        self.assertTrue(st["text"])
        self.assertFalse(files["icon.png"]["text"])
        self.assertEqual(conf["bytes"], sum(f["bytes"] for f in conf["files"]))
        self.assertEqual(conf["secret_skipped"], ["token.conf: private-key"])
        big = items["big"]
        self.assertEqual(big["blob"]["files"], 2)
        self.assertEqual(
            sorted((f["path"], f["bytes"]) for f in big["files"]),
            [("kern.dat", 11), ("sub/dict.txt", 4)],
        )
        self.assertIn("explicit.txt", [f["path"] for f in items["packages"]["files"]])
        self.assertIn("hako.toml", [f["path"] for f in items["_meta"]["files"]])

    def test_show_lists_items_and_caches_offline(self):
        self.capture()

        res = self.show()

        self.assertEqual((res["rev"], res["is_good"], res["has_index"]), ("HEAD", False, True))
        self.assertIn("conf", [i["id"] for i in res["items"]])
        self.assertEqual(res["summary"]["secret_skipped"], 1)
        self.assertTrue(show.cache_path(res["sha"]).is_file())
        with mock.patch("hako.gitstore.session", side_effect=AssertionError("network")):
            again = self.show()
        self.assertTrue(again["cached"])
        self.assertEqual(again["items"], res["items"])
        code, out = self.hako("show")
        self.assertIn("其中 1 个文件因疑似密钥未备份", out)

    def test_show_file_returns_text_and_refuses_binary(self):
        self.capture()

        res = self.show("--file", "conf/settings.json")

        self.assertEqual(res["text"], SETTINGS)
        self.assertEqual((res["bytes"], res["truncated"]), (len(SETTINGS), False))
        code, out = self.hako("show", "--json", "--file", "conf/icon.png")
        self.assertEqual(code, 1)
        self.assertIn("二进制", json.loads(out)["error"])
        raw = self.show("--file", "conf/icon.png", "--raw")
        self.assertEqual(raw["encoding"], "base64")
        code, out = self.hako("show", "--json", "--file", "big/kern.dat")
        self.assertEqual(code, 1)
        self.assertIn("大文件包", json.loads(out)["error"])

    def test_old_snapshot_without_index_falls_back_to_ls_tree(self):
        self.write_files({"files/conf/a.txt": "hi", "packages/explicit.txt": "git\n"})

        res = self.show("--refresh")

        self.assertFalse(res["has_index"])
        conf = next(i for i in res["items"] if i["id"] == "conf")
        self.assertEqual(conf["module"], "vscode")
        self.assertEqual(
            conf["files"], [{"path": "a.txt", "bytes": None, "sha256": None, "text": None}]
        )
        self.assertIsNone(res["summary"]["bytes"])
        self.assertEqual(self.show("--file", "conf/a.txt")["text"], "hi")

    def test_cache_keeps_last_five(self):
        d = state.state_dir()
        d.mkdir(parents=True, exist_ok=True)
        for i in range(7):
            Path(d / f"index-{i:040d}.json").write_text("{}")
        self.capture()
        self.show()
        self.assertEqual(len(list(d.glob("index-*.json"))), show.KEEP)


if __name__ == "__main__":
    unittest.main()
