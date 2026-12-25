#!/usr/bin/env python3
"""Drive accounts that upload in turn, the usual sign-in then DRIVE_REFRESH_2 and _3, each under its daily limit."""

import datetime
import importlib.util
import os
import sys
import threading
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
tokens = load("drive_tokens", "tokens.py")

EXTRA = tokens.SLOTS
# Drive lets one account upload about 750 GB a day; what it counts is not public
DAILY = 750_000_000_000
# other workflows upload too, and a refused upload is lost work
MARGIN = 30_000_000_000
DAY = datetime.timedelta(hours=24)


def from_env(env=None, kept=None):
    """Every account's sign-in, the usual one first; [] when there is none."""
    # an extra account's secret wins over its token kept on Drive
    env = os.environ if env is None else env
    first = auth.from_env(env)
    if first is None:
        return []
    found = [first]
    for name in EXTRA:
        token = (env.get(name) or "").strip() or (kept or {}).get(name, "")
        if token:
            client_id, secret, _ = auth.client_from_env(env)
            found.append(auth.Credentials(client_id, secret, token, f"secret {name}"))
    return found


def uploaded_since(creds, since):
    """Bytes of the files the account put on Drive since `since`: what counts against its daily limit."""
    # a file in a shared drive belongs to the drive, so the uploader is its last modifier
    stamp = since.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    q = f"createdTime > '{stamp}' and mimeType != '{folder.FOLDER_MIME}'"
    total, page = 0, ""
    while True:
        path = (
            f"/drive/v3/files?q={urllib.parse.quote(q)}&corpora=allDrives&includeItemsFromAllDrives=true"
            "&supportsAllDrives=true&pageSize=1000&fields=nextPageToken,files(size,ownedByMe,lastModifyingUser(me))"
            + (f"&pageToken={urllib.parse.quote(page)}" if page else "")
        )
        data = auth.api_get(creds, path)
        for f in data.get("files") or []:
            if f.get("ownedByMe") or (f.get("lastModifyingUser") or {}).get("me"):
                total += int(f.get("size") or 0)
        page = data.get("nextPageToken") or ""
        if not page:
            return total


def free_bytes(quota):
    """Free bytes on Drive, or None when the account has no limit."""
    if not quota.get("limit"):
        return None
    return int(quota["limit"]) - int(quota.get("usage") or 0)


class Account:
    """One account: what it may still upload today and hold at all."""

    def __init__(self, creds, email, uploaded, free):
        self.creds, self.email, self.uploaded, self.free = creds, email, uploaded, free
        self.taken = 0
        self.full = False

    @property
    def name(self):
        """What a log calls it."""
        return auth.account_name(self.creds, self.email)

    def room(self):
        """Bytes it may still take in this run."""
        if self.full:
            return 0
        left = DAILY - MARGIN - self.uploaded - self.taken
        if self.free is not None:
            left = min(left, self.free - self.taken)
        return max(left, 0)


def measure(creds, now=None):
    """An account's sign-in, its last 24 hours of uploads and its free space."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    about = auth.api_get(creds, "/drive/v3/about?fields=user(emailAddress),storageQuota(limit,usage)")
    email = (about.get("user") or {}).get("emailAddress") or getattr(creds, "source", "?")
    return Account(creds, email, uploaded_since(creds, now - DAY), free_bytes(about.get("storageQuota") or {}))


class Pool:
    """The accounts in order; a file goes to the first with room for it."""

    def __init__(self, accounts, log=print):
        self.accounts, self.log = list(accounts), log
        self._lock = threading.Lock()

    def room(self):
        return sum(a.room() for a in self.accounts)

    def take(self, size):
        """The first account with room for `size` bytes, holding them; None when none has."""
        with self._lock:
            for a in self.accounts:
                if a.room() >= size:
                    a.taken += size
                    return a
        return None

    def give_back(self, account, size):
        with self._lock:
            account.taken -= size

    def upload(self, size, send):
        """`send(creds)` through the first account with room, the next one when Drive says it's full."""
        while True:
            account = self.take(size)
            if account is None:
                raise folder.AccountFull(
                    f"no Drive account has {size / 1e9:.1f} GB left today; the chain waits for the limit to pass"
                )
            try:
                return send(account.creds)
            except folder.AccountFull as exc:
                with self._lock:
                    account.full = True
                self.log(f"  {account.name}: {tokens.no_address(exc)} Moving to the next account.")
            except BaseException:
                self.give_back(account, size)
                raise

    def delete(self, file_id):
        """Delete a file whichever account owns it: only the owner may."""
        last = None
        for a in self.accounts:
            try:
                return auth.api_delete(a.creds, file_id)
            except auth.AuthError as exc:
                last = exc
        raise last

    def report(self):
        """A line per account for the log."""
        lines = []
        for a in self.accounts:
            free = "no storage limit" if a.free is None else f"{a.free / 1e9:.0f} GB free"
            lines.append(f"{a.name}: {a.uploaded / 1e9:.0f} GB uploaded in 24 h, {free}, room {a.room() / 1e9:.0f} GB")
        return lines


def kept_tokens(env=None, log=print):
    """Extra accounts' tokens the main account keeps on its Drive, for those without a secret."""
    env = os.environ if env is None else env
    first, key = auth.from_env(env), tokens.key_from_env(env)
    if first is None or not key or all((env.get(n) or "").strip() for n in EXTRA):
        return {}
    return tokens.stored(first, key, log)


def pool_from_env(log=print, env=None, now=None, measure=None):
    """Every account measured, as a pool; [] accounts when there is no sign-in."""
    # looked up now, so a stand-in for the module's `measure` counts
    measure = measure or globals()["measure"]
    found = []
    for i, creds in enumerate(from_env(env, kept_tokens(env, log))):
        try:
            found.append(measure(creds, now))
        except auth.AuthError as exc:
            # the main account holds the folders; an extra one only adds room
            if i == 0:
                raise
            log(
                f"::warning::{creds.source} is left out, Drive refuses it: {tokens.no_address(exc)} Sign it in again "
                "with Maintenance · Drive sign-in; the other accounts carry on."
            )
    return Pool(found, log)
