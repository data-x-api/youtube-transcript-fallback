#!/usr/bin/env python3
"""Keeps youtube-transcript-api code working on servers YouTube blocks.

    from youtube_transcript_fallback import YouTubeTranscriptApi   # was: from youtube_transcript_api import ...
    transcript = YouTubeTranscriptApi().fetch("dQw4w9WgXcQ")

Every video is first asked for directly with youtube-transcript-api, which is free. Only when YouTube answers with a
block (RequestBlocked, IpBlocked, PoTokenRequired, 429 and the like) is that one transcript read through the DataXAPI
API with the key in DATAXAPI_API_KEY. The answer is the library's own FetchedTranscript, so formatters and the rest of
your code stay as they are. Without a key nothing changes: the library's error is raised as before.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import time
import uuid
import warnings
from dataclasses import dataclass
from decimal import Decimal
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree.ElementTree import ParseError

import youtube_transcript_api as library
from requests import RequestException, Session
from youtube_transcript_api import FetchedTranscript, FetchedTranscriptSnippet, NoTranscriptFound
from youtube_transcript_api.formatters import JSONFormatter, SRTFormatter, TextFormatter, WebVTTFormatter

__version__ = "0.1.0"
__all__ = ["YouTubeTranscriptApi", "FallbackTranscript", "FallbackError", "video_id_of"]

ENDPOINT = "https://api.dataxapi.com/v1/youtube/videos/transcript/get"
SOURCE = "gh-youtube-transcript-fallback"
SIGN_UP = f"https://dataxapi.com/signin/?button={SOURCE}"
# What YouTube does to an address it does not like, as the library names it. A video without captions is not one of them.
BLOCKED = (
    library.RequestBlocked, library.PoTokenRequired, library.YouTubeRequestFailed, library.YouTubeDataUnparsable,
    library.FailedToCreateConsentCookie, RequestException, ParseError,
)
# These say so outright. Any other may be a connection that dropped once, so it takes two in a row to count as a block.
OUTRIGHT = (library.RequestBlocked, library.PoTokenRequired)


class FallbackError(Exception):
    """The API did not give a transcript either; `charged_usd` is what the call cost."""

    charged_usd = Decimal(0)
    code: str | None = None


@dataclass
class FallbackTranscript(FetchedTranscript):
    """The library's FetchedTranscript, read through the API. `is_generated` is None: the API does not say."""

    charged_usd: Decimal = Decimal(0)


class _Hurried(Session):
    """The library's requests have no time limit: where YouTube cannot be reached at all, each would hang for minutes."""

    def request(self, *args, **more):
        more.setdefault("timeout", 20)
        return super().request(*args, **more)


class _Stay(HTTPRedirectHandler):
    def redirect_request(self, *_):  # urllib would carry the key along to another host
        return None


_open = build_opener(_Stay).open


def video_id_of(text: str) -> str:
    """A video ID from an ID or any YouTube link: watch, shorts, live, embed, youtu.be."""
    found = re.search(r"(?:v=|/shorts/|/live/|/embed/|youtu\.be/)([\w-]{11})(?![\w-])", text) or re.fullmatch(r"\s*([\w-]{11})\s*", text)
    if not found:
        raise ValueError(f"no YouTube video ID in {text!r}")
    return found[1]


class YouTubeTranscriptApi(library.YouTubeTranscriptApi):
    """youtube-transcript-api's class; `fetch` goes on through the API when YouTube blocks this machine.

    api_key         the DataXAPI key; not given: DATAXAPI_API_KEY
    max_spend       stop using the API once this many US dollars are spent and raise YouTube's error again
    retry_direct    after a block, seconds before YouTube is asked directly again (asking a blocked address each time
                    only makes every video slower)
    when_disabled   also ask the API when the library says TranscriptsDisabled, which some blocked servers get for
                    videos that do have captions
    Other arguments go to the library.
    """

    def __init__(self, *args, api_key: str | None = None, max_spend: float | str | None = None, retry_direct: float = 900, when_disabled: bool = False, **more):
        if len(args) < 2 and more.get("http_client") is None:
            more["http_client"] = _Hurried()
        super().__init__(*args, **more)
        self._key = api_key if api_key is not None else os.environ.get("DATAXAPI_API_KEY", "").strip()
        self._max_spend = None if max_spend is None else Decimal(str(max_spend))
        self._retry_direct, self._blocked, self._blocked_until, self._stumbled = retry_direct, None, 0.0, False
        self._errors = BLOCKED + ((library.TranscriptsDisabled,) if when_disabled else ())
        self.spent, self.direct, self.through_api = Decimal(0), 0, 0

    def fetch(self, video_id: str, languages=("en",), preserve_formatting: bool = False) -> FetchedTranscript:
        error = self._blocked if self._key and time.monotonic() < self._blocked_until else None
        if error is None:
            try:
                transcript = super().fetch(video_id, languages=languages, preserve_formatting=preserve_formatting)
                self.direct += 1
                self._stumbled = False
                return transcript
            except self._errors as raised:
                error = raised
                if isinstance(raised, OUTRIGHT) or (self._stumbled and not isinstance(raised, library.TranscriptsDisabled)):
                    self._blocked, self._blocked_until = raised, time.monotonic() + self._retry_direct
                self._stumbled = not isinstance(raised, library.TranscriptsDisabled)
        if not self._key:
            warnings.warn(f"YouTube blocked this address and DATAXAPI_API_KEY is not set, so there is no fallback. A key: {SIGN_UP}", stacklevel=2)
            raise error
        try:
            if self._max_spend is None or self.spent < self._max_spend:
                return self._through_api(video_id, languages)
        except FallbackError as failed:
            if failed.code != "max_price_exceeded":
                raise
        warnings.warn(f"max_spend of ${self._max_spend} is reached: ${self.spent} spent, no more calls to the API", stacklevel=2)
        if error is self._blocked and getattr(error, "video_id", video_id) != video_id:  # met on an earlier video: this one has its own
            error = copy.copy(error)
            error.video_id = video_id
        raise error

    def _through_api(self, video_id: str, languages) -> FallbackTranscript:
        before = self.spent
        for language in languages:
            item = self._ask(video_id, language)
            if item and item.get("segments"):
                self.through_api += 1
                code = item.get("lang") or language
                return FallbackTranscript(
                    snippets=[FetchedTranscriptSnippet(text=one["text"], start=one["start"], duration=round(one["end"] - one["start"], 3)) for one in item["segments"]],
                    video_id=video_id, language=code, language_code=code, is_generated=None, charged_usd=self.spent - before,
                )
        raise NoTranscriptFound(video_id, languages, "YouTube blocked this address, and the fallback API has no transcript in these languages.")

    def _ask(self, video_id: str, language: str) -> dict | None:
        """One transcript; None when the video has none in this language. A retry repeats the same request ID, so it is never charged twice."""
        request = Request(f"{ENDPOINT}?{urlencode({'id': video_id, 'lang': language})}", headers={
            "Authorization": f"Bearer {self._key}", "User-Agent": SOURCE, "X-Source": SOURCE, "Idempotency-Key": str(uuid.uuid4()),
            **({} if self._max_spend is None else {"X-Max-Price": f"{max(self._max_spend - self.spent, Decimal(0)):f}"}),
        })
        for last in (False, True):
            wait = 3
            try:
                with _open(request, timeout=90) as response:
                    body = json.load(response)
                self.spent += Decimal(str(((body.get("meta") or {}).get("billing") or {}).get("amount") or 0))
                return (body.get("data") or {}).get("item")
            except HTTPError as error:
                try:
                    answer = json.load(error)
                except (OSError, ValueError, HTTPException):
                    answer = {}
                if not last and answer.get("retry", "yes" if error.code in (429, 500, 502, 503, 504) else "no") in ("yes", "once", "same_key"):
                    wait = min(int(answer.get("retry_after_seconds") or 3), 60)
                else:
                    charged = Decimal(str(answer.get("amount") or 0)) if answer.get("charged") is True else Decimal(0)
                    self.spent += charged
                    if answer.get("code") == "not_found":
                        return None
                    failed = FallbackError(f"{answer.get('message') or f'HTTP {error.code}'} ({video_id}, charged ${charged})")
                    failed.charged_usd, failed.code = charged, answer.get("code")
                    raise failed from error
            except (OSError, ValueError, HTTPException) as error:
                if last:
                    raise FallbackError(f"no complete answer from the API for {video_id}: {error}. Your console shows whether it was charged") from error
            time.sleep(wait)
        raise AssertionError


FORMATS = {"txt": TextFormatter, "srt": SRTFormatter, "vtt": WebVTTFormatter, "json": JSONFormatter}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="youtube-transcript-fallback", description="YouTube transcripts: free from YouTube first, through the DataXAPI API for the ones YouTube blocks.")
    parser.add_argument("videos", nargs="+", help="video IDs or links, or a .txt file with one on each line")
    parser.add_argument("--languages", default="en", help="codes in order of preference, separated by commas (en)")
    parser.add_argument("--format", choices=FORMATS, default="txt")
    parser.add_argument("--out", type=Path, help="a folder: one file per video, videos already there are skipped; not given: print")
    parser.add_argument("--max-spend", type=Decimal, default=Decimal("1"), help="stop using the API at this many US dollars (1)")
    parser.add_argument("--version", action="version", version=__version__)
    options = parser.parse_args(argv)
    names = [line for each in options.videos for line in (Path(each).read_text(encoding="utf-8").split("\n") if each.endswith(".txt") else [each]) if line.strip()]
    try:
        videos = list(dict.fromkeys(video_id_of(name) for name in names))
    except ValueError as error:
        parser.error(str(error))
    api = YouTubeTranscriptApi(max_spend=options.max_spend)
    failed = 0
    for video in videos:
        target = options.out / f"{video}.{options.format}" if options.out else None
        if target and target.exists():
            continue
        try:
            transcript = api.fetch(video, languages=[each.strip() for each in options.languages.split(",") if each.strip()])
        except (library.YouTubeTranscriptApiException, RequestException, ParseError, FallbackError) as error:
            failed += 1
            reason = error.cause if isinstance(error, library.CouldNotRetrieveTranscript) else str(error)
            print(f"{video}: {type(error).__name__}: {str(reason).strip().splitlines()[0]}", file=sys.stderr)
            continue
        text = FORMATS[options.format]().format_transcript(transcript)
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(f"{target.suffix}.part")
            partial.write_text(text, encoding="utf-8")
            partial.replace(target)
            print(f"{video}: {len(transcript)} lines, {transcript.language_code}, {'API' if isinstance(transcript, FallbackTranscript) else 'YouTube, free'}", file=sys.stderr)
        else:
            print(text)
    print(f"{api.direct} from YouTube (free), {api.through_api} through the API, {failed} without a transcript. Charged ${api.spent}.", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
