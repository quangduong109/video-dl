"""Cut and join media files with ffmpeg."""

import json
import re
import subprocess
from pathlib import Path

from .snap import align, snap

FADE_IN, FADE_OUT = 0.15, 0.8
JOIN_FADE = 0.02  # just enough to avoid a click where two parts meet

Range = tuple[float, float | None]

_UNITS = re.compile(r"(?:(\d+)h)?(?:(\d+)[mp])?(?:(\d+(?:\.\d+)?)s?)?")
_CLOCK = re.compile(r"(?:(?:\d+:)?\d+:)?\d+(?:\.\d+)?")


def parse_time(text: str) -> float:
    """Seconds from '87', '1:27', '1:02:03' or '1m27s' ('p' also means minutes)."""
    value = text.strip().lower()
    if _CLOCK.fullmatch(value):
        seconds = 0.0
        for part in value.split(":"):
            seconds = seconds * 60 + float(part)
        return seconds
    match = _UNITS.fullmatch(value)
    if value and match:
        hours, minutes, seconds = (float(g or 0) for g in match.groups())
        return hours * 3600 + minutes * 60 + seconds
    raise ValueError(f"invalid time: {text!r}")


def parse_range(text: str) -> Range:
    """'START-END' to seconds. An empty END means 'until the end'."""
    start_text, sep, end_text = text.partition("-")
    if not sep:
        raise ValueError(f"expected START-END, got {text!r}")
    start = parse_time(start_text) if start_text.strip() else 0.0
    end = parse_time(end_text) if end_text.strip() else None
    if end is not None and end <= start:
        raise ValueError(f"end must be after start: {text!r}")
    return start, end


def _probe(path: Path) -> dict:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-of", "json",
            "-show_entries",
            "format=duration:stream=codec_type,width,height,avg_frame_rate"
            ":stream_disposition=attached_pic:stream_side_data=rotation",
            str(path),
        ],
        check=True, capture_output=True, text=True,
    ).stdout
    data = json.loads(out)
    video = next(
        (
            s for s in data["streams"]
            if s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if video:
        # ffmpeg auto-rotates on decode, so report the size as it is displayed.
        rotation = next(
            (d["rotation"] for d in video.get("side_data_list", []) if "rotation" in d), 0
        )
        if int(rotation) % 180:
            video["width"], video["height"] = video["height"], video["width"]
    return {
        "duration": float(data["format"]["duration"]),
        "video": video,
        "audio": any(s["codec_type"] == "audio" for s in data["streams"]),
    }


def has_video(path: str | Path) -> bool:
    """True for a real video file (cover art and unreadable files do not count)."""
    try:
        return _probe(Path(path))["video"] is not None
    except (subprocess.CalledProcessError, KeyError, ValueError):
        return False


def _label(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}m{secs:02d}s"


def _output_path(source: Path, output_dir: Path, tag: str, ext: str) -> Path:
    # Filesystems cap names at 255 bytes; leave room for the tag.
    stem = source.stem.encode()[:180].decode(errors="ignore")
    output_dir.mkdir(parents=True, exist_ok=True)
    out = output_dir / f"{stem} ({tag}){ext}"
    number = 2
    while out.exists():
        out = output_dir / f"{stem} ({tag}) {number}{ext}"
        number += 1
    return out


def _render(
    clips: list[tuple[Path, float, float | None]],
    out: Path,
    size: tuple[int, int] | None,
    fps: str,
    audio: bool,
    fades: list[str] | None = None,
) -> None:
    """Encode the clips, in order, into one file. size=None means audio only."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-n"]
    for path, start, end in clips:
        cmd += ["-ss", str(start)]
        if end is not None:
            cmd += ["-to", str(end)]
        cmd += ["-i", str(path)]

    if len(clips) > 1:
        chains, pads = [], ""
        for i in range(len(clips)):
            if size:
                w, h = size
                chains.append(
                    f"[{i}:V:0]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                    f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}[v{i}]"
                )
                pads += f"[v{i}]"
            if audio:
                chains.append(
                    f"[{i}:a:0]aformat=sample_rates=48000:channel_layouts=stereo"
                    + (f",{fades[i]}" if fades else "")
                    + f"[a{i}]"
                )
                pads += f"[a{i}]"
        streams = f"v={int(bool(size))}:a={int(audio)}"
        streams += ("[v]" if size else "") + ("[a]" if audio else "")
        chains.append(f"{pads}concat=n={len(clips)}:{streams}")
        cmd += ["-filter_complex", ";".join(chains)]
        if size:
            cmd += ["-map", "[v]"]
        if audio:
            cmd += ["-map", "[a]"]
    elif size:
        # H.264 needs even dimensions.
        cmd += ["-map", "0:V:0", "-map", "0:a:0?"]
        cmd += ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
    else:
        cmd += ["-map", "0:a:0"]

    if fades and audio and len(clips) == 1:
        cmd += ["-af", fades[0]]

    if size:
        cmd += [
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
        ]
    else:
        cmd += ["-c:a", "libmp3lame", "-q:a", "0"]
    try:
        subprocess.run([*cmd, str(out)], check=True)
    except (subprocess.CalledProcessError, KeyboardInterrupt):
        out.unlink(missing_ok=True)  # don't leave a broken file behind
        raise


def _target(info: dict, audio_only: bool) -> tuple[str, tuple[int, int] | None]:
    video = info["video"]
    if audio_only and not info["audio"]:
        raise ValueError("there is no audio to extract")
    if audio_only or not video:
        return ".mp3", None
    return ".mp4", (video["width"] // 2 * 2, video["height"] // 2 * 2)


def _frame_rate(info: dict) -> str:
    rate = (info["video"] or {}).get("avg_frame_rate", "0/0")
    return "30" if rate.startswith("0") else rate


def _snap_range(source: Path, wanted: Range, duration: float) -> Range:
    """Move both ends to musical changes. The file's own ends stay put."""
    start, end = wanted
    if end is not None:
        end = min(end, duration)
    new_start = snap(source, start, is_start=True) if start > 0 else start
    new_end = end
    if end is not None and end < duration:
        new_end = snap(source, end, is_start=False)
    old_length = (duration if end is None else end) - start
    new_length = (duration if new_end is None else new_end) - new_start
    if new_length < old_length / 2:  # both ends caught the same change
        return start, end
    for old, new in ((start, new_start), (end, new_end)):
        if old is not None and abs(new - old) >= 0.05:
            print(f"  Cut point moved to the music: {old:.2f}s -> {new:.2f}s")
    return new_start, new_end


def _align_joins(source: Path, ranges: list[Range]) -> list[Range]:
    """Move the end of each part so the next part comes in on the beat."""
    result = list(ranges)
    for i in range(len(result) - 1):
        start, end = result[i]
        enter = result[i + 1][0]
        # A jump shorter than the search range would just be undone.
        if end is None or abs(end - enter) < 1.5:
            continue
        new_end, match = align(source, end, enter)
        if not match or new_end <= start:
            print(f"  Join {i + 1}: no clear beat to match, listen to this one.")
            continue
        print(f"  Join {i + 1}: {end:.2f}s -> {new_end:.2f}s, beat match {match:.0%}")
        result[i] = (start, new_end)
    return result


def _fades(ranges: list[Range], duration: float) -> list[str]:
    """Soft start and ending for the whole video; joins between parts stay tight."""
    filters = []
    for i, (start, end) in enumerate(ranges):
        length = (duration if end is None else end) - start
        fade_in = min(FADE_IN if i == 0 else JOIN_FADE, length / 2)
        fade_out = min(FADE_OUT if i == len(ranges) - 1 else JOIN_FADE, length / 2)
        filters.append(
            f"afade=t=in:d={fade_in:.3f},"
            f"afade=t=out:st={length - fade_out:.3f}:d={fade_out:.3f}"
        )
    return filters


def cut(
    source: str | Path,
    ranges: list[Range],
    output_dir: str | Path,
    audio_only: bool = False,
    exact: bool = False,
) -> Path:
    """Keep the given ranges of source, joined in order, as a new file."""
    source = Path(source)
    info = _probe(source)
    for start, _ in ranges:
        if start >= info["duration"]:
            raise ValueError(
                f"start {_label(start)} is past the end "
                f"({_label(info['duration'])}) of {source.name}"
            )
    ext, size = _target(info, audio_only)
    smart = info["audio"] and not exact
    if smart:
        ranges = [_snap_range(source, r, info["duration"]) for r in ranges]
        ranges = _align_joins(source, ranges)
    tag = "cut " + "+".join(
        f"{_label(s)}-{_label(e) if e is not None else 'end'}" for s, e in ranges
    )
    if len(tag) > 60:
        tag = f"cut {len(ranges)} parts"
    out = _output_path(source, Path(output_dir), tag, ext)
    clips = [(source, s, e) for s, e in ranges]
    # _snap_range has already limited every end to the file's length.
    fades = _fades(ranges, info["duration"]) if smart else None
    _render(clips, out, size, _frame_rate(info), info["audio"], fades)
    print(f"\n  Saved: {out}")
    return out


def join(sources: list[str], output_dir: str | Path, audio_only: bool = False) -> Path:
    """Join whole files, in order. The first file sets the picture size."""
    paths = [Path(s) for s in sources]
    infos = [_probe(p) for p in paths]
    ext, size = _target(infos[0], audio_only)
    if not audio_only and any(bool(i["video"]) != bool(size) for i in infos):
        raise ValueError("cannot join video files with audio-only files")
    audio = infos[0]["audio"]
    if any(i["audio"] != audio for i in infos):
        raise ValueError("cannot join files with sound and files without sound")
    out = _output_path(paths[0], Path(output_dir), "joined", ext)
    clips = [(p, 0.0, None) for p in paths]
    _render(clips, out, size, _frame_rate(infos[0]), audio)
    print(f"\n  Saved: {out}")
    return out
