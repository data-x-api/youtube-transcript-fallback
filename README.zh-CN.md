# youtube-transcript-api 报 RequestBlocked / IpBlocked：服务器上取不到 YouTube 字幕怎么办

[English](README.md) | 简体中文

[youtube-transcript-api](https://github.com/jdepoix/youtube-transcript-api) 在自己电脑上好好的，放到阿里云、AWS、GitHub Actions、Colab 就报 `RequestBlocked` 或 `IpBlocked`，因为 YouTube 把大多数云服务器的地址都拦了。这个包就是那个库，多了一条路：每条字幕照样先直接向 YouTube 要，**不花钱**；只有被拦的那几条才走接口，**一条 $0.002，1,000 条 $2**。不用买代理、不用换 IP，不用 Cookie，不开浏览器。

只改一行：

```diff
- from youtube_transcript_api import YouTubeTranscriptApi
+ from youtube_transcript_fallback import YouTubeTranscriptApi

  transcript = YouTubeTranscriptApi().fetch("dQw4w9WgXcQ")
```

```bash
pip install https://github.com/data-x-api/youtube-transcript-fallback/archive/refs/heads/main.tar.gz
export DATAXAPI_API_KEY=dx_...    # 注册送 $0.10 试用，约 50 份字幕，不用绑卡
```

[拿 Key](https://dataxapi.com/zh/signin/?button=gh-youtube-transcript-fallback)。没设 Key 时和原来一模一样：该报什么错还报什么错。

## 返回什么

还是那个库自己的 `FetchedTranscript`，每句的文字、时间和导出格式都不变，其余代码不用动。

```python
from youtube_transcript_fallback import YouTubeTranscriptApi, FallbackTranscript

api = YouTubeTranscriptApi(max_spend=1)          # 走接口最多花 $1
for video_id in ["dQw4w9WgXcQ", "aircAruvnKk", "8jPQjjsBbIc"]:
    transcript = api.fetch(video_id, languages=["zh-Hans", "en"])
    print(video_id, len(transcript), "走接口" if isinstance(transcript, FallbackTranscript) else "直接取到，免费")

print(api.direct, "条免费，", api.through_api, "条走接口，花了 $", api.spent)
```

## 同样 10 个视频，两边各跑一次

2026-12-25，在 GitHub 自己提供的机器上，只用 youtube-transcript-api 取 10 个知名视频的字幕：第 1 个取到，后面 9 个都报 `RequestBlocked`。[运行记录是公开的](https://github.com/data-x-api/youtube-transcript-fallback/actions/workflows/blocked.yml)。

| 10 个视频 | 取到 | 被拦 | 没有要的语言 | 花费 |
|---|---:|---:|---:|---:|
| 在 GitHub 的机器上直接取 | 1 | 9 | 0 | 免费 |
| 同样 10 个走接口 | 9 | 0 | 1 | $0.018 |

## 每个错误是什么意思

| 错误 | 是什么 | 会不会走接口 |
|---|---|---|
| `RequestBlocked`、`IpBlocked` | YouTube 不理这个地址：云服务器的，或者要得太多的 | 会 |
| `PoTokenRequired` | YouTube 要求这次请求带来源证明 | 会 |
| `YouTubeRequestFailed`，多是 429 或 403 | 请求太多，或被拒绝 | 会 |
| `YouTubeDataUnparsable`、`ParseError: no element found` | YouTube 回了空页或别的页，多半也是地址被拦 | 会 |
| `TranscriptsDisabled` | 视频没有字幕；在被拦的服务器上，这句可能不对 | 加 `when_disabled=True` 才会 |
| `NoTranscriptFound` | 有字幕，但没有你要的语言 | 不会，也不花钱 |
| `VideoUnavailable`、`AgeRestricted`、`InvalidVideoId` | 视频本身的问题 | 不会 |

## 别的办法，先试不花钱的

1. **放在家里的电脑上跑。** 家用宽带很少被拦。只取一次、几百条的，不用设 Key，用原来的库就行。
2. **慢一点。** 自己的地址因为要得太多被拦，停一阵，再一条一条取。
3. **升级。** `pip install -U youtube-transcript-api`。1.0 以前的写法是 `get_transcript`、`list_transcripts`，旧版本会因为别的原因失败。
4. **会轮换的住宅代理**，那个库用 `proxy_config` 支持。有用，按流量收费；固定的、机房的代理过一阵又会被拦。Cookie 目前没用：那个库的说明里写着 YouTube 改版后 Cookie 登录已经失效。

每天在服务器上跑，或者没人愿意管代理的，用这个包。

## 命令行

```bash
youtube-transcript-fallback dQw4w9WgXcQ --languages en                      # 打印文字
youtube-transcript-fallback videos.txt --format srt --out 字幕               # 一条一个文件，断了再跑接着来
uvx --from https://github.com/data-x-api/youtube-transcript-fallback/archive/refs/heads/main.tar.gz youtube-transcript-fallback "https://youtu.be/aircAruvnKk" --languages zh-Hans,en --max-spend 0.5
```

格式有 `txt`、`srt`、`vtt`、`json`。视频编号、`watch`、`shorts`、`live`、`youtu.be` 的链接都认。

## 常见问题

### 国内服务器打不开 YouTube，能用吗？

能。直接取连不上，最多等 20 秒就改走接口，之后 15 分钟内的都直接走接口。服务器能访问 `api.dataxapi.com` 就行。

### 想要一个频道全部视频的字幕？

用 [bulk-video-transcripts](https://github.com/data-x-api/bulk-video-transcripts)：给频道主页，取最近 N 条，也支持 TikTok、抖音、B 站、小红书。

### 视频没有字幕怎么办？

这个包只取 YouTube 已有的字幕（包括自动生成的），没有的取不到，也不收费。

### 不写 Python，能直接调接口吗？

能，它用的就是这个：[YouTube 视频字幕接口](https://dataxapi.com/zh/apis/youtube/videos/transcript/get/?ref=gh-youtube-transcript-fallback)，一次 $0.002。搜索、评论、频道的接口在 [youtube-api](https://github.com/data-x-api/youtube-api)。

## 说明

由 [DataXAPI](https://dataxapi.com/zh/?ref=gh-youtube-transcript-fallback) 制作，接口也是我们的。和 YouTube、youtube-transcript-api 的作者没有关系。Key 只发给 `api.dataxapi.com`。MIT 许可证，有问题[提 issue](https://github.com/data-x-api/youtube-transcript-fallback/issues)。
