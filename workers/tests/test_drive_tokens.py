import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from load import worker

tokens = worker("drive/tokens.py", name="drive_tokens")
accounts = worker("drive/accounts.py", name="drive_accounts")
AuthError = tokens.auth.AuthError
ENV = {"DRIVE_CLIENT": "client", "DRIVE_SECRET": "secret", "DRIVE_REFRESH": "first"}


class Seal(unittest.TestCase):
    def test_round_trip(self):
        # 722 a sealed token comes back whole with the same key
        sealed = tokens.seal("1//refresh-token", "secret")
        self.assertNotIn("refresh-token", sealed)
        self.assertEqual(tokens.unseal(sealed, "secret"), "1//refresh-token")

    def test_salted(self):
        # 722 the same token sealed twice reads differently, so copies can't be matched
        self.assertNotEqual(tokens.seal("t", "k"), tokens.seal("t", "k"))

    def test_wrong_key(self):
        # 722 another client secret can't open a token, and says so instead of returning noise
        with self.assertRaises(AuthError):
            tokens.unseal(tokens.seal("t", "k"), "other")


class Drive:
    """The main account's Drive: one folder of stored tokens."""

    def __init__(self, files=None, folder=None):
        self.files, self.folder, self.deleted, self.uploaded = dict(files or {}), folder, [], []

    def patches(self):
        def ensure_folder(creds, parent, name):
            self.folder = self.folder or "TOK"
            return self.folder

        def upload(creds, path, name, parent, description=""):
            with open(path) as f:
                self.uploaded.append((name, parent, json.load(f)))
            return "new"

        def api_get(creds, path):
            fid = path.split("/files/")[1].split("?")[0]
            return self.files[fid]

        return [
            mock.patch.object(tokens.folder, "ensure_folder", ensure_folder),
            mock.patch.object(tokens.folder, "find_folder", lambda c, p, n: self.folder),
            mock.patch.object(tokens.folder, "files_named", lambda c, p, n: [{"id": n}] if n in self.files else []),
            mock.patch.object(tokens.folder, "upload", upload),
            mock.patch.object(tokens.auth, "api_delete", lambda c, fid: self.deleted.append(fid)),
            mock.patch.object(tokens.auth, "api_get", api_get),
        ]

    def __enter__(self):
        self._p = self.patches()
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self._p:
            p.stop()


class Store(unittest.TestCase):
    def test_put_replaces_the_one_before(self):
        # 722 a new sign-in of an account replaces its old token, sealed, in the private folder
        with Drive(files={"DRIVE_REFRESH_2": {}}) as drive:
            tokens.put("main", "DRIVE_REFRESH_2", "tok", "secret", "b@example.com")
        self.assertEqual(drive.deleted, ["DRIVE_REFRESH_2"])
        name, parent, body = drive.uploaded[0]
        self.assertEqual((name, parent, body["account"]), ("DRIVE_REFRESH_2", "TOK", "b@example.com"))
        self.assertEqual(tokens.unseal(body["sealed"], "secret"), "tok")
        self.assertNotIn("tok", json.dumps({k: v for k, v in body.items() if k != "sealed"}))

    def test_put_only_extra_slots(self):
        # 722 the main account's own token is never written here
        with Drive(), self.assertRaises(AuthError):
            tokens.put("main", "DRIVE_REFRESH", "tok", "secret")

    def test_stored(self):
        # 722 kept tokens come back by slot; one sealed with another key is left out with a warning
        files = {
            "DRIVE_REFRESH_2": {"sealed": tokens.seal("two", "secret")},
            "DRIVE_REFRESH_3": {"sealed": tokens.seal("three", "old")},
        }
        said = []
        with Drive(files=files, folder="TOK"):
            self.assertEqual(tokens.stored("main", "secret", said.append), {"DRIVE_REFRESH_2": "two"})
        self.assertIn("DRIVE_REFRESH_3", said[0])

    def test_no_folder_no_tokens(self):
        # 722 a main account that never kept a token has none, without making a folder
        with Drive() as drive:
            self.assertEqual(tokens.stored("main", "secret"), {})
        self.assertIsNone(drive.folder)

    def test_key_from_env(self):
        # 722 the key is the client secret; without one nothing is read
        self.assertEqual(tokens.key_from_env(ENV), "secret")
        self.assertEqual(tokens.key_from_env({}), "")

    def test_mark_holds_no_token(self):
        # 795 the main account's sign-in leaves only a dated note, replacing the one before
        with Drive(files={"DRIVE_REFRESH": {}}) as drive:
            tokens.mark("fresh", "DRIVE_REFRESH", "a@example.com")
        self.assertEqual(drive.deleted, ["DRIVE_REFRESH"])
        self.assertEqual(
            drive.uploaded, [("DRIVE_REFRESH", "TOK", {"slot": "DRIVE_REFRESH", "account": "a@example.com"})]
        )
        with Drive(), self.assertRaises(AuthError):
            tokens.mark("fresh", "DRIVE_REFRESH_2")

    def test_signed_in(self):
        # 795 each kept or marked sign-in dates itself by its file's creation
        made = {"DRIVE_REFRESH": "2026-12-20T08:00:00.000Z", "DRIVE_REFRESH_3": "2026-12-22T09:30:00.000Z"}
        named = lambda c, p, n: [{"id": n, "createdTime": made[n]}] if n in made else []  # noqa: E731
        with Drive(folder="TOK"), mock.patch.object(tokens.folder, "files_named", named):
            self.assertEqual(tokens.signed_in("main"), made)
        with Drive():
            self.assertEqual(tokens.signed_in("main"), {})


class Accounts(unittest.TestCase):
    def test_kept_token_is_an_account(self):
        # 722 an extra account kept on Drive uploads like one given as a secret
        found = accounts.from_env(ENV, {"DRIVE_REFRESH_2": "two"})
        self.assertEqual([c.refresh_token for c in found], ["first", "two"])

    def test_secret_wins(self):
        # 722 a DRIVE_REFRESH_2 secret is used over a token kept on Drive
        found = accounts.from_env({**ENV, "DRIVE_REFRESH_2": "secret-two"}, {"DRIVE_REFRESH_2": "kept"})
        self.assertEqual(found[1].refresh_token, "secret-two")

    def test_drive_asked_only_when_needed(self):
        # 722 with every extra account a secret, or no sign-in at all, Drive isn't asked
        with mock.patch.object(accounts.tokens, "stored") as stored:
            full = {**ENV, "DRIVE_REFRESH_2": "a", "DRIVE_REFRESH_3": "b"}
            self.assertEqual(accounts.kept_tokens(full), {})
            self.assertEqual(accounts.kept_tokens({}), {})
        stored.assert_not_called()

    def test_drive_asked_with_the_key(self):
        # 722 a missing extra account is looked up on the main account's Drive with the client secret
        with mock.patch.object(accounts.tokens, "stored", return_value={"DRIVE_REFRESH_2": "two"}) as stored:
            self.assertEqual(accounts.kept_tokens(ENV), {"DRIVE_REFRESH_2": "two"})
        self.assertEqual(stored.call_args[0][1], "secret")


class Cli(unittest.TestCase):
    def test_no_main_sign_in(self):
        # 722 without the main account there is no Drive to keep the token on
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(SystemExit):
            tokens.main(["--put", "--slot=DRIVE_REFRESH_2", "--token-file=/nonexistent"])

    def test_no_address_in_the_log(self):
        # 795 the public log names the slot; the address stays in the note on the private drive
        for args, slot in ((["--mark"], "DRIVE_REFRESH"), (["--put"], "DRIVE_REFRESH_2")):
            said = io.StringIO()
            with (
                self.subTest(args),
                Drive() as drive,
                tempfile.NamedTemporaryFile("w") as token,
                mock.patch.dict(os.environ, ENV, clear=True),
                mock.patch.object(tokens.auth, "whoami", return_value={"emailAddress": "a@example.com"}),
                contextlib.redirect_stdout(said),
            ):
                token.write("tok")
                token.flush()
                self.assertEqual(tokens.main([*args, f"--slot={slot}", f"--token-file={token.name}"]), 0)
                self.assertEqual(drive.uploaded[0][2]["account"], "a@example.com")
            self.assertIn(slot, said.getvalue())
            self.assertNotIn("@", said.getvalue())

    def test_only_extra_slots(self):
        # 722 795 the main slot can't be put, and only the main slot is marked
        for args in (["--put", "--slot=DRIVE_REFRESH"], ["--mark", "--slot=DRIVE_REFRESH_2"]):
            with self.subTest(args), mock.patch("sys.stderr"), self.assertRaises(SystemExit) as caught:
                tokens.main([*args, "--token-file=t"])
            self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
