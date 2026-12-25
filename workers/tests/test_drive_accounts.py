import datetime
import unittest
import urllib.parse
from unittest import mock

from load import worker

accounts = worker("drive/accounts.py", name="drive_accounts")
AuthError = accounts.auth.AuthError
FULL = accounts.folder.AccountFull
GB = 1_000_000_000
NOW = datetime.datetime(2026, 12, 17, 12, 0, tzinfo=datetime.timezone.utc)
ENV = {"DRIVE_CLIENT": "client", "DRIVE_SECRET": "secret", "DRIVE_REFRESH": "first"}


def account(name, uploaded=0, free=None):
    return accounts.Account(name, f"{name}@example.com", uploaded, free)


def pool(*accs):
    return accounts.Pool(accs, log=lambda m: None)


class FromEnv(unittest.TestCase):
    def test_no_sign_in(self):
        # 720 no sign-in is no account, so the caller names the missing secrets
        self.assertEqual(accounts.from_env({}), [])

    def test_the_usual_sign_in_alone(self):
        # 720 without DRIVE_REFRESH_2 the one account uploads as before
        found = accounts.from_env(ENV)
        self.assertEqual([c.refresh_token for c in found], ["first"])

    def test_more_accounts_share_the_client(self):
        # 720 DRIVE_REFRESH_2 and _3 sign in through the same OAuth client, in that order
        found = accounts.from_env({**ENV, "DRIVE_REFRESH_3": "third", "DRIVE_REFRESH_2": "second"})
        self.assertEqual([c.refresh_token for c in found], ["first", "second", "third"])
        self.assertEqual({c.client_id for c in found}, {"client"})
        self.assertEqual(found[1].source, "secret DRIVE_REFRESH_2")

    def test_a_refused_extra_account_is_left_out(self):
        # 792 an extra account's expired token warns and the others upload; the main one's still stops
        env = {**ENV, "DRIVE_REFRESH_2": "dead", "DRIVE_REFRESH_3": "third"}
        logs = []

        def measure(creds, now):
            if creds.refresh_token == "dead":
                raise AuthError("Drive refused the refresh token from secret DRIVE_REFRESH_2.")
            return account(creds.refresh_token)

        got = accounts.pool_from_env(logs.append, env, NOW, measure)
        self.assertEqual([a.creds for a in got.accounts], ["first", "third"])
        self.assertEqual(len([m for m in logs if m.startswith("::warning::secret DRIVE_REFRESH_2 is left out")]), 1)
        with self.assertRaisesRegex(AuthError, "refused"):
            accounts.pool_from_env(logs.append, {**env, "DRIVE_REFRESH": "dead"}, NOW, measure)

    def test_a_blank_extra_secret_is_no_account(self):
        # 720 an empty secret, as GitHub passes one that isn't set, adds nobody
        self.assertEqual(len(accounts.from_env({**ENV, "DRIVE_REFRESH_2": " "})), 1)


class Measure(unittest.TestCase):
    def test_uploads_of_the_last_day_over_every_page(self):
        # 720 the day's uploads are the sizes of the files the account made in the last 24 hours
        # 728 run 50073298163 saw 64 GB of ~700: files in a shared drive count by their uploader
        asked = []
        pages = [
            {
                "files": [{"size": "5", "ownedByMe": True}, {"size": "7", "lastModifyingUser": {"me": True}}],
                "nextPageToken": "p2",
            },
            {"files": [{"ownedByMe": True}, {"size": "3", "ownedByMe": True}, {"size": "100", "ownedByMe": False}]},
        ]

        def api_get(creds, path):
            asked.append(urllib.parse.unquote(path))
            return pages.pop(0)

        with mock.patch.object(accounts.auth, "api_get", api_get):
            self.assertEqual(accounts.uploaded_since("c", NOW - accounts.DAY), 15)
        self.assertIn("createdTime > '2026-12-16T12:00:00'", asked[0])
        self.assertIn("corpora=allDrives", asked[0])
        self.assertIn("pageToken=p2", asked[1])

    def test_measure(self):
        # 720 an account is known by its address, its day's uploads and its free space
        def api_get(creds, path):
            if path.startswith("/drive/v3/about"):
                return {"user": {"emailAddress": "a@example.com"}, "storageQuota": {"limit": "100", "usage": "40"}}
            return {"files": [{"size": "9", "ownedByMe": True}]}

        with mock.patch.object(accounts.auth, "api_get", api_get):
            got = accounts.measure("c", NOW)
        self.assertEqual((got.email, got.uploaded, got.free), ("a@example.com", 9, 60))

    def test_free_bytes(self):
        # 720 free space is the limit less the usage; no limit is None
        self.assertEqual(accounts.free_bytes({"limit": "100", "usage": "30"}), 70)
        self.assertEqual(accounts.free_bytes({"limit": "100"}), 100)
        self.assertIsNone(accounts.free_bytes({"usage": "5"}))


class Room(unittest.TestCase):
    def test_the_day_less_a_margin(self):
        # 720 an account takes the daily limit less the margin and what it sent in 24 hours
        self.assertEqual(account("a", uploaded=100 * GB).room(), accounts.DAILY - accounts.MARGIN - 100 * GB)

    def test_free_space_bounds_it(self):
        # 720 an account with less free space than day left takes only its free space
        self.assertEqual(account("a", free=5 * GB).room(), 5 * GB)

    def test_never_below_nothing(self):
        # 720 an account past its limit, or marked full, has no room
        self.assertEqual(account("a", uploaded=accounts.DAILY).room(), 0)
        full = account("a")
        full.full = True
        self.assertEqual(full.room(), 0)


class Pool(unittest.TestCase):
    def test_first_account_with_room(self):
        # 720 a file goes to the first account with room for it, the next when the first is short
        p = pool(account("a", free=10 * GB), account("b"))
        self.assertEqual(p.take(8 * GB).email, "a@example.com")
        self.assertEqual(p.take(8 * GB).email, "b@example.com")

    def test_no_room_anywhere(self):
        # 720 a file no account can take gets none
        self.assertIsNone(pool(account("a", free=GB)).take(2 * GB))

    def test_the_second_account_takes_a_refused_upload(self):
        # 720 run 50009744629 lost four built cells to userRateLimitExceeded; the next account takes them
        sent = []

        def send(creds):
            sent.append(creds)
            if creds == "a":
                raise FULL("userRateLimitExceeded")
            return "id"

        p = pool(account("a"), account("b"))
        self.assertEqual(p.upload(GB, send), "id")
        self.assertEqual(sent, ["a", "b"])
        self.assertTrue(p.accounts[0].full)
        self.assertEqual(p.take(GB).email, "b@example.com")

    def test_every_account_full(self):
        # 720 when every account is full the upload ends as a full account, for the chain to wait
        def send(creds):
            raise FULL("dailyLimitExceeded")

        with self.assertRaises(FULL):
            pool(account("a"), account("b")).upload(GB, send)

    def test_another_failure_gives_the_room_back(self):
        # 720 an upload failing otherwise frees what it held and is not tried elsewhere
        def send(creds):
            raise RuntimeError("source broke off")

        p = pool(account("a", free=2 * GB))
        with self.assertRaises(RuntimeError):
            p.upload(2 * GB, send)
        self.assertEqual(p.room(), 2 * GB)

    def test_delete_by_the_owner(self):
        # 720 only a file's owner may delete it, so each account is tried in turn
        def api_delete(creds, fid):
            if creds == "a":
                raise AuthError("HTTP 403")
            return {}

        with mock.patch.object(accounts.auth, "api_delete", api_delete):
            self.assertEqual(pool(account("a"), account("b")).delete("F"), {})

    def test_delete_nobody_may(self):
        # 720 a file no account may delete is an error, not a silent skip
        with (
            mock.patch.object(accounts.auth, "api_delete", mock.Mock(side_effect=AuthError("HTTP 403"))),
            self.assertRaises(AuthError),
        ):
            pool(account("a")).delete("F")

    @mock.patch.dict("os.environ", {"GITHUB_ACTIONS": ""})
    def test_report(self):
        # 720, 796 the log says per account what it sent today and what it may still take
        lines = pool(account("a", uploaded=20 * GB, free=50 * GB)).report()
        self.assertEqual(lines, ["a@example.com: 20 GB uploaded in 24 h, 50 GB free, room 50 GB"])


if __name__ == "__main__":
    unittest.main()
