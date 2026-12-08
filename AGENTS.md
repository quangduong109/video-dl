# yt-dl: notes for agents

CLI that downloads (yt-dlp), cuts and joins (ffmpeg) and uploads to YouTube.
User-facing usage is in `README.md`. This repo is **public**: no video links,
personal paths, names or credentials in files or commit messages.

## Layout

| File | Job |
|---|---|
| `src/yt_dl/cli.py` | Arguments and the download → cut → upload flow |
| `src/yt_dl/downloader.py`, `sites.py`, `batch.py` | yt-dlp wrapper |
| `src/yt_dl/editor.py` | Cut, join, fades, encoding |
| `src/yt_dl/snap.py` | Audio analysis for cut points and joins |
| `src/yt_dl/upload.py` | YouTube Data API, OAuth desktop login |

Open work: `docs/BACKLOG.md`. History and reasons: `docs/worklog/`.

## Working here

- `python -m pytest -q`. Editor tests build their own media with ffmpeg and
  never touch the network; keep it that way.
- The installed `yt-dl` is an editable install of the **main checkout**, so a
  change is live for the user only after it is merged into `main`. After a new
  dependency, run `pip install -e ".[upload]"` from the main checkout.
- Change files in a worktree, get a review, then fast-forward `main` and push.

## Design decisions

- **Cut output is always re-encoded** to H.264/AAC MP4: YouTube downloads are
  often AV1, which older phones and TVs cannot play, and re-encoding makes cuts
  frame accurate.
- **Cut points follow the music** (`snap`): the strongest change in sound within
  ±2s, then the next beat for a start point. Hard cuts at typed seconds left the
  tail of the previous verse. `--exact` turns this off.
- **Joins follow the beat** (`align`): the end of a part moves by up to 0.7s so
  the onsets after it line up with the onsets of the next part.
- Only the outer ends of a video fade; joins get 20 ms to avoid clicks. Long
  fades at joins made an audible dip.
- Outputs never overwrite an existing file.
- **Upload** is `unlisted` by default and refuses playlists and non-video files.

## Gotchas

- Nothing here can be judged by ear by an agent. Check numbers (a section that
  repeats gives a known right answer for `align`), then have the user listen.
- Never run `--upload` to test: with a saved login it publishes for real.
- Installing the Google libraries can upgrade shared packages in a global Python.
  Check `pip check` afterwards.
- Google's libraries warn about Python 3.10; `upload.py` filters that warning.
- Upload setup: the OAuth app stays in **Testing** with the owner as a test user
  (publishing needs a homepage and privacy policy), so the login expires every
  7 days. Files live in `~/.config/yt-dl/`.
- Unverified API projects can upload unlisted videos since 2026-11-02 (YouTube
  API revision history); before that they were locked to private.
- YouTube "HTTP 403" usually means yt-dlp is out of date.
- yt-dlp may warn that JS challenge solving failed; downloads still worked.
  Enabling `--remote-components` fetches outside code: the user's decision.
