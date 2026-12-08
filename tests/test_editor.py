import shutil
import subprocess

import pytest

from yt_dl import cli
from yt_dl.editor import _probe, cut, join, parse_range, parse_time

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.mark.parametrize(
    "text,seconds",
    [("87", 87), ("1:27", 87), ("1:02:03", 3723), ("1m27s", 87), ("1p27s", 87), ("2m", 120)],
)
def test_parse_time(text, seconds):
    assert parse_time(text) == seconds


@pytest.mark.parametrize("text", ["", "abc", "1:2:3:4"])
def test_parse_time_rejects(text):
    with pytest.raises(ValueError):
        parse_time(text)


def test_parse_range():
    assert parse_range("1:27-3:30") == (87, 210)
    assert parse_range("1:27-") == (87, None)
    assert parse_range("-30") == (0, 30)
    for bad in ("1:27", "30-10"):
        with pytest.raises(ValueError):
            parse_range(bad)


def _clip(path, seconds, size="320x240"):
    subprocess.run(
        [
            "ffmpeg", "-loglevel", "error",
            "-f", "lavfi", "-i", f"testsrc=size={size}:duration={seconds}",
            "-f", "lavfi", "-i", f"sine=duration={seconds}",
            "-shortest", str(path),
        ],
        check=True,
    )
    return path


@needs_ffmpeg
def test_cut_one_and_two_parts(tmp_path):
    source = _clip(tmp_path / "a.mp4", 6)
    one = cut(source, [(2.0, None)], tmp_path / "out")
    two = cut(source, [(0.0, 1.0), (3.0, 5.0)], tmp_path / "out")
    assert _probe(one)["duration"] == pytest.approx(4, abs=0.3)
    assert _probe(two)["duration"] == pytest.approx(3, abs=0.3)
    assert source.exists()


@needs_ffmpeg
def test_join_different_sizes(tmp_path):
    a = _clip(tmp_path / "a.mp4", 2)
    b = _clip(tmp_path / "b.mp4", 3, size="640x360")
    out = join([str(a), str(b)], tmp_path)
    info = _probe(out)
    assert info["duration"] == pytest.approx(5, abs=0.3)
    assert (info["video"]["width"], info["video"]["height"]) == (320, 240)


@needs_ffmpeg
def test_cli_cut_past_end(tmp_path, capsys):
    source = _clip(tmp_path / "a.mp4", 2)
    with pytest.raises(SystemExit):
        cli.main([str(source), "--cut", "10-", "--output", str(tmp_path)])
    assert "past the end" in capsys.readouterr().out


@needs_ffmpeg
def test_never_overwrites_and_handles_silent_video(tmp_path):
    source = tmp_path / "silent.mp4"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi",
         "-i", "testsrc=size=320x240:duration=4:rate=60", str(source)],
        check=True,
    )
    first = cut(source, [(0.0, 1.0), (2.0, 3.0)], tmp_path)
    second = cut(source, [(0.0, 1.0), (2.0, 3.0)], tmp_path)
    assert first != second and first.exists() and second.exists()
    assert _probe(second)["video"]["avg_frame_rate"] == "60/1"
    with pytest.raises(ValueError):
        join([str(source), str(_clip(tmp_path / "a.mp4", 1))], tmp_path)


@needs_ffmpeg
def test_rotated_video_stays_portrait(tmp_path):
    flat = _clip(tmp_path / "flat.mp4", 1)
    turned = tmp_path / "turned.mp4"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-display_rotation", "90",
         "-i", str(flat), "-c", "copy", str(turned)],
        check=True,
    )
    video = _probe(join([str(turned), str(turned)], tmp_path))["video"]
    assert (video["width"], video["height"]) == (240, 320)


@needs_ffmpeg
def test_cli_cut_to_mp3(tmp_path):
    source = _clip(tmp_path / "a.mp4", 3)
    cli.main([str(source), "--cut", "1-", "--format", "mp3", "--output", str(tmp_path)])
    assert (tmp_path / "a (cut 0m01s-end).mp3").exists()
