import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fake_cfdrive import TOKEN, Drive

from hako import cfdrive


class Client(unittest.TestCase):
    def setUp(self) -> None:
        self.drive = Drive(chunk_size=1000)
        self.drive.__enter__()
        self.addCleanup(self.drive.__exit__)
        self.conf = cfdrive.Conf(self.drive.base, TOKEN, "/")
        self.sleeps: list[float] = []
        p = mock.patch("hako.cfdrive._sleep", self.sleeps.append)
        p.start()
        self.addCleanup(p.stop)
        self.tmp = Path(tempfile.mkdtemp(prefix="hako-cf-"))

    def file(self, name: str, data: bytes) -> Path:
        p = self.tmp / name
        p.write_bytes(data)
        return p

    def test_small_file_goes_one_shot_after_instant_check(self):
        src = self.file("a.tar.gz", b"small blob")

        out = cfdrive.upload(self.conf, src, "/rog/big/a.tar.gz")

        self.assertEqual(out["mode"], "one-shot")
        self.assertEqual(self.drive.files["/rog/big/a.tar.gz"], b"small blob")
        self.assertIn("/rog/big", self.drive.dirs)
        self.assertEqual(len(self.drive.requests("POST", "/api/v1/uploads")), 1)

    def test_big_file_is_chunked_and_committed(self):
        data = os.urandom(3500)
        src = self.file("b.tar.gz", data)
        with mock.patch("hako.cfdrive.ONE_SHOT_MAX", 100):
            out = cfdrive.upload(self.conf, src, "/rog/big/b.tar.gz")

        self.assertEqual(out["mode"], "chunked")
        self.assertEqual(self.drive.files["/rog/big/b.tar.gz"], data)
        self.assertEqual(len(self.drive.requests("PUT", "/api/v1/uploads/chunk")), 4)
        self.assertEqual(self.drive.commits[0]["receipts"], ["r0", "r1", "r2", "r3"])
        self.assertNotIn("folds", self.drive.commits[0])

    def test_many_chunks_fold_by_aligned_groups(self):
        data = os.urandom(4500)  # 5 chunks, groups of 2 -> 2 folds + 1 loose receipt
        src = self.file("c.tar.gz", data)
        with mock.patch("hako.cfdrive.ONE_SHOT_MAX", 100), mock.patch("hako.cfdrive.FOLD_GROUP", 2):
            cfdrive.upload(self.conf, src, "/c.tar.gz")

        self.assertEqual(self.drive.files["/c.tar.gz"], data)
        self.assertEqual(self.drive.commits[0]["folds"], ["f0-1", "f2-3"])
        self.assertEqual(self.drive.commits[0]["receipts"], ["r4"])

    def test_known_sha_is_an_instant_upload(self):
        data = os.urandom(2500)
        self.drive.blobs[hashlib.sha256(data).hexdigest()] = data
        src = self.file("d.tar.gz", data)

        out = cfdrive.upload(self.conf, src, "/x/d.tar.gz")

        self.assertTrue(out["instant"])
        self.assertEqual(self.drive.files["/x/d.tar.gz"], data)
        self.assertEqual(self.drive.requests("PUT", "/api/v1/uploads/chunk"), [])
        self.assertEqual(self.drive.requests("POST", "/api/v1/upload"), [])

    def test_429_waits_retry_after_then_succeeds(self):
        self.drive.throttle = 1
        src = self.file("e.tar.gz", b"hello")

        cfdrive.upload(self.conf, src, "/e.tar.gz")

        self.assertEqual(self.sleeps, [1.0])
        self.assertEqual(self.drive.files["/e.tar.gz"], b"hello")

    def test_503_retries_are_bounded(self):
        self.drive.unavailable = 100

        with self.assertRaises(cfdrive.CfError) as cm:
            cfdrive.me(self.conf)

        self.assertEqual(len(self.sleeps), cfdrive.RETRIES)
        self.assertIn("503", str(cm.exception))
        self.assertNotIn(TOKEN, str(cm.exception))

    def test_download_resumes_partial_file_and_capped_responses(self):
        data = os.urandom(3300)
        self.drive.files["/f.bin"] = data
        self.drive.cap = 1000  # each response stops at 1000 bytes, like the Free plan cap
        out = self.tmp / "f.bin"
        out.write_bytes(data[:500])

        size = cfdrive.download(self.conf, "/f.bin", out, hashlib.sha256(data).hexdigest())

        self.assertEqual(size, 3300)
        self.assertEqual(out.read_bytes(), data)
        ranges = [h["Range"] for _, _, h in self.drive.requests("GET", "/api/v1/files/")]
        self.assertEqual(ranges, ["bytes=500-", "bytes=1500-", "bytes=2500-"])

    def test_download_with_wrong_sha_is_deleted(self):
        self.drive.files["/g.bin"] = b"payload"
        out = self.tmp / "g.bin"

        with self.assertRaises(cfdrive.CfError):
            cfdrive.download(self.conf, "/g.bin", out, "0" * 64)

        self.assertFalse(out.exists())

    def test_bad_token_is_not_retried_and_not_echoed(self):
        conf = cfdrive.Conf(self.drive.base, "hxd_wrong_token_value", "/")

        with self.assertRaises(cfdrive.CfError) as cm:
            cfdrive.me(conf)

        self.assertIn("401", str(cm.exception))
        self.assertNotIn("hxd_wrong_token_value", str(cm.exception) + repr(conf))
        self.assertEqual(self.sleeps, [])


class Config(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="hako-cfh-"))
        env = {"HOME": str(self.home)}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        for k in ("HXD_BASE", "HXD_TOKEN", "HXD_ROOT"):
            os.environ.pop(k, None)
        self.path = self.home / ".config/hako/cfdrive.json"
        self.path.parent.mkdir(parents=True)

    def write(self, mode: int) -> None:
        body = {"base": "https://drive.example.com/", "token": TOKEN, "root": "hako/"}
        self.path.write_text(json.dumps(body), encoding="utf-8")
        self.path.chmod(mode)

    def test_missing_config_is_not_configured(self):
        self.assertEqual(cfdrive.load(), (None, cfdrive.NOT_CONFIGURED))

    def test_group_readable_file_is_refused(self):
        self.write(0o644)

        conf, warn = cfdrive.load()

        self.assertIsNone(conf)
        self.assertIn("chmod 600", warn)
        self.assertNotIn(TOKEN, warn)

    def test_private_file_is_used(self):
        self.write(0o600)

        conf, warn = cfdrive.load()

        self.assertEqual((conf.base, conf.root, warn), ("https://drive.example.com", "/hako", ""))
        self.assertNotIn(TOKEN, repr(conf))

    def test_env_wins_over_file(self):
        self.write(0o644)
        with mock.patch.dict(os.environ, {"HXD_BASE": "https://d.example", "HXD_TOKEN": "hxd_e"}):
            conf, _ = cfdrive.load()
        self.assertEqual((conf.base, conf.token, conf.root), ("https://d.example", "hxd_e", "/"))

    def test_paths_are_normalised_and_dotdot_rejected(self):
        self.assertEqual(cfdrive.join("/", "rog", "big", "a.tar.gz"), "/rog/big/a.tar.gz")
        self.assertEqual(cfdrive.join("/hako/", "rog"), "/hako/rog")
        with self.assertRaises(cfdrive.CfError):
            cfdrive.norm("/a/../b")


if __name__ == "__main__":
    unittest.main()
