import contextlib
import datetime
import io
import os
import tempfile
import unittest
from unittest import mock

from load import worker

check = worker("drive/token-check.py", name="drive_token_check")
AuthError = check.auth.AuthError
NOW = datetime.datetime(2026, 12, 25, 12, 0, tzinfo=datetime.timezone.utc)
ENV = {"DRIVE_CLIENT": "client", "DRIVE_SECRET": "secret", "DRIVE_REFRESH": "first"}


def whoami(creds):
    if creds.refresh_token == "dead":
        raise AuthError("Drive refused the refresh token from secret DRIVE_REFRESH_2 (Token has been expired). More.")
    return {"emailAddress": f"{creds.refresh_token}@example.com"}


class ToTry(unittest.TestCase):
    def test_every_sign_in_once(self):
        # 795 the main account, then each extra from its secret, else from its token kept on drive
        got = check.to_try({**ENV, "DRIVE_REFRESH_2": "two"}, {"DRIVE_REFRESH_2": "old", "DRIVE_REFRESH_3": "three"})
        self.assertEqual(
            [(s, c.refresh_token, w) for s, c, w in got],
            [
                ("DRIVE_REFRESH", "first", "secret"),
                ("DRIVE_REFRESH_2", "two", "secret"),
                ("DRIVE_REFRESH_3", "three", "drive"),
            ],
        )
        self.assertEqual(check.to_try({}, {}), [])


class Age(unittest.TestCase):
    def test_age(self):
        # 795 the main account by its marker, an extra kept on drive by its file; a secret extra has no date
        dates = {"DRIVE_REFRESH": "2026-12-20T12:00:00.000Z", "DRIVE_REFRESH_2": "2026-12-24T00:00:00Z"}
        self.assertEqual(check.age_of("DRIVE_REFRESH", "secret", dates, NOW), 5.0)
        self.assertEqual(check.age_of("DRIVE_REFRESH_2", "drive", dates, NOW), 1.5)
        self.assertIsNone(check.age_of("DRIVE_REFRESH_2", "secret", dates, NOW))
        self.assertIsNone(check.age_of("DRIVE_REFRESH_3", "drive", dates, NOW))


class Verdict(unittest.TestCase):
    def test_refused_is_red_and_says_how_to_renew(self):
        # 795 a refused token names the account to pick in the sign-in workflow
        bad, line = check.verdict("DRIVE_REFRESH_2", "expired", None, 7)
        self.assertTrue(bad)
        self.assertIn("Second uploading account (DRIVE_REFRESH_2)", line)

    def test_two_days_before_the_end_is_red(self):
        # 795 at day 5 of 7 the run turns red, before it there is time
        self.assertEqual(check.verdict("DRIVE_REFRESH", "", 4.9, 7)[0], False)
        bad, line = check.verdict("DRIVE_REFRESH", "", 5.0, 7)
        self.assertTrue(bad)
        self.assertIn("ends it in 2.0 days", line)

    def test_a_published_app_counts_only_refusals(self):
        # 795 with days at 0 an old token is fine as long as google takes it
        self.assertEqual(
            check.verdict("DRIVE_REFRESH", "", 40.0, 0),
            (False, "✅ DRIVE_REFRESH signs in, signed in 40.0 days ago."),
        )

    def test_an_undated_token_is_not_red(self):
        # 795 a token nothing dates is only reported
        bad, line = check.verdict("DRIVE_REFRESH_2", "", None, 7)
        self.assertFalse(bad)
        self.assertIn("not known", line)


class Check(unittest.TestCase):
    def test_one_refused_token_fails_the_run(self):
        # 795 every sign-in is tried and reported, one refusal is enough for a red run
        env = {**ENV, "DRIVE_REFRESH_2": "dead", "DRIVE_REFRESH_3": "three"}
        lines = []
        code = check.check(check.to_try(env, {}), {}, 7, NOW, lines.append, whoami)
        self.assertEqual(code, 1)
        self.assertEqual([line[:1] for line in lines], ["✅", "❌", "✅"])
        self.assertIn("Token has been expired", lines[1])
        self.assertEqual(check.check(check.to_try(ENV, {}), {}, 7, NOW, lines.append, whoami), 0)

    def test_main_writes_the_summary(self):
        # 795 the lines go to the run's summary too
        with (
            tempfile.NamedTemporaryFile("r", suffix=".md") as summary,
            mock.patch.dict(os.environ, {**ENV, "GITHUB_STEP_SUMMARY": summary.name}, clear=True),
            mock.patch.object(check.tokens, "stored", return_value={}),
            mock.patch.object(check.tokens, "signed_in", return_value={}),
            mock.patch.object(check.auth, "whoami", whoami),
            mock.patch("builtins.print"),
        ):
            self.assertEqual(check.main([]), 0)
            self.assertIn("## Drive sign-ins", summary.read())

    def test_no_address_reaches_the_log_or_the_summary(self):
        # 795 the repository's logs are public: only the slot is named, also when google's error names the account
        def refusing(creds):
            if creds.refresh_token == "dead":
                raise AuthError("Google refused b@example.com (user%40example.com is <c@example.com>). More.")
            return whoami(creds)

        def unlisted(creds, parent, name):
            raise AuthError("d@example.com may not list this.")

        said = io.StringIO()
        env = {**ENV, "DRIVE_REFRESH_2": "dead", "DRIVE_REFRESH_3": "three"}
        with (
            tempfile.NamedTemporaryFile("r", suffix=".md") as summary,
            mock.patch.dict(os.environ, {**env, "GITHUB_STEP_SUMMARY": summary.name}, clear=True),
            mock.patch.object(check.tokens.folder, "find_folder", unlisted),
            mock.patch.object(check.auth, "whoami", refusing),
            contextlib.redirect_stdout(said),
        ):
            self.assertEqual(check.main([]), 1)
            told = said.getvalue() + summary.read()
        for slot in ("DRIVE_REFRESH ", "DRIVE_REFRESH_2:", "DRIVE_REFRESH_3 ", "can't be listed"):
            self.assertIn(slot, told)
        self.assertNotIn("@", told)
        self.assertNotIn("example.com", told)

    def test_no_sign_in(self):
        # 795 without the main account there is nothing to check
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("builtins.print"):
            self.assertEqual(check.main([]), 1)


if __name__ == "__main__":
    unittest.main()
