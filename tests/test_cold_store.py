import json
import shutil
import socket
import unittest
from unittest import mock

from fake_cfdrive import TOKEN, Drive
from helpers import HakoCase

from hako import blob, doctor

COLD = """
[[item]]
id = "big"
module = "shell"
kind = "blob"
store = "cfdrive"
src = "big"

[[item]]
id = "shell"
module = "shell"
kind = "dir"
src = "."
include = [".zshrc"]
"""


class ColdStore(HakoCase):
    def setUp(self) -> None:
        super().setUp()
        self.put("big/a.txt", "one")
        self.put("big/sub/b.bin", "two")
        self.put(".zshrc", "export A=1\n")
        p = mock.patch("hako.cfdrive._sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)

    def configure(self, drive: Drive, mode: int = 0o600) -> None:
        path = self.home / ".config/hako/cfdrive.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"base": drive.base, "token": TOKEN, "root": "/"}))
        path.chmod(mode)

    def test_unconfigured_cold_item_is_skipped_and_the_rest_captured(self):
        self.init(COLD)

        code, out = self.hako("capture", "--json")

        self.assertEqual(code, 0, out)
        res = json.loads(out)
        self.assertTrue(res["commit"])
        self.assertTrue(any("big" in w and "冷存储未配置" in w for w in res["warnings"]))
        self.assertIsNone(blob.read_pointer(self.data, "big"))
        self.assertTrue((self.data / "files/shell/.zshrc").is_file())
        code, out = self.hako("status", "--json")
        cold = json.loads(out)["cold_storage"]
        self.assertEqual((cold["configured"], cold["detail"]), (False, "冷存储未配置"))
        code, out = self.hako("status")
        self.assertIn("冷存储 HX-CF-Drive: 冷存储未配置", out)

    def test_group_readable_config_is_refused_with_warning(self):
        self.init(COLD)
        with Drive() as drive:
            self.configure(drive, 0o640)
            code, out = self.hako("capture", "--json")
            self.assertEqual(drive.log, [])
        self.assertEqual(code, 0, out)
        self.assertTrue(any("chmod 600" in w for w in json.loads(out)["warnings"]))
        self.assertNotIn(TOKEN, out)

    def test_capture_uploads_to_drive_and_restore_reads_it_back(self):
        self.init(COLD)
        with Drive(chunk_size=1 << 20) as drive:
            self.configure(drive)
            code, out = self.hako("capture", "--json")
            self.assertEqual(code, 0, out)
            self.assertNotIn(TOKEN, out)
            ptr = blob.read_pointer(self.data, "big")
            self.assertEqual(ptr["store"], "cfdrive")
            self.assertEqual(ptr["path"], f"/{socket.gethostname()}/big/{ptr['asset']}")
            self.assertIn(ptr["path"], drive.files)
            self.assertNotIn("repo", ptr)

            code, out = self.hako("show", "--json", "--at", "HEAD")
            big = next(i for i in json.loads(out)["items"] if i["id"] == "big")
            self.assertEqual((big["blob"]["store"], big["blob"]["path"]), ("cfdrive", ptr["path"]))

            code, out = self.hako("restore", "--dry-run", "--latest", "--only", "shell")
            self.assertIn("HX-CF-Drive", out)

            shutil.rmtree(self.home / "big")
            code, out = self.hako("restore", "--latest", "--only", "shell")
            self.assertEqual(code, 0, out)
        self.assertEqual((self.home / "big/sub/b.bin").read_text(), "two")

    def test_restore_without_config_warns_and_keeps_going(self):
        self.init(COLD)
        with Drive() as drive:
            self.configure(drive)
            self.hako("capture")
        (self.home / ".config/hako/cfdrive.json").unlink()
        shutil.rmtree(self.home / "big")

        code, out = self.hako("restore", "--latest", "--only", "shell", "--json")

        self.assertIn("冷存储未配置", out)
        self.assertFalse((self.home / "big").exists())

    def test_moving_a_release_item_to_cold_storage_uploads_again(self):
        self.init(COLD.replace('store = "cfdrive"\n', ""))
        self.fake.tools.add("gh")
        with (
            mock.patch("hako.gh.slug", lambda url: "me/data"),
            mock.patch("hako.gh.upload", lambda repo, path: None),
        ):
            self.hako("capture")
        self.assertEqual(blob.read_pointer(self.data, "big")["store"], "release")
        self.write_files({"hako.toml": COLD})
        with Drive() as drive:
            self.configure(drive)
            code, out = self.hako("capture")
        self.assertEqual(code, 0, out)
        self.assertEqual(blob.read_pointer(self.data, "big")["store"], "cfdrive")


class DoctorCheck(HakoCase):
    def test_skip_when_unconfigured_ok_when_reachable(self):
        self.assertEqual(doctor.check_cfdrive(None)[0], "skip")
        with Drive() as drive:
            path = self.home / ".config/hako/cfdrive.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"base": drive.base, "token": TOKEN}))
            path.chmod(0o600)
            level, detail, _ = doctor.check_cfdrive(None)
        self.assertEqual(level, "ok", detail)
        self.assertNotIn(TOKEN, detail)
        ids = [c[0] for c in doctor.CHECKS]
        self.assertIn("cfdrive", ids)


if __name__ == "__main__":
    unittest.main()
