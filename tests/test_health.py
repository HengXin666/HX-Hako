import unittest
from datetime import datetime, timedelta

from helpers import HakoCase

from hako import gitstore, health, state

PROJ = '[[item]]\nid = "proj"\nmodule = "shell"\nkind = "dir"\nsrc = "proj"\n'


def probes(boot, prev=(None, None), session=True, uptime=1000.0):
    return health.Probes(
        boot_id=lambda: boot,
        uptime=lambda: uptime,
        prev_boot=lambda: prev,
        session_ok=lambda up: session,
    )


class Health(HakoCase):
    def captured(self) -> tuple[str, datetime]:
        self.put("proj/a.txt", "x")
        self.init(PROJ)
        code, out = self.hako("capture")
        self.assertEqual(code, 0, out)
        sha = gitstore.head(self.data)
        return sha, datetime.fromisoformat(state.load()["health"][sha]["captured_at"])

    def boots(self, n: int, start: datetime) -> None:
        for i in range(n):
            now = start + timedelta(hours=i + 1)
            health.run(self.cfg(), probes(f"boot{i}", prev=(f"prev{i}", True)), now)

    def test_three_healthy_boots_after_24h_tags_good(self):
        sha, cap = self.captured()
        self.boots(3, cap + timedelta(hours=24))

        data = self.data
        good = gitstore.tags(data, "hako/good/")
        self.assertEqual(len(good), 1)
        self.assertEqual(gitstore.rev_commit(data, good[0]), sha)
        self.assertNotIn(sha, state.load()["health"])

    def test_two_boots_no_tag(self):
        _, cap = self.captured()
        self.boots(2, cap + timedelta(hours=24))
        self.assertEqual(gitstore.tags(self.data, "hako/good/"), [])

    def test_three_boots_within_24h_no_tag(self):
        _, cap = self.captured()
        self.boots(3, cap + timedelta(minutes=30))
        self.assertEqual(gitstore.tags(self.data, "hako/good/"), [])

    def test_same_boot_counted_once(self):
        sha, cap = self.captured()
        for h in range(3):
            health.run(self.cfg(), probes("same", prev=("p", True)), cap + timedelta(hours=25 + h))
        self.assertEqual(gitstore.tags(self.data, "hako/good/"), [])
        self.assertEqual(state.load()["health"][sha]["healthy_boots"], ["same"])

    def test_unclean_prev_boot_suspects_and_pauses(self):
        sha, cap = self.captured()

        health.run(self.cfg(), probes("bootb", prev=(self.boot, False)), cap + timedelta(hours=1))

        data = self.data
        suspect = gitstore.tags(data, "hako/suspect/")
        self.assertEqual(len(suspect), 1)
        self.assertEqual(gitstore.rev_commit(data, suspect[0]), sha)
        self.put("proj/a.txt", "y")
        code, out = self.hako("capture")
        self.assertEqual(code, 3)
        self.assertIn("hako ack", out)
        code, out = self.hako("status")
        self.assertIn("已暂停", out)

        self.assertEqual(self.hako("ack")[0], 0)
        code, out = self.hako("capture")
        self.assertEqual(code, 0, out)
        self.assertNotEqual(gitstore.head(self.data), sha)


if __name__ == "__main__":
    unittest.main()
