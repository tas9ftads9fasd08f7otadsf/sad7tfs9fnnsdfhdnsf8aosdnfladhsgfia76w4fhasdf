import http.client
import http.server
import json
import os
import tempfile
import threading
import unittest

from load import worker

NAMES = ("france", "norway", "italy", "poland", "swiss", "czech", "southtyrol")
MODS = {name: worker(f"drive/{name}.py", name=f"drive_{name}") for name in NAMES}


class Cut:
    """An opener whose first answers break off partway, the next one whole."""

    def __init__(self, body, kind="", cuts=1):
        self.body, self.kind, self.cuts, self.asked = body, kind, cuts, 0

    def __call__(self, req, timeout=None):
        self.asked += 1
        self.headers = {"Content-Type": self.kind}
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, *_size):
        if self.asked <= self.cuts:
            raise http.client.IncompleteRead(b"half", 100)
        return self.body


class CutOff(unittest.TestCase):
    def test_every_importer_asks_again(self):
        # 770 an answer cut off partway is no OSError, and ended every French build
        def still(_seconds):
            pass

        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "t")
            calls = {
                "france": (lambda o: MODS["france"].read("http://x", opener=o, sleep=still), "", b"ok"),
                "norway": (lambda o: MODS["norway"].read("http://x", o, still), "", b"ok"),
                "italy": (lambda o: MODS["italy"].read("http://x", o, still), "", b"ok"),
                "italy tiles": (lambda o: MODS["italy"].wcs_get("http://x", dest, o, still), "image/tiff", b"ok"),
                "poland": (lambda o: MODS["poland"].read("http://x", o, still), "", b"ok"),
                "swiss": (lambda o: MODS["swiss"].get("http://x", o, still), "", json.dumps({}).encode()),
                "southtyrol": (lambda o: MODS["southtyrol"].fetch("http://x", dest, o, still), "image/webp", b"ok"),
            }
            for name, (call, kind, body) in calls.items():
                with self.subTest(name):
                    opener = Cut(body, kind)
                    call(opener)
                    self.assertEqual(opener.asked, 2)

    def test_czech_feed_asks_again(self):
        # 770 the Czech feed is read by its product, so its own arguments
        opener = Cut(b"<feed/>")
        MODS["czech"].read_feed("DMR5G", opener=opener, sleep=lambda s: None, url="http://x")
        self.assertEqual(opener.asked, 2)

    def test_always_cut_off_gives_up(self):
        # 770 an answer never whole still ends the build, after TRIES
        opener = Cut(b"", cuts=99)
        with self.assertRaisesRegex(SystemExit, "no answer"):
            MODS["france"].read("http://x", opener=opener, sleep=lambda s: None)
        self.assertEqual(opener.asked, MODS["france"].TRIES)

    def test_a_real_connection_cut_off(self):
        # 770 the server promises 1000 bytes, sends 10 and hangs up, as IGN's did
        asked = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(1)
                self.send_response(200)
                self.send_header("Content-Length", "1000")
                self.end_headers()
                self.wfile.write(b"x" * (10 if len(asked) == 1 else 1000))

            def log_message(self, *args):
                pass

        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                body = MODS["france"].read(f"http://127.0.0.1:{server.server_port}/", sleep=lambda s: None)
            finally:
                server.shutdown()
        self.assertEqual((len(body), len(asked)), (1000, 2))


if __name__ == "__main__":
    unittest.main()
