import json
import unittest

from helpers import HakoCase, head

from hako import manifest, state

SETTINGS = ".config/Code/User/settings.json"

PROJ = """
[[item]]
id = "proj"
module = "shell"
kind = "dir"
src = "proj"
exclude = ["*.log"]
"""


class CaptureRestore(HakoCase):
    def test_capture_edit_restore_displaces_edited_file(self):
        self.put(SETTINGS, '{"a": 1}')
        self.put(".zshrc", "export A=1\n")
        self.init()
        code, out = self.hako("capture")
        self.assertEqual(code, 0, out)
        self.put(SETTINGS, '{"a": 2}')

        code, out = self.hako("restore", "--latest")

        self.assertEqual(code, 0, out)
        self.assertEqual((self.home / SETTINGS).read_text(), '{"a": 1}')
        moved = list((self.home / ".hako-displaced").glob(f"*/{SETTINGS}"))
        self.assertEqual([p.read_text() for p in moved], ['{"a": 2}'])
        self.assertIn("上次用的显卡驱动: nvidia-open-dkms", out)
        self.assertTrue(any("code --install-extension" in str(c) for c in self.fake.calls))
        self.assertIn(["paru", "-S", "--needed", "--noconfirm"], [c[:4] for c in self.fake.calls])

    def test_global_and_item_excludes(self):
        for rel in (
            "proj/a.txt",
            "proj/keep/z.txt",
            "proj/b.log",
            "proj/settings.json.bak",
            "proj/conf.bak-1/x",
            "proj/cache/x",
            "proj/sessions/y",
            "proj/auth.json",
            ".config/kdeglobals",
            ".config/kwinoutputconfig.json",
        ):
            self.put(rel, "x")
        self.init(manifest.DEFAULT_MANIFEST.read_text() + PROJ)

        code, out = self.hako("capture")

        self.assertEqual(code, 0, out)
        data = self.data
        got = sorted(
            p.relative_to(data / "files/proj").as_posix()
            for p in (data / "files/proj").rglob("*")
            if p.is_file()
        )
        self.assertEqual(got, ["a.txt", "keep/z.txt"])
        self.assertTrue((data / "files/kde-look/kdeglobals").is_file())
        self.assertFalse((data / "files/kde-look/kwinoutputconfig.json").exists())

    def test_secret_values_redacted_and_private_keys_dropped(self):
        self.put("proj/key.txt", "OPENAI=sk-" + "a" * 30 + "\n")
        self.put("proj/id_ed25519", "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n")
        self.put("proj/ok.txt", "hello\n")
        self.init(PROJ)

        code, out = self.hako("capture", "--json")

        self.assertEqual(code, 0, out)
        item = next(i for i in json.loads(out)["items"] if i["id"] == "proj")
        self.assertEqual(item["secrets"], ["id_ed25519: private-key"])
        self.assertEqual(item["redacted"], ["key.txt: sk-key"])
        self.assertNotIn("a" * 30, out)
        data = self.data
        self.assertEqual((data / "files/proj/key.txt").read_text(), "OPENAI=HAKO-REDACTED\n")
        self.assertFalse((data / "files/proj/id_ed25519").exists())
        self.assertTrue((data / "files/proj/ok.txt").exists())

    def test_restore_keeps_local_secret_value(self):
        token = "t" * 24
        self.put(SETTINGS, '{\n  "a": 1,\n  "api_key": "' + token + '"\n}\n')
        self.init()
        code, out = self.hako("capture")
        self.assertEqual(code, 0, out)
        self.put(SETTINGS, '{\n  "a": 2,\n  "api_key": "' + token + '"\n}\n')

        code, out = self.hako("restore", "--latest")

        self.assertEqual(code, 0, out)
        got = (self.home / SETTINGS).read_text()
        self.assertIn('"a": 1', got)
        self.assertIn(token, got)
        self.assertNotIn("HAKO-REDACTED", got)

    def test_dry_run_writes_nothing(self):
        self.put("proj/a.txt", "x")
        self.init(PROJ)
        before = head(self.data)

        code, out = self.hako("capture", "--dry-run")

        self.assertEqual(code, 0, out)
        self.assertIn("proj", out)
        self.assertEqual(head(self.data), before)
        self.assertFalse((self.data / "files").exists())

    def test_restore_defaults_to_newest_good_tag(self):
        self.put("proj/a.txt", "v1")
        self.init(PROJ)
        self.hako("capture")
        v1 = head(self.data)
        code, out = self.hako("restore")
        self.assertEqual(code, 2, out)
        self.assertIn("--latest", out)

        # Older plain good/ tags from before the hako/ namespace are ignored
        self.tag("good/20991231-0000-other", head(self.data))
        self.tag("hako/good/20260101-0000-old", v1, date="2026-01-01T00:00:00Z")
        self.put("proj/a.txt", "v2")
        self.hako("capture")
        self.assertNotEqual(head(self.data), v1)

        code, out = self.hako("restore")

        self.assertEqual(code, 0, out)
        self.assertIn(v1[:8], out)
        self.assertEqual((self.home / "proj/a.txt").read_text(), "v1")

    def test_restore_resume_skips_finished_items(self):
        self.put(SETTINGS, "v1")
        self.init()
        self.hako("capture")
        sha = head(self.data)
        self.put(SETTINGS, "v0")
        self.fake.shell_rc = 1

        code, out = self.hako("restore", "--latest", "--only", "vscode")

        self.assertEqual(code, 1, out)
        self.assertEqual((self.home / SETTINGS).read_text(), "v1")
        # vsix has no blob in this snapshot, so it is skipped and counts as done too
        self.assertEqual(state.load_progress(sha), {"item:vscode-user", "item:vsix"})

        self.put(SETTINGS, "edited-after")
        self.fake.shell_rc = 0
        code, out = self.hako("restore", "--latest", "--only", "vscode")

        self.assertEqual(code, 0, out)
        self.assertIn("[跳过] item:vscode-user", out)
        self.assertEqual((self.home / SETTINGS).read_text(), "edited-after")
        self.assertFalse(state.progress_path(sha).exists())


    def test_mitemite_settings_and_progress_round_trip(self):
        cfg, prog = ".config/hx-mitemite", ".local/state/hx-mitemite/progress.json"
        for name in ("hx-mitemite.ini", "update.ini", "mpv.conf", "default-apps.before"):
            self.put(f"{cfg}/{name}", name)
        self.put(prog, '{"schema": 2}')
        self.put(".local/state/hx-mitemite/anime.json", "{}")
        self.init()
        code, out = self.hako("capture")
        self.assertEqual(code, 0, out)
        for rel in (f"{cfg}/hx-mitemite.ini", f"{cfg}/default-apps.before", prog):
            (self.home / rel).unlink()
        self.put(f"{cfg}/hx-mitemite.ini", "edited")

        code, out = self.hako("restore", "--latest", "--only", "apps")

        self.assertEqual(code, 0, out)
        self.assertEqual((self.home / cfg / "hx-mitemite.ini").read_text(), "hx-mitemite.ini")
        self.assertEqual((self.home / prog).read_text(), '{"schema": 2}')
        self.assertFalse((self.home / cfg / "default-apps.before").exists())

class ManifestRejects(unittest.TestCase):
    def test_absolute_and_parent_src_rejected(self):
        for src in ("/etc", "../outside", "a/../../b", "~/.zshrc", ""):
            text = f'[[item]]\nid = "x"\nmodule = "shell"\nkind = "dir"\nsrc = "{src}"\n'
            with self.subTest(src=src), self.assertRaises(manifest.ManifestError):
                manifest.parse(text)


if __name__ == "__main__":
    unittest.main()
