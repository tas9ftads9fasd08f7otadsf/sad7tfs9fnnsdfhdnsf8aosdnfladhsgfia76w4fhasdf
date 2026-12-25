import argparse
import contextlib
import io
import os
import unittest
from unittest import mock

from load import worker

auth = worker("drive/auth.py", name="drive_auth")
folder = worker("drive/folder.py", name="drive_folder")
layout = worker("drive/layout.py", name="drive_layout")
accounts = worker("drive/accounts.py", name="drive_accounts")
cache = worker("drive/cache.py", name="drive_cache")
store = worker("drive/store.py", name="drive_store")
raw = worker("drive/raw.py", name="drive_raw")

ADDRESS, PERSON = "owner@example.com", "Jane Example"
OWNER = {"emailAddress": ADDRESS, "displayName": PERSON}
RUN = mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"})
COMPUTER = mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""})


def creds(source="secret DRIVE_REFRESH"):
    return auth.Credentials("client", "secret", "token", source)


def api_get(_creds, path):
    if path.startswith("/drive/v3/about"):
        return {"user": OWNER, "storageQuota": {"limit": "100", "usage": "40"}}
    if path.startswith("/drive/v3/files?"):
        return {"files": []}
    return {
        "id": "F",
        "name": "dem.tif",
        "size": "10",
        "owners": [OWNER],
        "mimeType": folder.FOLDER_MIME,
        "capabilities": {"canDownload": True, "canAddChildren": True},
    }


def output(call, *extra):
    """What `call` prints with Drive answered from here, on either stream."""
    out = io.StringIO()
    with contextlib.ExitStack() as stack:
        for patch in (
            mock.patch.object(auth, "api_get", api_get),
            mock.patch.object(auth, "can_write", lambda c: True),
            mock.patch.object(auth, "from_env", lambda env=None: creds()),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
            *extra,
        ):
            stack.enter_context(patch)
        call()
    return out.getvalue()


def exchanged(*_args):
    return creds("the exchange"), OWNER


def full_account():
    pool = accounts.Pool([accounts.measure(creds()), accounts.measure(creds("secret DRIVE_REFRESH_2"))])
    print("\n".join(pool.report()))
    with contextlib.suppress(folder.AccountFull):
        pool.upload(1, mock.Mock(side_effect=folder.AccountFull(f"Drive of {ADDRESS} is full.")))


CASES = {
    "auth --check": (lambda: auth.do_check(argparse.Namespace(file=["F"])),),
    "auth credentials": (lambda: print(repr(signed_in()), auth.describe(signed_in())),),
    "folder --list": (
        folder.main,
        mock.patch("sys.argv", ["folder.py", "--list", "--folder=" + "F" * 33]),
        mock.patch.object(folder, "listing", lambda c, fid: ([], [])),
    ),
    "layout --migrate": (
        lambda: layout.migrate(creds(), {}),
        mock.patch.object(folder, "ids_in", lambda c, fid: {"F": "stray"}),
    ),
    "accounts": (full_account,),
    "cache --check": (
        lambda: cache.do_check(None),
        mock.patch.object(cache, "creds_or_die", lambda why: creds()),
        mock.patch.object(cache, "entries", lambda c: []),
    ),
    "store --check": (
        lambda: store.do_check(None),
        mock.patch.object(store, "creds_or_die", lambda why: creds()),
        mock.patch.object(store, "root_id", lambda c: "R"),
        mock.patch.object(store, "index", lambda c, name: {}),
        mock.patch.object(store, "store_id", lambda c, name: None),
    ),
    "raw folder": (lambda: raw.folder_writable(accounts.measure(creds()), "F"),),
}


def signed_in():
    found = creds()
    auth.whoami(found)
    return found


class InARun(unittest.TestCase):
    def test_no_address_reaches_the_log(self):
        # 796 a run's log named the signed-in account
        for name, (call, *patches) in CASES.items():
            with self.subTest(name), RUN:
                text = output(call, *patches)
                self.assertTrue(text.strip(), "the command must have said something")
                self.assertNotIn("@", text)
                self.assertNotIn(PERSON, text)

    def test_the_same_commands_name_it_on_a_computer(self):
        # 796 so the test above sees the lines that would name it
        for name, (call, *patches) in CASES.items():
            with self.subTest(name), COMPUTER:
                self.assertIn(ADDRESS, output(call, *patches))

    def test_sign_in(self):
        # 796 the workflow's exchange prints whose token it made
        argv = ["auth.py", "--exchange", "--code=c", "--out=token.txt"]
        for run, seen in ((RUN, False), (COMPUTER, True)):
            with self.subTest(seen=seen), run:
                text = output(
                    auth.main,
                    mock.patch("sys.argv", argv),
                    mock.patch.object(auth, "exchange_to_file", exchanged),
                )
                self.assertIn("Signed in as", text)
                self.assertEqual(ADDRESS in text, seen)


class Names(unittest.TestCase):
    def test_the_slot_stands_for_the_account(self):
        # 796
        with RUN:
            self.assertEqual(auth.account_name(creds("secret DRIVE_REFRESH_2"), ADDRESS), "DRIVE_REFRESH_2")
            self.assertEqual(auth.account_name(creds(), ADDRESS), "the main account")
            self.assertEqual(auth.account_name(object()), "the main account")

    def test_a_computer_shows_the_address(self):
        # 796
        with COMPUTER:
            self.assertEqual(auth.account_name(creds("secret DRIVE_REFRESH_2"), ADDRESS), ADDRESS)
            self.assertEqual(auth.account_name(creds()), "?")
            self.assertEqual(auth.owners_of({}), "unknown")


if __name__ == "__main__":
    unittest.main()
