import json
import os
import sys
import unittest
from unittest import mock

from helpers import HakoCase, head

from hako import gh, ime, software, state

PROJ = '[[item]]\nid = "proj"\nmodule = "shell"\nkind = "dir"\nsrc = "proj"\n'
FF = ".config/mozilla/firefox"


class Contract(HakoCase):
    def test_status_json_keys(self):
        self.fake.tools.add("systemctl")
        self.put("proj/a.txt", "x")
        self.init(PROJ)
        self.hako("capture")

        code, out = self.hako("status", "--json")

        self.assertEqual(code, 0, out)
        s = json.loads(out)
        for key in ("data_dir", "remote", "head", "newest_good", "paused", "paused_reason"):
            self.assertIn(key, s)
        self.assertIsNone(s["data_dir"])
        self.assertEqual((s["remote"], s["branch"]), (str(self.remote), "hako"))
        self.assertEqual(sorted(s["head"]), ["date", "sha", "subject"])
        self.assertIsNone(s["newest_good"])
        self.assertIsNone(s["last_auto"])
        self.assertEqual(s["timers"], {"auto": True})
        t = s["tracked"][0]
        self.assertEqual(
            sorted(t), ["captured_at", "good_after", "healthy_boots", "needed_boots", "sha"]
        )
        self.assertEqual(t["needed_boots"], 3)

    def test_history_json_states_and_changed(self):
        self.put("proj/a.txt", "1")
        self.init(PROJ)
        self.hako("capture")
        first = head(self.data)
        shas = []
        for v in ("2", "3", "4"):
            self.put("proj/a.txt", v)
            self.hako("capture")
            shas.append(head(self.data))
        self.tag(f"hako/good/20260101-0000-{shas[0][:8]}", shas[0])
        self.tag(f"hako/suspect/20260102-{shas[1][:8]}", shas[1])
        st = state.load()
        st["health"].pop(first)
        st["health"].pop(shas[0])
        st["health"].pop(shas[1])
        state.save(st)

        code, out = self.hako("history", "--json", "-n", "10", "--refresh")

        self.assertEqual(code, 0, out)
        rows = json.loads(out)
        self.assertEqual([r["sha"] for r in rows[:3]], shas[::-1])
        self.assertEqual([r["state"] for r in rows[:3]], ["candidate", "suspect", "good"])
        self.assertEqual(rows[-1]["state"], "plain")
        self.assertEqual(
            sorted(rows[0]), ["changed", "date", "host", "sha", "state", "subject", "tags"]
        )
        self.assertIn("proj", rows[0]["changed"])
        self.assertEqual(rows[2]["tags"], [f"hako/good/20260101-0000-{shas[0][:8]}"])

    def test_error_is_json_with_code(self):
        self.put("proj/a.txt", "x")
        self.init(PROJ)
        self.hako("capture")
        code, out = self.hako("restore", "--json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["code"], 2)
        code, out = self.hako("ack", "--json")
        self.assertEqual(json.loads(out)["ok"], True)

    def test_restore_dry_run_puts_required_first(self):
        self.put(".config/Code/User/settings.json", "{}")
        self.put(".zshrc", "x")
        self.put(".config/fcitx5/profile", "x")
        self.init()
        self.hako("capture")

        code, out = self.hako("restore", "--latest", "--dry-run", "--json")

        self.assertEqual(code, 0, out)
        r = json.loads(out)
        steps = r["steps"]
        self.assertEqual(sorted(steps[0]), ["action", "id", "module", "required"])
        flags = [s["required"] for s in steps]
        self.assertEqual(flags, sorted(flags, reverse=True))
        ids = [s["id"] for s in steps]
        self.assertEqual(ids[0], "packages:required")
        self.assertLess(ids.index("item:vsix"), ids.index("item:vscode-extensions"))
        self.assertLess(ids.index("ime:wxv-ime"), ids.index("item:fcitx5"))
        self.assertLess(ids.index("item:np-imed-kernel"), ids.index("ime:np-imed-live"))
        self.assertFalse(next(s for s in steps if s["id"] == "item:shell")["required"])
        self.assertEqual(r["sha"], head(self.data))

    def test_vscode_variant_dir_and_cli(self):
        self.put(".config/VSCodium/User/settings.json", '{"v": 1}')
        self.fake.tools = {"pacman", "paru", "codium"}
        self.init()

        code, out = self.hako("capture", "--only", "vscode")

        self.assertEqual(code, 0, out)
        self.assertTrue((self.data / "files/vscode-user/settings.json").is_file())
        self.assertIn("codium --list-extensions --show-versions", self.fake.calls)

    def test_firefox_keeps_settings_never_credentials(self):
        prof = f"{FF}/abcd.default-release"
        for rel in (
            "profiles.ini",
            "installs.ini",
            "abcd.default-release/prefs.js",
            "abcd.default-release/chrome/userChrome.css",
            "abcd.default-release/logins.json",
            "abcd.default-release/key4.db",
            "abcd.default-release/cookies.sqlite",
            "abcd.default-release/places.sqlite",
            "abcd.default-release/storage/default/x",
            "zz.other/prefs.js",
        ):
            self.put(f"{FF}/{rel}", "x")
        self.init()

        code, out = self.hako("capture", "--only", "firefox")

        self.assertEqual(code, 0, out)
        root = self.data / "files/firefox"
        got = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        self.assertEqual(
            got,
            [
                "abcd.default-release/chrome/userChrome.css",
                "abcd.default-release/prefs.js",
                "installs.ini",
                "profiles.ini",
            ],
        )
        (self.home / prof / "prefs.js").unlink()
        self.hako("restore", "--latest", "--only", "firefox")
        self.assertTrue((self.home / prof / "prefs.js").is_file())

    def test_office_keeps_launcher_and_entries_never_prefix(self):
        for rel in (
            ".local/bin/ms-office",
            ".config/ms-office/env",
            ".local/share/applications/ms-office-word.desktop",
            ".local/share/applications/other.desktop",
            ".local/share/wine-office/user.reg",
            ".local/share/wine-office/drive_c/ms-office/office-noshadow.exe",
        ):
            self.put(rel, "x")
        self.init()

        code, out = self.hako("capture", "--only", "office")

        self.assertEqual(code, 0, out)
        root = self.data / "files"
        got = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        self.assertEqual(
            got,
            [
                "office-desktop/ms-office-word.desktop",
                "office-env/env",
                "office-launcher/ms-office",
            ],
        )
        (self.home / ".config/ms-office/env").unlink()
        (self.home / ".local/share/applications/ms-office-word.desktop").unlink()
        self.hako("restore", "--latest", "--only", "office")
        self.assertTrue((self.home / ".config/ms-office/env").is_file())
        self.assertTrue((self.home / ".local/share/applications/ms-office-word.desktop").is_file())


class Small(HakoCase):
    def test_bare_app_repo_uses_gh_owner(self):
        apps = self.tmp / "apps.txt"
        apps.write_text("HX Top HX-Top\nOther a/b\n", encoding="utf-8")
        self.assertEqual(software.read_apps(apps), [("HX Top", "HX-Top"), ("Other", "a/b")])
        with mock.patch("hako.gh.owner", lambda: "me"):
            self.assertEqual(gh.full_repo("HX-Top"), "me/HX-Top")
        self.assertEqual(gh.slug("git@github.com:me/data.git"), "me/data")
        self.assertEqual(gh.slug("https://github.com/me/data"), "me/data")

    def test_np_imed_live_rewritten_after_kernel(self):
        live = self.put(ime.LIVE, "exec dev/np-imed.sh\n")
        self.assertEqual(ime.write_live(self.home, lambda p: p.unlink())[0], "skip")
        self.put(f"{ime.NP_DIR}/np-imed", "bin")
        status, _ = ime.write_live(self.home, lambda p: p.unlink())
        self.assertEqual(status, "ok")
        text = live.read_text()
        self.assertIn('NP_BUILDIN="$HOME/.local/share/np-imed/BuildIn"', text)
        self.assertIn('exec "$HOME/.local/share/np-imed/np-imed.sh" "$@"', text)

    def test_install_timer_replaces_old_units(self):
        self.fake.tools.add("systemctl")
        units = self.home / ".config/systemd/user"
        self.put(".config/systemd/user/hako-health.timer", "x")
        self.put(".config/systemd/user/hako-capture.service", "x")
        self.init()
        code, out = self.hako("install-timer", "--json")
        self.assertEqual(code, 0, out)
        self.assertFalse((units / "hako-health.timer").exists())
        self.assertFalse((units / "hako-capture.service").exists())
        timer = (units / "hako-auto.timer").read_text()
        for line in ("OnBootSec=45min", "OnCalendar=*-*-* 21:00", "Persistent=true"):
            self.assertIn(line, timer)
        venv = self.home / ".local/share/hako/venv"
        self.assertIn(
            f"ExecStart={venv}/bin/python -m hako auto", (units / "hako-auto.service").read_text()
        )

    def test_setup_venv_installs_gitdb_and_writes_wrapper(self):
        with mock.patch.dict(os.environ, {"HAKO_GITDB_SRC": "/src/HX-Git-DB"}):
            code, out = self.hako("setup-venv", "--json")
        self.assertEqual(code, 0, out)
        venv = self.home / ".local/share/hako/venv"
        self.assertIn([sys.executable, "-m", "venv", str(venv)], self.fake.calls)
        self.assertEqual(self.fake.calls[-1][:4], [f"{venv}/bin/python", "-m", "pip", "install"])
        self.assertEqual(self.fake.calls[-1][-1], "/src/HX-Git-DB")
        wrapper = self.home / ".local/bin/hako"
        lines = wrapper.read_text().splitlines()
        self.assertEqual(lines[0], "#!/bin/sh")
        self.assertTrue(lines[1].endswith(f'exec {venv}/bin/python -m hako "$@"'))
        self.assertTrue(os.access(wrapper, os.X_OK))


if __name__ == "__main__":
    unittest.main()
