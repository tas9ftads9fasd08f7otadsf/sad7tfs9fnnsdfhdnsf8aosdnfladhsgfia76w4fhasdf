#!/usr/bin/env python3
"""Extra uploading accounts' refresh tokens, encrypted on the main account's Drive, so no PAT writes a secret.

python3 workers/drive/tokens.py --put --slot=DRIVE_REFRESH_2 --token-file=refresh-token.txt
"""

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse

_HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    """workers/*.py can't be imported normally because of the dash in the name."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, os.path.join(_HERE, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


auth = load("drive_auth", "auth.py")
folder = load("drive_folder", "folder.py")

MAIN = "DRIVE_REFRESH"
SLOTS = ("DRIVE_REFRESH_2", "DRIVE_REFRESH_3")
FOLDER = "Riki Maps sign-ins (encrypted, keep private)"
# the client secret is the key: a token is useless without it anyway
OPENSSL = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-a", "-A", "-pass", "env:TOKEN_KEY"]


# a public repository's log is public too, so no account's address may reach it
ADDRESS = re.compile(r"[^\s\"'<>()]+(?:@|%40)[^\s\"'<>()]+")


def no_address(text):
    """The text with every e-mail address taken out."""
    return ADDRESS.sub("[address]", str(text))


def _openssl(extra, data, key):
    done = subprocess.run(
        [*OPENSSL, *extra], input=data.encode(), capture_output=True, env={**os.environ, "TOKEN_KEY": key}
    )
    if done.returncode != 0:
        raise auth.AuthError("openssl could not " + ("decrypt" if "-d" in extra else "encrypt") + " a stored token.")
    return done.stdout.decode().strip()


def seal(token, key):
    """The token encrypted with the key, as one line of base64."""
    return _openssl(["-salt"], token, key)


def unseal(text, key):
    """The token back from `seal`; an AuthError when the key is not the one it was sealed with."""
    return _openssl(["-d"], text + "\n", key)


def put(creds, slot, token, key, email=""):
    """Keep `token` for `slot` on the signed-in account's Drive, replacing the one before."""
    if slot not in SLOTS:
        raise auth.AuthError(f"{slot} is no extra account; they are {', '.join(SLOTS)}.")
    fid = folder.ensure_folder(creds, "root", FOLDER)
    body = json.dumps({"slot": slot, "account": email, "sealed": seal(token, key)})
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        f.write(body)
    try:
        for old in folder.files_named(creds, fid, slot):
            auth.api_delete(creds, old["id"])
        folder.upload(creds, f.name, slot, fid, "a refresh token, encrypted; delete it to sign the account out")
    finally:
        os.remove(f.name)
    return fid


def mark(creds, slot, email=""):
    """Note on the account's Drive when the main account signed in; no token goes in it."""
    if slot != MAIN:
        raise auth.AuthError(f"Only {MAIN} is marked; an extra account's kept token dates itself.")
    fid = folder.ensure_folder(creds, "root", FOLDER)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        f.write(json.dumps({"slot": slot, "account": email}))
    try:
        for old in folder.files_named(creds, fid, slot):
            auth.api_delete(creds, old["id"])
        folder.upload(creds, f.name, slot, fid, "when the main account last signed in; no token in it")
    finally:
        os.remove(f.name)
    return fid


def signed_in(creds, log=print):
    """`{slot: ISO time}` of each sign-in kept or marked on the account's Drive."""
    try:
        fid = folder.find_folder(creds, "root", FOLDER)
    except auth.AuthError as exc:
        log(no_address(f"::warning::The stored sign-ins can't be listed: {exc}"))
        return {}
    found = {}
    for slot in (MAIN, *SLOTS) if fid else ():
        for f in folder.files_named(creds, fid, slot)[:1]:
            found[slot] = f.get("createdTime") or ""
    return found


def stored(creds, key, log=print):
    """`{slot: token}` kept on the account's Drive; what can't be read is left out, with a warning."""
    try:
        fid = folder.find_folder(creds, "root", FOLDER)
    except auth.AuthError as exc:
        log(no_address(f"::warning::The stored sign-ins can't be listed: {exc}"))
        return {}
    found = {}
    for slot in SLOTS if fid else ():
        for f in folder.files_named(creds, fid, slot)[:1]:
            try:
                data = auth.api_get(creds, f"/drive/v3/files/{urllib.parse.quote(f['id'])}?alt=media")
                found[slot] = unseal(data.get("sealed") or "", key)
            except auth.AuthError as exc:
                log(no_address(f"::warning::{slot} on Drive can't be read: {exc} Sign that account in again."))
    return found


def key_from_env(env=None):
    """The client secret, or "" when there is none."""
    try:
        return auth.client_from_env(env)[1]
    except auth.AuthError:
        return ""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--put", action="store_true", help="keep a token on the main account's Drive")
    what.add_argument("--mark", action="store_true", help="note that the main account just signed in")
    ap.add_argument("--slot", required=True, choices=(MAIN, *SLOTS))
    ap.add_argument("--token-file", required=True, help="the file holding the refresh token, never printed")
    args = ap.parse_args(argv)
    # the main account's own token is a secret; only its date goes on Drive
    if args.put == (args.slot == MAIN):
        ap.error("--put takes an extra account's slot, --mark only DRIVE_REFRESH")
    main_creds, key = auth.from_env(), key_from_env()
    if main_creds is None or not key:
        raise SystemExit("::error::The main account's sign-in (DRIVE_CLIENT, DRIVE_SECRET, DRIVE_REFRESH) is missing.")
    if args.mark:
        # the new token signs in, since the secret in this run is still the one before
        client_id, secret, _ = auth.client_from_env()
        with open(args.token_file) as f:
            fresh = auth.Credentials(client_id, secret, f.read().strip(), MAIN)
        who = auth.whoami(fresh).get("emailAddress") or "?"
        mark(fresh, MAIN, who)
        print(f'{MAIN} signed in; the date is noted in "{FOLDER}" ✓')
        return 0
    with open(args.token_file) as f:
        token = f.read().strip()
    client_id, secret, _ = auth.client_from_env()
    who = auth.whoami(auth.Credentials(client_id, secret, token, args.slot)).get("emailAddress") or "?"
    put(main_creds, args.slot, token, key, who)
    print(f'{args.slot} is kept, encrypted, in "{FOLDER}" on the main account\'s Drive ✓')
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except auth.AuthError as exc:
        print(no_address(f"::error::{exc}"))
        sys.exit(1)
