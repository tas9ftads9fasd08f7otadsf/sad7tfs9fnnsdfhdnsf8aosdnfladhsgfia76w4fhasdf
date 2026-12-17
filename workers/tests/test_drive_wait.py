import io
import os
import tempfile
import unittest
from unittest import mock

from load import worker

raw = worker("drive/raw.py", name="drive_raw")

ROOT = "1ijMMNA52eyZlNzbYgDyntKF3f2ReQama"
FILES = [("a.tif", "https://s.test/a.tif"), ("b.tif", "https://s.test/b.tif"), ("c.tif", "https://s.test/c.tif")]


class Wait(unittest.TestCase):
    """What a run does when the Drive accounts can take little or nothing more today."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.batch = os.path.join(self.dir.name, "batch.tsv")
        self.output = os.path.join(self.dir.name, "out.txt")
        self.free = None

    def run_main(self, src, argv, extra=()):
        def measure(creds, now=None):
            return raw.accounts.Account(creds, "owner@example.com", 0, self.free)

        patches = [
            mock.patch.object(raw, "SOURCES", (src,)),
            mock.patch.object(raw.auth, "from_env", return_value=object()),
            mock.patch.object(raw.accounts, "measure", measure),
            mock.patch.object(raw.folder, "ensure_path", return_value="F"),
            mock.patch.object(raw.folder, "listing", return_value=([], [])),
            mock.patch.object(raw, "remote_size", return_value=4),
            mock.patch("sys.stdout", io.StringIO()),
            *extra,
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        code = raw.main([*argv, f"--root={ROOT}", f"--batch-file={self.batch}", f"--output={self.output}"])
        with open(self.output) as f:
            return code, f.read().splitlines()

    def copied(self, **kw):
        return raw.Source("t", "T", "Tland", ("P",), lambda: FILES, 4, 12, "n", **kw)

    def test_outputs_say_wait(self):
        # 720 a wait is a line of its own, and only when there is one
        self.assertEqual(raw.outputs(0, 3, wait=True), ["count=0", "left=3", "more=true", "wait=true"])
        self.assertNotIn("wait=true", raw.outputs(0, 3))

    def test_no_room_waits(self):
        # 720 when no account can take even one file the run copies nothing and the chain waits
        self.free = 3
        code, out = self.run_main(self.copied(stream_bytes=100), ["--next", "--source=t"])
        self.assertEqual((code, out), (0, ["count=0", "left=3", "more=true", "wait=true"]))

    def test_the_batch_fits_the_room(self):
        # 720 a batch is cut to what the accounts can still take today, not the source's budget
        self.free = 9
        _, out = self.run_main(self.copied(stream_bytes=100), ["--next", "--source=t"])
        self.assertEqual(out, ["count=2", "left=3", "more=true"])

    def test_a_cell_waits_for_room_for_the_largest(self):
        # 720 a grid cell, hours to build, starts only when an account could take the largest cell
        grid = self.copied(build=lambda *a: "")
        self.free = 3
        _, out = self.run_main(grid, ["--next", "--source=t"])
        self.assertEqual(out, ["count=0", "left=3", "more=true", "wait=true"])

    def test_a_runner_past_the_last_cell_does_not_wait(self):
        # 720 a runner with no cell of its own has nothing to wait for
        grid = self.copied(build=lambda *a: "")
        _, out = self.run_main(grid, ["--next", "--source=t", "--shard=5", "--shards=6"])
        self.assertNotIn("wait=true", out)

    def test_copy_stops_on_full_accounts_and_waits(self):
        # 720 a file every account refuses stays off Drive, the run passes and the chain waits
        with open(self.batch, "w") as f:
            f.write("a.tif\thttps://s.test/a.tif\t3\n")

        def fetch(url, path, size):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"abc")

        def upload(creds, path, name, parent, description=""):
            raise raw.folder.AccountFull("userRateLimitExceeded")

        extra = [mock.patch.object(raw, "fetch", fetch), mock.patch.object(raw.folder, "upload", upload)]
        argv = ["--copy", "--source=t", f"--out={self.dir.name}/dl"]
        code, out = self.run_main(self.copied(), argv, extra)
        self.assertEqual((code, out), (0, ["wait=true"]))

    def test_streams_on_full_accounts_wait(self):
        # 720 a streamed file every account refuses is a wait, not a failure
        with open(self.batch, "w") as f:
            f.write("a.tif\thttps://s.test/a.tif\t3\n")

        def stream(pool, src, fid, item):
            raise raw.folder.AccountFull("dailyLimitExceeded")

        code, out = self.run_main(
            self.copied(stream_bytes=100), ["--copy", "--source=t"], [mock.patch.object(raw, "stream", stream)]
        )
        self.assertEqual((code, out), (0, ["wait=true"]))


class Workflow(unittest.TestCase):
    def test_the_chain_waits_instead_of_failing(self):
        # 720 a wait goes to its own step, never to the next batch at once or to a retry
        path = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "lidar-aerial-drive.yml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("wait: ${{ steps.next.outputs.wait || steps.copy.outputs.wait }}", text)
        self.assertIn("needs.copy.outputs.wait != 'true'", text)
        self.assertIn("needs.copy.outputs.wait == 'true'", text)
        self.assertIn('--output="$GITHUB_OUTPUT"', text.split("Copy the batch to Drive")[1].split("Summary")[0])
        for name in ("DRIVE_REFRESH_2", "DRIVE_REFRESH_3"):
            self.assertIn(f"{name}: ${{{{ secrets.{name} }}}}", text)


if __name__ == "__main__":
    unittest.main()
