# youtube-transcript-api RequestBlocked / IpBlocked: keep your code working on AWS, GitHub Actions, Colab and other servers

English | [简体中文](README.zh-CN.md)

[youtube-transcript-api](https://github.com/jdepoix/youtube-transcript-api) works on your laptop and raises `RequestBlocked` or `IpBlocked` once the same code runs in the cloud, because YouTube blocks most addresses of cloud providers. This package is that library with a second way in: every transcript is still fetched from YouTube directly, **free**, and only the ones YouTube blocks are read through an API, at **$0.002 each ($2 per 1,000)**. No proxies to buy or rotate, no cookies, no browser.

One line changes:

```diff
- from youtube_transcript_api import YouTubeTranscriptApi
+ from youtube_transcript_fallback import YouTubeTranscriptApi

  transcript = YouTubeTranscriptApi().fetch("dQw4w9WgXcQ")
```

```bash
pip install https://github.com/data-x-api/youtube-transcript-fallback/archive/refs/heads/main.tar.gz
export DATAXAPI_API_KEY=dx_...    # $0.10 of free trial credit, about 50 transcripts, no card
```

[Get a key](https://dataxapi.com/signin/?button=gh-youtube-transcript-fallback) · [What the errors mean](#what-each-error-means) · [Other fixes](#other-fixes-free-ones-first) · [Command line](#from-the-command-line) · [Questions](#questions)

Without a key nothing changes: the library's own error is raised, as before.

## What you get back

The library's own `FetchedTranscript`, with the same snippets, times and formatters, so the rest of your code stays as it is.

```python
from youtube_transcript_fallback import YouTubeTranscriptApi, FallbackTranscript

api = YouTubeTranscriptApi(max_spend=1)          # never more than $1 through the API
for video_id in ["dQw4w9WgXcQ", "aircAruvnKk", "8jPQjjsBbIc"]:
    transcript = api.fetch(video_id, languages=["en"])
    text = " ".join(snippet.text for snippet in transcript)
    print(video_id, len(text), "API" if isinstance(transcript, FallbackTranscript) else "YouTube, free")

print(api.direct, "free,", api.through_api, "through the API, charged $", api.spent)
```

A LangChain, LlamaIndex or RAG script that calls `YouTubeTranscriptApi().fetch(...)` needs the import changed and nothing else.

| Argument | Default | What it does |
|---|---|---|
| `api_key` | `DATAXAPI_API_KEY` | The key for the API |
| `max_spend` | none | Never spend more than this many US dollars through the API; past it, YouTube's own error is raised again |
| `retry_direct` | `900` | After a block, how many seconds before YouTube is asked directly again. Asking a blocked address for every video only makes each one slower. One dropped connection does not count as a block; two in a row do |
| `when_disabled` | `False` | Also ask the API when the library says `TranscriptsDisabled`, which some blocked servers get for videos that do have captions |

Everything else, `proxy_config` included, goes to the library. `list()` and translations stay the library's own and have no fallback.

## The same ten videos, both ways

On 2026-12-25 we asked for the captions of ten well-known videos from a machine GitHub rents out, with youtube-transcript-api alone. The first one came back; the other nine raised `RequestBlocked`. The [run and its log are public](https://github.com/data-x-api/youtube-transcript-fallback/actions/workflows/blocked.yml), and you can start the same check in a fork.

| Ten videos | Transcripts | Blocked | No captions in the languages asked for | Cost |
|---|---:|---:|---:|---:|
| youtube-transcript-api on a GitHub machine | 1 | 9 | 0 | free |
| The same ten through the API | 9 | 0 | 1 | $0.018 |

## What each error means

| Error | What it is | Goes on through the API |
|---|---|---|
| `RequestBlocked`, `IpBlocked` | YouTube refuses this address: a cloud provider's, or one that asked too much | Yes |
| `PoTokenRequired` | YouTube wants a proof-of-origin token for this request | Yes |
| `YouTubeRequestFailed`, mostly 429 or 403 | Too many requests, or refused | Yes |
| `YouTubeDataUnparsable`, `ParseError: no element found` | YouTube sent an empty or different page, mostly to blocked addresses | Yes |
| `TranscriptsDisabled` | The video has no captions. On a blocked server it can be wrong | With `when_disabled=True` |
| `NoTranscriptFound` | There are captions, in other languages than you asked for | No, and it costs nothing |
| `VideoUnavailable`, `AgeRestricted`, `InvalidVideoId` | The video itself | No |

## Other fixes, free ones first

1. **Run it at home.** A home connection is rarely blocked. A few hundred videos, once, need no fallback: leave the key out and use the library as it is.
2. **Slow down.** If your own address got blocked after many requests, stop for a while and then ask for one video at a time.
3. **Update.** `pip install -U youtube-transcript-api`: before 1.0 the methods were `get_transcript` and `list_transcripts`, and old versions fail for other reasons.
4. **Rotating residential proxies**, which the library supports with `proxy_config`. They work and cost money by the gigabyte; static or datacenter proxies get blocked again. Cookies are not a way around it at present: the library's README says YouTube's changes broke cookie authentication.

When the job runs on a server every day, or nobody wants to look after proxies, use the fallback.

## What it costs

| Videos blocked | Through the API |
|---:|---:|
| 100 | $0.20 |
| 1,000 | $2 |
| 10,000 | $20 |

A transcript YouTube gives you directly is free. A failed call and a video with no captions are not charged. There is no subscription; the smallest top-up is $10 and does not expire. A retry repeats the same request ID, so a dropped connection never pays twice.

## From the command line

```bash
youtube-transcript-fallback dQw4w9WgXcQ                                     # print the text
youtube-transcript-fallback videos.txt --format srt --out transcripts       # one file per video; run again to go on
youtube-transcript-fallback "https://youtu.be/aircAruvnKk" --languages en,es --max-spend 0.5
```

Formats: `txt`, `srt`, `vtt`, `json`. IDs, `watch`, `shorts`, `live` and `youtu.be` links all work. `uvx --from https://github.com/data-x-api/youtube-transcript-fallback/archive/refs/heads/main.tar.gz youtube-transcript-fallback …` runs it without installing.

## Questions

### Why does youtube-transcript-api work locally but not on AWS, Google Cloud, Azure, Render, Vercel or GitHub Actions?

YouTube looks at the address a request comes from and has blocked most of those known to belong to cloud providers. Your code is the same; the address is not. A home connection usually gets through, a server does not.

### How do I fix "YouTube is blocking requests from your IP"?

Wait and slow down if it is your own connection. On a server, change the address (rotating residential proxies) or have the transcript read elsewhere. This package does the second, for the blocked videos only.

### Can I get the transcripts of a whole channel or playlist?

This package takes video IDs. To list a channel's videos and read all their transcripts in one command, use [bulk-video-transcripts](https://github.com/data-x-api/bulk-video-transcripts), which also does TikTok, Douyin, Bilibili and Xiaohongshu.

### What about videos without captions?

There is no text to read, and it is not charged. For speech recognition you need the audio, and a tool such as Whisper.

### Is there a plain HTTP API, for Node, n8n or no code?

Yes, the one this package uses:

```bash
curl -G "https://api.dataxapi.com/v1/youtube/videos/transcript/get" \
  -H "Authorization: Bearer $DATAXAPI_API_KEY" \
  --data-urlencode "id=dQw4w9WgXcQ" --data-urlencode "lang=en"
```

Its parameters and fields: [YouTube video transcript](https://dataxapi.com/apis/youtube/videos/transcript/get/?ref=gh-youtube-transcript-fallback). Search, comments and channels are in [youtube-api](https://github.com/data-x-api/youtube-api).

## Notes

Made by [DataXAPI](https://dataxapi.com/?ref=gh-youtube-transcript-fallback), which runs the API. Not affiliated with YouTube, or with youtube-transcript-api, whose author maintains the library this one builds on. The key is sent to `api.dataxapi.com` only. MIT license. Something wrong? [Open an issue](https://github.com/data-x-api/youtube-transcript-fallback/issues).
