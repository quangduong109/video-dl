# 2026-12-08: cut, join and upload

Goal: prepare dance practice videos (trim the intro, make one-round and
full-length versions, lengthen songs) and share them by link.

## Done

1. `--cut START-END` (repeatable) and `--join` (`813d32e`).
2. Cut points follow the music, with `--exact` to opt out (`b9b832f`).
3. `--upload`, `--title`, `--privacy` (`58d2a15`, setup docs `0bc3d99`).
4. No volume dip at joins (`5f623c2`).
5. Joins line up with the beat (`3fa79e3`).

## Verified

- Cut videos decode cleanly as 1080p H.264.
- A start point chosen by `snap` was confirmed by the user by ear.
- Two real uploads worked; the unlisted links opened without logging in.
- On a song with a repeating section, `align` brought different starting guesses
  to the same position in the bar (match about 74% at the true repeat, 40-45%
  between unlike sections).

## Not verified

- How beat-matched joins sound to a listener.
- The re-login after the 7-day token expiry.
