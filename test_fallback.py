"""Offline tests: python3 test_fallback.py. YouTube is a stub that blocks, the API a local server that keeps a bill."""
import http.server
import json
import sys
import threading
import unittest
import warnings
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import youtube_transcript_api as library
import youtube_transcript_fallback as app
from requests import RequestException

VIDEO, NONE, BUSY, BAD = "dQw4w9WgXcQ", "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"
SEGMENTS = [{"start": 1.36, "end": 3.04, "text": "[music]"}, {"start": 18.64, "end": 21.88, "text": "We're no strangers to love"}]


class Fake(http.server.BaseHTTPRequestHandler):
    seen, bill, busy = [], Decimal(0), 1

    def do_GET(self):
        ask = dict(parse_qsl(urlsplit(self.path).query))
        Fake.seen.append((ask["id"], ask["lang"], self.headers["Idempotency-Key"], self.headers["Authorization"]))
        if ask["id"] == BUSY and Fake.busy:
            Fake.busy -= 1
            return self.answer(503, {"code": "upstream_busy", "retry": "yes", "retry_after_seconds": 0, "charged": False})
        if ask["id"] == BAD:
            return self.answer(402, {"code": "insufficient_balance", "message": "Balance too low", "retry": "no", "charged": False})
        if ask["id"] == NONE or ask["lang"] not in ("en", "de"):
            return self.answer(404, {"code": "not_found", "message": "not found", "retry": "no", "charged": False})
        if Decimal(self.headers["X-Max-Price"] or 1) < Decimal("0.002"):
            return self.answer(402, {"code": "max_price_exceeded", "message": "over your cap", "retry": "no", "charged": False})
        Fake.bill += Decimal("0.002")
        self.answer(200, {"data": {"item": {"post_id": ask["id"], "lang": ask["lang"], "segments": SEGMENTS}}, "meta": {"billing": {"amount": "0.002"}}})

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


def youtube(outcome, calls=None):
    """What the library's own fetch does: raise, or give a transcript."""
    def fetch(self, video_id, languages=("en",), preserve_formatting=False):
        if calls is not None:
            calls.append(video_id)
        if isinstance(outcome, type):
            raise outcome(video_id)
        if isinstance(outcome, Exception):
            raise outcome
        return library.FetchedTranscript([library.FetchedTranscriptSnippet("direct", 0, 1)], video_id, "English", "en", False)
    return patch.object(library.YouTubeTranscriptApi, "fetch", fetch)


class Fallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        app.ENDPOINT = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        Fake.seen, Fake.bill, Fake.busy = [], Decimal(0), 1

    def test_not_blocked_costs_nothing(self):
        api = app.YouTubeTranscriptApi(api_key="k")
        with youtube(None):
            self.assertEqual(api.fetch(VIDEO)[0].text, "direct")
        self.assertEqual((Fake.seen, api.spent, api.direct), ([], 0, 1))

    def test_every_block_goes_on_through_the_api(self):
        from requests import HTTPError, ConnectionError as Lost
        from xml.etree.ElementTree import ParseError
        for block in (library.RequestBlocked, library.IpBlocked, library.PoTokenRequired, library.YouTubeRequestFailed(VIDEO, HTTPError("429")), Lost("reset"), ParseError("no element found")):
            api = app.YouTubeTranscriptApi(api_key="k")
            with youtube(block):
                got = api.fetch(VIDEO)
            self.assertIsInstance(got, library.FetchedTranscript)
            self.assertEqual(got.to_raw_data(), [{"text": "[music]", "start": 1.36, "duration": 1.68}, {"text": "We're no strangers to love", "start": 18.64, "duration": 3.24}])
            self.assertEqual((got.language_code, got.charged_usd, api.spent, api.through_api), ("en", Decimal("0.002"), Decimal("0.002"), 1))

    def test_youtube_gets_a_time_limit(self):
        for given in (None, app.Session()):
            client = app.YouTubeTranscriptApi(api_key="k", http_client=given)._fetcher._http_client
            self.assertIs(isinstance(client, app._Hurried), given is None)
        with patch.object(app.Session, "request") as sent:
            app._Hurried().get("https://www.youtube.com/")
        self.assertEqual(sent.call_args.kwargs["timeout"], 20)

    def test_formatters_take_it(self):
        with youtube(library.IpBlocked):
            got = app.YouTubeTranscriptApi(api_key="k").fetch(VIDEO)
        for name, formatter in app.FORMATS.items():
            self.assertIn("strangers", formatter().format_transcript(got), name)

    def test_other_errors_are_the_library_s(self):
        api = app.YouTubeTranscriptApi(api_key="k")
        for error in (library.TranscriptsDisabled, library.VideoUnavailable, library.AgeRestricted):
            with youtube(error), self.assertRaises(error):
                api.fetch(VIDEO)
        self.assertEqual(Fake.seen, [])
        with youtube(library.TranscriptsDisabled):
            self.assertEqual(len(app.YouTubeTranscriptApi(api_key="k", when_disabled=True).fetch(VIDEO)), 2)

    def test_without_a_key_nothing_changes(self):
        with youtube(library.IpBlocked), warnings.catch_warnings(record=True) as told, self.assertRaises(library.IpBlocked):
            warnings.simplefilter("always")
            app.YouTubeTranscriptApi(api_key="").fetch(VIDEO)
        self.assertIn("DATAXAPI_API_KEY", str(told[0].message))
        self.assertEqual(Fake.seen, [])

    def test_a_blocked_address_is_left_alone_for_a_while(self):
        calls = []
        with youtube(library.IpBlocked, calls):
            api = app.YouTubeTranscriptApi(api_key="k")
            api.fetch(VIDEO), api.fetch(VIDEO)
            self.assertEqual(len(calls), 1)
            again = app.YouTubeTranscriptApi(api_key="k", retry_direct=0)
            again.fetch(VIDEO), again.fetch(VIDEO)
            self.assertEqual(len(calls), 3)

    def test_one_dropped_connection_is_not_a_block(self):
        calls = []
        with youtube(RequestException("dropped"), calls):
            api = app.YouTubeTranscriptApi(api_key="k")
            api.fetch(VIDEO), api.fetch(VIDEO), api.fetch(VIDEO)
            self.assertEqual(len(calls), 2)
        calls.clear()
        api = app.YouTubeTranscriptApi(api_key="k")
        for outcome in (RequestException("dropped"), None, RequestException("dropped"), None):
            with youtube(outcome, calls):
                api.fetch(VIDEO)
        self.assertEqual((len(calls), api.direct, api.through_api), (4, 2, 2))

    def test_languages_in_order_and_none(self):
        api = app.YouTubeTranscriptApi(api_key="k")
        with youtube(library.IpBlocked):
            self.assertEqual(api.fetch(VIDEO, languages=["fr", "de"]).language_code, "de")
            with self.assertRaises(library.NoTranscriptFound) as none:
                api.fetch(NONE)
        self.assertIn("fallback API has no transcript", str(none.exception))
        self.assertEqual(api.spent, Decimal("0.002"))

    def test_a_retry_is_the_same_request(self):
        with youtube(library.IpBlocked), patch.object(app.time, "sleep"):
            api = app.YouTubeTranscriptApi(api_key="k")
            api.fetch(BUSY)
        self.assertEqual(len(Fake.seen), 2)
        self.assertEqual(Fake.seen[0][2], Fake.seen[1][2])
        self.assertEqual((api.spent, Fake.bill), (Decimal("0.002"), Decimal("0.002")))

    def test_failures_and_the_limit(self):
        with youtube(library.IpBlocked):
            with self.assertRaises(app.FallbackError) as failed:
                app.YouTubeTranscriptApi(api_key="k").fetch(BAD)
            self.assertEqual(failed.exception.code, "insufficient_balance")
            with warnings.catch_warnings(record=True) as said, self.assertRaises(library.IpBlocked):
                warnings.simplefilter("always")
                app.YouTubeTranscriptApi(api_key="k", max_spend=0.001).fetch(VIDEO)
            self.assertIn("max_spend of $0.001", str(said[0].message))
            self.assertEqual(Fake.bill, 0)
            api = app.YouTubeTranscriptApi(api_key="k", max_spend=0.002)
            api.fetch(VIDEO)
            with warnings.catch_warnings(), self.assertRaises(library.IpBlocked):
                warnings.simplefilter("ignore")
                api.fetch(VIDEO)
            self.assertEqual(api.spent, Decimal("0.002"))

    def test_ids_from_links(self):
        for text in (VIDEO, f"https://www.youtube.com/watch?v={VIDEO}&t=3s", f"https://youtu.be/{VIDEO}?si=x", f"https://www.youtube.com/shorts/{VIDEO}", f"https://www.youtube.com/live/{VIDEO}?feature=x", f"https://m.youtube.com/watch?app=desktop&v={VIDEO}"):
            self.assertEqual(app.video_id_of(text), VIDEO)
        for text in ("https://www.youtube.com/@nasa", "short", ""):
            with self.assertRaises(ValueError):
                app.video_id_of(text)

    def test_the_command(self):
        with TemporaryDirectory() as folder, youtube(library.IpBlocked), patch.dict("os.environ", {"DATAXAPI_API_KEY": "k"}):
            self.assertEqual(app.main([f"https://youtu.be/{VIDEO}", VIDEO, "--format", "srt", "--out", folder]), 0)
            self.assertIn("00:00:18,640 --> 00:00:21,880", (Path(folder) / f"{VIDEO}.srt").read_text())
            self.assertEqual(app.main([VIDEO, "--format", "srt", "--out", folder]), 0)
            self.assertEqual(len(Fake.seen), 1)
            self.assertEqual(app.main([NONE, "--out", folder]), 1)


if __name__ == "__main__":
    unittest.main()
