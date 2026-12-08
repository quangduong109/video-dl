"""Cut and join media files with ffmpeg."""

import json
import re
import subprocess
from pathlib import Path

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
            "format=duration:stream=codec_type,width,height:stream_disposition=attached_pic",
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
    return {"duration": float(data["format"]["duration"]), "video": video}


def _label(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}m{secs:02d}s"


def _output_path(source: Path, output_dir: Path, tag: str, ext: str) -> Path:
    # Filesystems cap names at 255 bytes; leave room for the tag.
    stem = source.stem.encode()[:180].decode(errors="ignore")
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{stem} ({tag}){ext}"


def _render(
    clips: list[tuple[Path, float, float | None]],
    out: Path,
    size: tuple[int, int] | None,
) -> None:
    """Encode the clips, in order, into one file. size=None means audio only."""
    if any(out.resolve() == path.resolve() for path, _, _ in clips):
        raise ValueError(f"output would overwrite an input: {out}")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y"]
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
                    f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[v{i}]"
                )
                pads += f"[v{i}]"
            chains.append(
                f"[{i}:a:0]aformat=sample_rates=48000:channel_layouts=stereo[a{i}]"
            )
            pads += f"[a{i}]"
        streams = "v=1:a=1[v][a]" if size else "v=0:a=1[a]"
        chains.append(f"{pads}concat=n={len(clips)}:{streams}")
        cmd += ["-filter_complex", ";".join(chains)]
        if size:
            cmd += ["-map", "[v]"]
        cmd += ["-map", "[a]"]
    elif size:
        # H.264 needs even dimensions.
        cmd += ["-map", "0:V:0", "-map", "0:a:0?"]
        cmd += ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
    else:
        cmd += ["-map", "0:a:0"]

    if size:
        cmd += [
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
        ]
    else:
        cmd += ["-c:a", "libmp3lame", "-q:a", "0"]
    subprocess.run([*cmd, str(out)], check=True)


def _target(info: dict) -> tuple[str, tuple[int, int] | None]:
    video = info["video"]
    if not video:
        return ".mp3", None
    return ".mp4", (video["width"] // 2 * 2, video["height"] // 2 * 2)


def cut(source: str | Path, ranges: list[Range], output_dir: str | Path) -> Path:
    """Keep the given ranges of source, joined in order, as a new file."""
    source = Path(source)
    info = _probe(source)
    for start, _ in ranges:
        if start >= info["duration"]:
            raise ValueError(
                f"start {_label(start)} is past the end "
                f"({_label(info['duration'])}) of {source.name}"
            )
    ext, size = _target(info)
    tag = "cut " + "+".join(
        f"{_label(s)}-{_label(e) if e is not None else 'end'}" for s, e in ranges
    )
    if len(tag) > 60:
        tag = f"cut {len(ranges)} parts"
    out = _output_path(source, Path(output_dir), tag, ext)
    _render([(source, s, e) for s, e in ranges], out, size)
    print(f"\n  Saved: {out}")
    return out


def join(sources: list[str], output_dir: str | Path) -> Path:
    """Join whole files, in order. The first file sets the picture size."""
    paths = [Path(s) for s in sources]
    infos = [_probe(p) for p in paths]
    ext, size = _target(infos[0])
    if any(bool(i["video"]) != bool(size) for i in infos):
        raise ValueError("cannot join video files with audio-only files")
    out = _output_path(paths[0], Path(output_dir), "joined", ext)
    _render([(p, 0.0, None) for p in paths], out, size)
    print(f"\n  Saved: {out}")
    return out
