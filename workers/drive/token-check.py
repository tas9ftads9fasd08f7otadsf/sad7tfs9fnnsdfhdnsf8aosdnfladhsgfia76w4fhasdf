#!/usr/bin/env python3
"""Every Drive sign-in tried, and how old it is, so a token is renewed before Google ends it.

python3 workers/drive/token-check.py [--days=7]
"""

import argparse
import datetime
import importlib.util
import os
import sys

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
tokens = load("drive_tokens", "tokens.py")

# an app in Testing on Google's consent screen gets tokens that end 7 days after the sign-in
DAYS = 7
# days left at which the run turns red, so GitHub's mail comes while there is time
LEFT = 2
ACCOUNT = {
    tokens.MAIN: "Main account (DRIVE_REFRESH)",
    "DRIVE_REFRESH_2": "Second uploading account (DRIVE_REFRESH_2)",
    "DRIVE_REFRESH_3": "Third uploading account (DRIVE_REFRESH_3)",
}


def to_try(env, kept):
    """`[(slot, creds, where)]`: the main sign-in, then each extra's secret or token kept on Drive."""
    main = auth.from_env(env)
    if main is None:
        return []
    out = [(tokens.MAIN, main, "secret")]
    client_id, secret, _ = auth.client_from_env(env)
    for slot in tokens.SLOTS:
        own = (env.get(slot) or "").strip()
        if own or kept.get(slot):
            where = "secret" if own else "drive"
            out.append((slot, auth.Credentials(client_id, secret, own or kept[slot], f"{where} {slot}"), where))
    return out


def age_of(slot, where, dates, now):
    """Days since the sign-in, or None when nothing dates it."""
    # an extra account's own secret wins over its kept token, whose date is then another's
    if where == "secret" and slot != tokens.MAIN:
        return None
    stamp = dates.get(slot) or ""
    if not stamp:
        return None
    when = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return (now - when).total_seconds() / 86400


def verdict(slot, error, age, days):
    """`(bad, line)` for one sign-in; bad when Google refuses it or its end is near."""
    sign_in = f"sign it in again with Maintenance · Drive sign-in, account “{ACCOUNT[slot]}”"
    if error:
        return True, f"❌ {slot}: Google refuses it ({error}); {sign_in}."
    if age is None:
        return False, f"✅ {slot} signs in; when it signed in is not known."
    told = f"{slot} signs in, signed in {age:.1f} days ago"
    if days and age >= days - LEFT:
        return True, f"⚠️ {told}, so Google ends it in {max(days - age, 0):.1f} days; {sign_in}."
    left = f", {days - age:.1f} days left" if days else ""
    return False, f"✅ {told}{left}."


def check(found, dates, days, now, log=print, whoami=None):
    """Each sign-in's line; 1 when one is refused or near its end."""
    whoami, bad = whoami or auth.whoami, 0
    for slot, creds, where in found:
        try:
            whoami(creds)
            error = ""
        except auth.AuthError as exc:
            error = str(exc).split(". ")[0]
        failed, line = verdict(slot, error, age_of(slot, where, dates, now), days)
        bad += failed
        log(tokens.no_address(line))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=DAYS, help="days a token lasts; 0 once the app is published")
    args = ap.parse_args(argv)
    main_creds, key = auth.from_env(), tokens.key_from_env()
    if main_creds is None:
        print("::error::No Drive sign-in: set DRIVE_CLIENT, DRIVE_SECRET and DRIVE_REFRESH.")
        return 1
    lines = []

    def log(line):
        print(line, flush=True)
        lines.append(line)

    # the main account keeps the extra tokens and the dates; refused, it reads neither
    try:
        kept = tokens.stored(main_creds, key, log) if key else {}
        dates = tokens.signed_in(main_creds, log)
    except auth.AuthError:
        kept, dates = {}, {}
    now = datetime.datetime.now(datetime.timezone.utc)
    code = check(to_try(os.environ, kept), dates, args.days, now, log)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## Drive sign-ins\n\n" + "".join(f"- {line}\n" for line in lines))
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except auth.AuthError as exc:
        print(tokens.no_address(f"::error::{exc}"))
        sys.exit(1)
