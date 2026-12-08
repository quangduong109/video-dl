# yt-dl

A simple CLI tool to download videos from YouTube, Facebook, and 1000+ other sites — or extract audio as MP3.

Built with Python and [yt-dlp](https://github.com/yt-dlp/yt-dlp).

## Prerequisites

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/) — required for downloading and converting media
- [deno](https://deno.com/) — required by yt-dlp **for YouTube extraction only** (not needed for Facebook or other sites)

### Install prerequisites (macOS)

```bash
brew install ffmpeg
curl -fsSL https://deno.land/install.sh | sh
```

## Install

```bash
git clone https://github.com/quangduong109/video-dl.git
cd video-dl
pip install -e .
```

## Usage

```bash
# Download video (default) to ./downloads
yt-dl https://www.youtube.com/watch?v=VIDEO_ID

# Download as MP3
yt-dl https://www.youtube.com/watch?v=VIDEO_ID --format mp3

# Custom output directory
yt-dl https://www.youtube.com/watch?v=VIDEO_ID --output ~/videos

# Download a playlist
yt-dl https://www.youtube.com/playlist?list=PLAYLIST_ID

# Batch download from a text file (one URL per line)
yt-dl --batch urls.txt

# Batch download as MP3
yt-dl --batch urls.txt --format mp3
```

Files are saved as `Title [video-id].ext`. YouTube video and audio streams are
merged into MP4 at the best available quality (which may use the VP9 or AV1 codec).

## Cut and join

`--cut START-END` keeps one part of a video. Times can be written as `87`,
`1:27` or `1m27s`; leave END empty to keep everything to the end.

```bash
# Download, then drop the first 1m27s
yt-dl https://www.youtube.com/watch?v=VIDEO_ID --cut 1:27-

# Cut a file you already have
yt-dl "downloads/video.mp4" --cut 1:27-3:30

# Keep two parts and join them
yt-dl "downloads/video.mp4" --cut 0:10-0:40 --cut 2:00-2:30

# Make a song longer. START to the chorus, then again from START to END
yt-dl "downloads/video.mp4" --cut 1:27-2:30 --cut 1:27-3:24
# ...or play it through, then repeat from the chorus
yt-dl "downloads/video.mp4" --cut 1:27-3:24 --cut 2:30-3:24

# Join whole files, in order
yt-dl --join part1.mp4 part2.mp4
```

Cut points follow the music: if the sound changes within 2 seconds of the time
you give (a new verse, the end of a song), the cut moves there, starting on a
beat. The finished video fades in and out; joins between parts stay tight. At each
join the first part's end moves by up to 0.7s so the next part comes in on the
beat. The printed "beat match" says how alike the two sides are: listen to any
join that scores low. The moved times are printed. Add `--exact`
to cut at precisely the given times.

The original file is kept. Cut and joined videos are re-encoded to H.264/AAC
MP4, which plays on phones and TVs; this takes a little while.

## Upload to YouTube

`--upload` sends the result to your own channel and prints a link to share.

```bash
pip install -e ".[upload]"          # once

yt-dl "video.mp4" --upload --title "Bài tập cho mẹ"
yt-dl "video.mp4" --cut 1:27- --upload
```

Videos are **unlisted** by default: anyone with the link can watch, but they are
not listed or searchable. Change it with `--privacy private|public`. Only upload
videos you have the right to share; YouTube may flag or block other people's
content.

One-time setup:

1. Create a project at <https://console.cloud.google.com/>.
2. APIs & Services > Library > enable **YouTube Data API v3**.
3. Google Auth Platform: set up the app (External), then under Audience >
   **Test users** add your own Google account. Leave the app in **Testing**
   (publishing it needs a homepage and a privacy policy). The login then expires
   every 7 days, and the next upload simply asks you to sign in again.
4. Clients > Create client > **Desktop app** > download the JSON.
5. Save it as `~/.config/yt-dl/client_secret.json`.

The first upload opens a browser to sign in (Google warns that the app is
unverified; it is your own). The login is kept in `~/.config/yt-dl/token.json`;
keep both files private.

## Login popups and cookies

Public videos need no login. On macOS, `--cookies-from-browser chrome` makes
Keychain ask for your password to unlock "Chrome Safe Storage", so use it only
for private or restricted videos. A `cookies.txt` file grants access to your
account: keep it private.

## Facebook

Download Facebook videos at the best quality available. Public videos work
without login; HD / private / restricted videos need cookies.

```bash
# Public Facebook video (best available quality, no login)
yt-dl https://www.facebook.com/watch?v=VIDEO_ID

# fb.watch short links work too
yt-dl https://fb.watch/ABC123/

# HD or private video — read cookies from your browser
yt-dl https://www.facebook.com/watch?v=VIDEO_ID --cookies-from-browser chrome

# Or use a Netscape cookies.txt file
yt-dl https://www.facebook.com/watch?v=VIDEO_ID --cookies cookies.txt
```

> **Tip:** `--cookies-from-browser` supports `chrome`, `firefox`, `safari`,
> `edge`, and `brave`. Using cookies is the reliable way to get true HD quality.

## Options

| Flag        | Default       | Description                              |
|-------------|---------------|------------------------------------------|
| `url`       | —             | Video URL (YouTube, Facebook, or other yt-dlp-supported site) |
| `--format`  | `video`       | Output format: `video` or `mp3`          |
| `--output`  | `./downloads` | Output directory                         |
| `--batch`   | —             | Path to a text file with URLs            |
| `--cut`     | —             | `START-END` to keep; repeat to join parts |
| `--exact`   | off           | Do not move cut points to the music      |
| `--join`    | —             | Local files to join, in order            |
| `--upload`  | off           | Upload the result to YouTube             |
| `--title`   | file name     | YouTube title                            |
| `--privacy` | `unlisted`    | `unlisted`, `private` or `public`        |
| `--cookies` | —             | Path to a Netscape `cookies.txt` (HD/private videos) |
| `--cookies-from-browser` | — | `chrome\|firefox\|safari\|edge\|brave` |

## Batch File Format

One URL per line. Lines starting with `#` are ignored.

```
# My favorite videos
https://www.youtube.com/watch?v=abc123
https://www.youtube.com/watch?v=def456
```

## License

MIT
