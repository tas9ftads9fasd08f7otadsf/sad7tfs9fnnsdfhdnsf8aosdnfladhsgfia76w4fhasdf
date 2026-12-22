import io
import os
import tempfile
import unittest
from unittest import mock

from load import worker

raw = worker("drive/raw.py", name="drive_raw")

ROOT = "1ijMMNA52eyZlNzbYgDyntKF3f2ReQama"
WORKFLOW = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "lidar-aerial-drive.yml")


class Runners(unittest.TestCase):
    """Aerial photos streamed by several runners, each with its own files and share of the day."""

    def setUp(self):
        self.free = None

    def next_on(self, shard, shards, files=6, done=(), max_files=500, during=()):
        """`--next` of one streaming runner: its batch's names and its key=value lines."""
        names = [(f"s{i}.zip", f"https://s.test/s{i}.zip") for i in range(1, files + 1)]
        src = raw.Source("a", "A", "Aland", ("P",), lambda: names, 4, 24, "n", kind="aerial", stream_bytes=100)
        listing = [
            {"id": n, "name": n, "path": n, "size": 4, "raw": {"createdTime": f"2026-12-22T{at}:00.000Z"}}
            for names, at in ((done, "14:59"), (during, "15:32"))
            for n in names
        ]

        def measure(creds, now=None):
            return raw.accounts.Account(creds, "owner@example.com", 0, self.free)

        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(raw, "SOURCES", (src,)),
            mock.patch.object(raw.auth, "from_env", return_value=object()),
            mock.patch.object(raw.accounts, "measure", measure),
            mock.patch.object(raw.folder, "ensure_path", return_value="F"),
            mock.patch.object(raw.folder, "listing", return_value=(listing, [])),
            mock.patch.object(raw, "remote_size", return_value=4),
            mock.patch("sys.stdout", io.StringIO()),
        ):
            batch, out = os.path.join(d, "b.tsv"), os.path.join(d, "o.txt")
            raw.main(
                [
                    "--next",
                    "--source=a",
                    f"--aerial-root={ROOT}",
                    f"--batch-file={batch}",
                    f"--output={out}",
                    f"--shard={shard}",
                    f"--shards={shards}",
                    f"--max-files={max_files}",
                    "--since=2026-12-22T15:00:00Z",
                ]
            )
            with open(batch) as f, open(out) as g:
                return [line.split("\t")[0] for line in f.read().splitlines()], g.read().splitlines()

    def test_runners_split_the_files(self):
        # 732 each streaming runner takes its own files, and together they take every one
        got = [self.next_on(i, 3)[0] for i in range(3)]
        self.assertEqual(got, [["s1.zip", "s4.zip"], ["s2.zip", "s5.zip"], ["s3.zip", "s6.zip"]])

    def test_a_file_done_meanwhile_shifts_nobody(self):
        # 772 runners that start later keep their own files, less what is on Drive by then
        got = [self.next_on(i, 3, during=["s1.zip"])[0] for i in range(3)]
        self.assertEqual(got, [["s4.zip"], ["s2.zip", "s5.zip"], ["s3.zip", "s6.zip"]])

    def test_each_runner_takes_max_files(self):
        # 732 --max-files is per runner, so more runners copy more in a run
        got = [self.next_on(i, 2, max_files=2)[0] for i in range(2)]
        self.assertEqual(got, [["s1.zip", "s3.zip"], ["s2.zip", "s4.zip"]])

    def test_runners_share_the_room(self):
        # 732 two runners each take half of what the accounts can still take today
        self.free = 16
        self.assertEqual(self.next_on(0, 2)[0], ["s1.zip", "s3.zip"])

    def test_room_for_less_than_a_file_waits(self):
        # 732 a runner whose share of the room is under one file copies nothing and the chain waits
        self.free = 7
        self.assertEqual(self.next_on(1, 2), ([], ["count=0", "left=6", "more=true", "wait=true"]))

    def test_the_chain_goes_on_until_drive_has_all(self):
        # 732 a runner can't know what the others' byte cut left, so the chain ends only on none left
        self.assertEqual(self.next_on(0, 2)[1], ["count=3", "left=6", "more=true"])
        done = [f"s{i}.zip" for i in range(1, 7)]
        self.assertEqual(self.next_on(1, 2, done=done), ([], ["count=0", "left=0", "more=false"]))

    def test_a_runner_past_the_last_file(self):
        # 732 more runners than files: the spare one copies nothing and doesn't wait
        self.assertEqual(self.next_on(3, 4, files=2), ([], ["count=0", "left=2", "more=true"]))

    def test_one_runner_as_before(self):
        # 732 one runner still ends the chain when its batch covers all that's left
        self.assertEqual(self.next_on(0, 1)[1], ["count=6", "left=6", "more=false"])


class Streams(unittest.TestCase):
    """How many files a runner streams at once."""

    def test_czech_aerial_streams_many(self):
        # 732 ČÚZK serves a connection at ~0.5 MB/s, so 4 streams took a week for Czechia
        src = raw.source_or_die("czechia-aerial")
        self.assertEqual(src.streams, 16)
        self.assertEqual(raw.source_or_die("austria-aerial").streams, 4)

    def test_czech_aerial_runs_are_short(self):
        # 732 a run of ~100 sheets, not 500, so a slow source never nears the job's time limit
        self.assertEqual(raw.source_or_die("czechia-aerial").stream_bytes, 6_000_000_000)

    def test_sizes_are_asked_only_up_to_the_batch(self):
        # 732 a HEAD to ČÚZK takes seconds, so 500 of them for a 100-sheet batch wasted minutes
        names = [f"s{i}.zip" for i in range(200)]
        urls = {n: "u/" + n for n in names}
        asked = []

        def size_of(url):
            asked.append(url)
            return 10

        with mock.patch.object(raw, "remote_size", size_of):
            got = raw.sized(names, urls, 50)
        self.assertEqual(len(asked), raw.JOBS * 4)
        self.assertEqual(got[0], ("s0.zip", "u/s0.zip", 10))
        with mock.patch.object(raw, "remote_size", size_of):
            self.assertEqual(len(raw.sized(names, urls, 10**9)), 200)
        self.assertEqual(raw.sized([], {}, 5), [])

    def test_copy_streams_the_sources_count(self):
        # 732 the copy opens as many streams as the source asks for
        src = raw.Source("a", "A", "Aland", ("P",), list, 4, 24, "n", kind="aerial", stream_bytes=100, streams=9)
        seen = []

        class Pool(raw.ThreadPoolExecutor):
            def __init__(self, n):
                seen.append(n)
                super().__init__(n)

        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(raw, "SOURCES", (src,)),
            mock.patch.object(raw, "ThreadPoolExecutor", Pool),
            mock.patch.object(raw, "pool_or_die", return_value=mock.Mock(accounts=[mock.Mock(creds="C")])),
            mock.patch.object(raw, "target", return_value="F"),
            mock.patch.object(raw, "checked", return_value=0),
            mock.patch("sys.stdout", io.StringIO()),
        ):
            batch = os.path.join(d, "b.tsv")
            open(batch, "w").close()
            raw.main(["--copy", "--source=a", f"--aerial-root={ROOT}", f"--batch-file={batch}"])
        self.assertEqual(seen, [9])

    def test_workflow_splits_aerial_photos(self):
        # 732 the workflow gives aerial photos as many runners as `parallel` says, like a grid
        with open(WORKFLOW, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("endsWith(inputs.source, '(aerial)')", text)


if __name__ == "__main__":
    unittest.main()
