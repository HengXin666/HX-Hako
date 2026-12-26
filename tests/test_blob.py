import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import HakoCase, git

from hako import blob

BLOB = """
[[item]]
id = "big"
module = "shell"
kind = "blob"
src = "big"

[[item]]
id = "kern"
module = "ime"
kind = "blob"
dest = ".local/share/np"

[item.members]
"np" = ".local/share/np/np"
"BuildIn" = "dev/far/BuildIn"
"""


class Blob(HakoCase):
    def setUp(self) -> None:
        super().setUp()
        self.fake.tools.add("gh")
        self.release = self.tmp / "release"
        self.release.mkdir()
        self.uploads: list[str] = []
        for target, fn in (
            ("hako.gh.upload", self.upload),
            ("hako.gh.download", self.download),
        ):
            p = mock.patch(target, fn)
            p.start()
            self.addCleanup(p.stop)

    def upload(self, repo: str, path: Path):
        self.assertEqual(repo, "me/hx-hako-data")
        self.uploads.append(path.name)
        shutil.copy(path, self.release / path.name)
        return None

    def download(self, repo: str, asset: str, dest: Path):
        self.assertEqual(repo, "me/hx-hako-data")
        shutil.copy(self.release / asset, dest / asset)
        return None

    def setup_repo(self, remote: bool = True) -> None:
        self.put("big/a.txt", "one")
        self.put("big/sub/b.bin", "two")
        self.put(".local/share/np/np", "kernel")
        self.put("dev/far/BuildIn/data.dat", "dict")
        self.init(BLOB)
        if remote:
            # The local bare remote stands in for a GitHub repo
            p = mock.patch("hako.gh.slug", lambda url: "me/hx-hako-data" if url else None)
            p.start()
            self.addCleanup(p.stop)

    def test_unchanged_hash_does_not_upload_again(self):
        self.setup_repo()
        code, out = self.hako("capture")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.uploads), 2)
        first = blob.read_pointer(self.data, "big")

        code, out = self.hako("capture", "--json")

        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.uploads), 2)
        item = next(i for i in json.loads(out)["items"] if i["id"] == "big")
        self.assertFalse(item["changed"])
        self.assertEqual(blob.read_pointer(self.data, "big"), first)

    def test_changed_content_uploads_and_moves_pointer(self):
        self.setup_repo()
        self.hako("capture")
        old = blob.read_pointer(self.data, "big")
        self.put("big/a.txt", "changed")

        code, out = self.hako("capture")

        self.assertEqual(code, 0, out)
        new = blob.read_pointer(self.data, "big")
        self.assertNotEqual(new["sha256"], old["sha256"])
        self.assertEqual(new["asset"], f"big-{new['sha256'][:12]}.tar.gz")
        self.assertEqual(self.uploads[-1], new["asset"])
        self.assertEqual((new["files"], new["bytes"]), (2, len("changed") + len("two")))
        self.assertEqual(
            sorted(new), ["asset", "bytes", "captured_at", "files", "repo", "sha256", "store"]
        )
        self.assertEqual(new["repo"], "me/hx-hako-data")
        tracked = git("ls-files", cwd=self.data).splitlines()
        self.assertFalse([f for f in tracked if f.endswith(".tar.gz")])

    def test_restore_downloads_and_extracts(self):
        self.setup_repo()
        self.hako("capture")
        shutil.rmtree(self.home / "big")
        shutil.rmtree(self.home / ".local/share/np")

        code, out = self.hako("restore", "--latest", "--only", "shell,ime")

        self.assertEqual(code, 0, out)
        self.assertEqual((self.home / "big/sub/b.bin").read_text(), "two")
        self.assertEqual((self.home / ".local/share/np/np").read_text(), "kernel")
        self.assertEqual((self.home / ".local/share/np/BuildIn/data.dat").read_text(), "dict")

    def test_no_remote_keeps_old_pointer_and_warns(self):
        self.setup_repo(remote=False)

        code, out = self.hako("capture", "--json")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.uploads, [])
        self.assertIsNone(blob.read_pointer(self.data, "big"))
        self.assertTrue(any("big" in w for w in json.loads(out)["warnings"]))

    def test_secret_text_inside_blob_is_left_out(self):
        self.setup_repo()
        self.put("big/key.env", "TOKEN=ghp_" + "a" * 30 + "\n")

        code, out = self.hako("capture", "--json")

        self.assertEqual(code, 0, out)
        item = next(i for i in json.loads(out)["items"] if i["id"] == "big")
        self.assertIn("key.env", item["secrets"][0])
        self.assertEqual(blob.read_pointer(self.data, "big")["files"], 2)


if __name__ == "__main__":
    unittest.main()
