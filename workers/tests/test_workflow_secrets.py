"""A called workflow gets the Drive sign-in only where its caller hands it on."""

import glob
import os
import re
import unittest

FOLDER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".github", "workflows"
)
CALL = re.compile(r"^    uses: \./\.github/workflows/(\S+)[^\n]*\n((?:    [^\n]*\n|\n)*)", re.M)
SECRET = "secrets.GDRIVE_CREDENTIALS"


def read(name):
    with open(os.path.join(FOLDER, name), encoding="utf-8") as file:
        return file.read()


class WorkflowSecretsTests(unittest.TestCase):
    # 814 without the sign-in a region's network went out without heights
    def test_the_routing_network_can_read_the_heights(self):
        self.assertIn(f"GDRIVE_CREDENTIALS: ${{{{ {SECRET} }}}}", read("navigation-region.yml"))

    # 814
    def test_a_caller_hands_the_drive_sign_in_on(self):
        calls = 0
        for path in sorted(glob.glob(os.path.join(FOLDER, "*.y*ml"))):
            for called, rest in CALL.findall(read(os.path.basename(path))):
                if SECRET not in read(called):
                    continue
                calls += 1
                with self.subTest(f"{os.path.basename(path)} calls {called}"):
                    self.assertRegex(rest, r"(?m)^    secrets:")
        self.assertGreater(calls, 0, "no call checked")


if __name__ == "__main__":
    unittest.main()
