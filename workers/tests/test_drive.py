import csv
import io
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from load import worker

auth = worker("drive/auth.py", name="drive_auth")
api = auth.api
store = worker("drive/store.py", name="drive_store")
cache = worker("drive/cache.py", name="drive_cache")


class FakeConn:
    def __init__(self, answers):
        self.answers = answers

    def request(self, *a, **kw):
        nxt = self.answers.pop(0)
        if isinstance(nxt, Exception):
            raise nxt

    def getresponse(self):
        return mock.Mock(status=200, read=lambda: b'{"ok": 1}')

    def close(self):
        pass


class RequestJson(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(api.time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def connect_with(self, answers):
        conns = []

        def connect(host, timeout=60):
            conns.append(host)
            return FakeConn(answers)

        return mock.patch.object(api.drive, "connect", connect), conns

    def test_retries_then_succeeds(self):
        patch, conns = self.connect_with([OSError("reset"), OSError("reset"), None])
        with patch:
            self.assertEqual(api.request_json("GET", "h", "/p"), (200, {"ok": 1}))
        self.assertEqual(len(conns), 3)

    def test_gives_up_after_tries(self):
        patch, conns = self.connect_with([OSError("down")] * 5)
        with patch, self.assertRaises(api.AuthError):
            api.request_json("GET", "h", "/p?secret=1", tries=3)
        self.assertEqual(len(conns), 3)


class Renewal(unittest.TestCase):
    def test_401_renews_once_not_per_thread(self):
        fetched = []

        def token_answer(method, host, path, body=None, headers=None, tries=4):
            fetched.append(1)
            return 200, {"access_token": f"t{len(fetched)}", "expires_in": 3600}

        creds = auth.Credentials("1-x.apps", "s", "r")
        with mock.patch.object(auth, "request_json", token_answer):
            stale = creds.token()
            threads = [threading.Thread(target=creds.renew, args=(stale,)) for _ in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(fetched), 2)
        self.assertEqual(creds.token(), "t2")

    def test_api_call_retries_a_401_once(self):
        creds = mock.Mock(token=lambda: "old", renew=mock.Mock(return_value="new"), client_id="")
        answers = [(401, {}), (200, {"id": "x"})]
        with mock.patch.object(api, "request_json", lambda *a, **kw: answers.pop(0)):
            self.assertEqual(api.api_get(creds, "/drive/v3/files/x"), {"id": "x"})
        creds.renew.assert_called_once_with(None)

    def test_refusal_becomes_advice(self):
        creds = mock.Mock(token=lambda: "t", client_id="")
        with mock.patch.object(api, "request_json", lambda *a, **kw: (403, {})), self.assertRaises(api.AuthError):
            api.api_get(creds, "/drive/v3/files/x")


class RateLimit(unittest.TestCase):
    LIMIT = (403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}})

    def setUp(self):
        p = mock.patch.object(api.time, "sleep")
        self.sleep = p.start()
        self.addCleanup(p.stop)
        self.creds = mock.Mock(token=lambda: "t", client_id="")

    def call(self, answers):
        with mock.patch.object(api, "request_json", lambda *a, **kw: answers.pop(0)), mock.patch("sys.stderr"):
            return api.api_get(self.creds, "/drive/v3/files?q=x")

    def test_waits_out_the_limit(self):
        # 484 parallel mountain builds failed on Drive's per-minute quota at once
        self.assertEqual(self.call([self.LIMIT, (429, {}), (200, {"id": "x"})]), {"id": "x"})
        self.assertEqual(self.sleep.call_count, 2)
        self.assertGreater(sum(c.args[0] for c in self.sleep.call_args_list), 5)

    def waited(self):
        return sum(c.args[0] for c in self.sleep.call_args_list)

    def test_waits_half_an_hour_then_gives_up(self):
        # 484 826 a refill died after 35 s while an import held the limit
        with self.assertRaises(api.AuthError) as err:
            self.call([self.LIMIT] * 100)
        self.assertIn("rateLimitExceeded", str(err.exception))
        self.assertAlmostEqual(self.waited(), api.LIMIT_BUDGET, delta=1)
        self.assertLessEqual(max(c.args[0] for c in self.sleep.call_args_list), 1.5 * api.LIMIT_LONGEST)

    def test_a_token_that_ran_out_while_waiting_is_renewed(self):
        # 826 half an hour of waiting may outlast the token
        self.creds.renew = mock.Mock(return_value="t2")
        self.assertEqual(self.call([self.LIMIT, (401, {}), (200, {"id": "x"})]), {"id": "x"})
        self.creds.renew.assert_called_once()

    def test_the_waits_double(self):
        # 826 with no chance in them they are 4, 8, 16 s and on to the longest
        with mock.patch.object(api.random, "uniform", lambda a, b: a), mock.patch("sys.stderr"):
            wait = api.LimitWait()
            while wait.again("x"):
                pass
        waits = [c.args[0] for c in self.sleep.call_args_list]
        self.assertEqual(waits[:7], [4, 8, 16, 32, 64, 128, 256])
        self.assertEqual(set(waits[7:-1]), {api.LIMIT_LONGEST})
        self.assertEqual(sum(waits), api.LIMIT_BUDGET)

    def test_a_refusal_for_good_doesnt_wait(self):
        # 484
        with self.assertRaises(api.AuthError):
            self.call([(403, {"error": {"errors": [{"reason": "forbidden"}]}})])
        self.sleep.assert_not_called()

    def test_a_read_waits_out_an_internal_error(self):
        # 770 one HTTP 500 at the sign-in check ended a French batch before it began
        self.assertEqual(self.call([(500, {}), (503, {}), (200, {"id": "x"})]), {"id": "x"})
        self.assertEqual(self.sleep.call_count, 2)

    def test_a_read_gives_up_on_a_lasting_error(self):
        # 770 the error is still said when it doesn't pass
        with self.assertRaisesRegex(api.AuthError, "HTTP 500"):
            self.call([(500, {})] * (api.ERROR_WAITS + 1))

    def test_a_write_isnt_repeated_after_an_internal_error(self):
        # 770 the write may have gone through, and a second one would double the file
        for method in ("POST", "PATCH", "DELETE"):
            answers = [(500, {}), (200, {})]
            with (
                self.subTest(method),
                mock.patch.object(api, "request_json", lambda *a, answers=answers, **kw: answers.pop(0)),
                self.assertRaises(api.AuthError),
            ):
                api.api_call(self.creds, method, "/drive/v3/files")
            self.assertEqual(len(answers), 1)
        self.sleep.assert_not_called()


class Hints(unittest.TestCase):
    def test_api_not_enabled_names_the_project(self):
        data = {"error": {"errors": [{"reason": "accessNotConfigured"}], "message": "off"}}
        hint = api.api_hint(403, data, mock.Mock(client_id="123456-abc.apps.googleusercontent.com"), "/p")
        self.assertIn("Google Drive API", hint)
        self.assertIn("project=123456", hint)

    def test_scope(self):
        data = {
            "error": {
                "errors": [{"reason": "insufficientPermissions"}],
                "message": "Request had insufficient authentication scopes.",
            }
        }
        self.assertIn(api.SCOPE_WRITE, api.api_hint(403, data, mock.Mock(client_id=""), "/p"))

    def test_reason(self):
        self.assertEqual(api.api_reason({"error": "invalid_grant"}), "invalid_grant")
        self.assertIsNone(api.api_reason({}))
        self.assertEqual(api.project_of("123-x.apps"), "123")
        self.assertEqual(api.project_of("abc-x"), "")

    def test_invalid_grant_says_testing(self):
        self.assertIn("Testing", auth.token_error(400, {"error": "invalid_grant"}, "s"))


class ParseCreds(unittest.TestCase):
    def test_console_json(self):
        got = auth.parse_creds('{"installed": {"client_id": "a", "client_secret": "b"}, "refresh_token": "c"}', "s")
        self.assertEqual((got["client_id"], got["client_secret"], got["refresh_token"]), ("a", "b", "c"))

    def test_lines_keep_separators_in_values(self):
        got = auth.parse_creds("# comment\nclient-id: a\nclient_secret = 'b'\nrefresh_token=1//x=y:z,\n", "s")
        self.assertEqual(got, {"client_id": "a", "client_secret": "b", "refresh_token": "1//x=y:z"})

    def test_bad_line(self):
        with self.assertRaises(auth.AuthError):
            auth.parse_creds("just a token", "s")

    def test_half_a_trio_is_an_error(self):
        with self.assertRaises(auth.AuthError) as err:
            auth.from_env({"DRIVE_CLIENT": "a", "DRIVE_SECRET": "b"})
        self.assertIn("DRIVE_REFRESH", str(err.exception))

    def test_nothing_is_none(self):
        self.assertIsNone(auth.from_env({}))

    def test_whole_trio(self):
        creds = auth.from_env(
            {"GDRIVE_CLIENT_ID": "a", "GDRIVE_CLIENT_SECRET": "b", "GDRIVE_REFRESH_TOKEN": "1//tok3n"}
        )
        self.assertEqual((creds.client_id, creds.refresh_token), ("a", "1//tok3n"))
        self.assertNotIn("tok3n", repr(creds))


class Store(unittest.TestCase):
    def test_known_or_die(self):
        self.assertEqual(store.known_or_die("dem-sonny"), "dem-sonny")
        with self.assertRaises(SystemExit):
            store.known_or_die("dem-sony")

    def test_index_newest_wins(self):
        files = [
            {"id": "old", "name": "a.tif", "size": 1, "raw": {"createdTime": "2026-01-01"}},
            {"id": "new", "name": "a.tif", "size": 2, "raw": {"createdTime": "2026-02-01"}},
            {"id": "b", "name": "b.tif", "size": 3, "raw": {"createdTime": "2026-01-15"}},
        ]
        with (
            mock.patch.object(store, "store_id", lambda c, s: "fid"),
            mock.patch.object(store.folder, "listing", lambda *a, **kw: (files, 0)),
        ):
            idx = store.index(None, "dem-sonny")
        self.assertEqual(idx["a.tif"]["id"], "new")
        self.assertEqual(idx["a.tif"]["dupes"], ["old"])
        self.assertEqual(store.latest(idx, suffix=".tif"), "a.tif")
        self.assertEqual(store.latest(idx, prefix="b"), "b.tif")
        self.assertEqual(store.latest(idx, prefix="z"), "")

    def test_missing_store_is_empty(self):
        with mock.patch.object(store, "store_id", lambda c, s: None):
            self.assertEqual(store.index(None, "dem-sonny"), {})


class Cache(unittest.TestCase):
    ITEMS = [
        {"full_key": "contours-trnavsky-v4-b", "created": "3"},
        {"full_key": "contours-trnavsky-v4-a", "created": "2"},
        {"full_key": "rocks-trnavsky-v2", "created": "1"},
    ]

    def test_exact_first(self):
        self.assertEqual(cache.find(self.ITEMS, "contours-trnavsky-v4-a", ["contours-"]), (self.ITEMS[1], True))

    def test_prefix_takes_the_newest(self):
        self.assertEqual(
            cache.find(self.ITEMS, "contours-trnavsky-v4-c", ["contours-trnavsky-v4-"]), (self.ITEMS[0], False)
        )

    def test_miss(self):
        self.assertEqual(cache.find(self.ITEMS, "terrain-x", ["terrain-"]), (None, False))

    def test_names(self):
        self.assertEqual(cache.safe("contours-trnavský/v4"), "contours-trnavsk__v4")
        self.assertEqual(cache.entry_key("k.tar.zst"), "k")
        self.assertEqual(cache.entry_key("k.tar.gz"), "k")
        self.assertIsNone(cache.entry_key("notes.txt"))
        self.assertTrue(cache.is_layer("rocks-x"))
        self.assertFalse(cache.is_layer("dem-x"))


class Listing(unittest.TestCase):
    def entry(self, key, size, md5="", created="2026-11-07T10:00:00"):
        return {
            "id": key,
            "name": key + ".tar.zst",
            "key": key,
            "full_key": key,
            "size": size,
            "md5": md5,
            "created": created,
        }

    def test_kinds_name_the_pipelines(self):
        # 485
        self.assertEqual(cache.kind_of("pbf-mountain-v3-tatry-x-2026-11-07")[0], "pbf-mountain-")
        self.assertEqual(cache.kind_of("pbf-v6-zilinsky---t0-2026-11-06")[0], "pbf-")
        self.assertIn("Build world", cache.kind_of("world-src-v1-full-abc-2026-W45")[2])
        # 486 height tiles are one retired kind now
        self.assertEqual(cache.kind_of("demtiles-v3-r1-b")[0], "demtiles-")
        self.assertEqual(cache.kind_of("mystery-v1"), ("mystery-", "Unknown", "?"))

    def test_kept_follows_the_prune(self):
        # 485
        self.assertEqual(cache.kept("planetiler-latest-", 30, 180), "build day + 1")
        self.assertEqual(cache.kept("pbf-", 30, 180), "build day + 1")
        self.assertEqual(cache.kept("wiki-", 30, 180), "newest only, ≤ 30 days")
        self.assertEqual(cache.kept("terrain-", 30, 180), "180 days")
        self.assertEqual(cache.kept("assets-", 30, 180), "30 days")

    def test_copies_by_content_same_size_by_size(self):
        # 485 the jar is saved again each day: two copies of one file
        rows = cache.kinds(
            [
                self.entry("planetiler-latest-2026-11-07", 88, "a"),
                self.entry("planetiler-latest-2026-11-06", 88, "a"),
                self.entry("planetiler-latest-2026-11-05", 88, "a"),
                self.entry("pbf-v6-a-2026-11-07", 60, "b"),
                self.entry("pbf-v6-b-2026-11-07", 60, "c"),
                self.entry("pbf-v6-c-2026-11-07", 30, "d"),
            ]
        )
        jar, pbf = rows
        self.assertEqual((jar["count"], jar["total"], jar["copies"], jar["wasted"]), (3, 264, 2, 176))
        self.assertEqual((pbf["same_size"], pbf["copies"], pbf["median"]), (2, 0, 60))

    def test_list_writes_summary_and_csv(self):
        # 485
        items = [
            self.entry("terrain-v8-x", 2_000_000_000, "t"),
            self.entry("wiki-v3-kosicky___text-41188747921", 3_000_000, "w"),
        ]
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        summary, table = os.path.join(tmp, "summary.md"), os.path.join(tmp, "list.csv")
        args = mock.Mock(summary=summary, csv=table, keep_days=30, keep_days_layers=180)
        with (
            mock.patch.object(cache, "creds_or_die", lambda what: None),
            mock.patch.object(cache, "entries", lambda creds: items),
            mock.patch("sys.stdout", new_callable=io.StringIO),
        ):
            self.assertEqual(cache.do_list(args), 0)
        with open(summary) as f:
            text = f.read()
        self.assertIn("2 entries, 2.00 GB", text)
        self.assertIn("| `terrain-` | Finished hillshading and 3D terrain |", text)
        with open(table) as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["kind"] for r in rows], ["terrain-", "wiki-"])
        self.assertEqual(rows[0]["md5"], "t")


class CacheFolder(unittest.TestCase):
    NEW = "1GAfd2zr6g41sTAxtkIqgodD1Exs1ZvIz"

    def test_builds_and_maintenance_use_the_new_folder(self):
        # 692 restore, list and prune read the folder entries() lists, save uploads into it
        self.assertEqual(cache.FOLDER_ID, self.NEW)
        listing = mock.Mock(return_value=([], 0))
        with mock.patch.object(cache.folder, "listing", listing):
            self.assertEqual(cache.entries(object()), [])
        self.assertEqual(listing.call_args.args[1], self.NEW)

    def test_save_uploads_into_the_new_folder(self):
        # 692 a save goes to the new folder, a key already there isn't uploaded twice
        upload = mock.Mock()
        args = mock.Mock(key="wiki-praha-1", path=tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, args.path)
        with (
            mock.patch.object(cache, "creds_or_die", return_value=object()),
            mock.patch.object(cache.auth, "can_write", return_value=True),
            mock.patch.object(cache, "entries", return_value=[]),
            mock.patch.object(cache, "pack", lambda path, tmp: open(tmp, "wb").close()),
            mock.patch.object(cache.folder, "upload", upload),
            mock.patch("sys.stdout", new_callable=io.StringIO),
        ):
            cache.do_save(args)
        self.assertEqual(upload.call_args.args[3], self.NEW)


if __name__ == "__main__":
    unittest.main()
