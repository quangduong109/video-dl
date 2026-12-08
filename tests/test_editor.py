import shutil
import subprocess

import pytest

from yt_dl import cli
from yt_dl.editor import _fades, _probe, cut, join, parse_range, parse_time
from yt_dl.snap import align, snap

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


def _two_part_song(path, change):
    """A low tone, then a high beeping one from `change` seconds."""
    subprocess.run(
        ["ffmpeg", "-loglevel", "error",
         "-f", "lavfi", "-i", f"sine=frequency=300:duration={change}",
         "-f", "lavfi", "-i", f"sine=frequency=2000:beep_factor=3:duration={12 - change}",
         "-filter_complex", "[0][1]concat=n=2:v=0:a=1", str(path)],
        check=True,
    )
    return path


@needs_ffmpeg
def test_snap_moves_to_the_change_in_sound(tmp_path):
    song = _two_part_song(tmp_path / "song.wav", 6.0)
    assert snap(song, 5.0, is_start=True) == pytest.approx(6.0, abs=0.45)
    assert snap(song, 7.0, is_start=False) == pytest.approx(6.0, abs=0.2)


@needs_ffmpeg
def test_snap_leaves_unchanging_sound_alone(tmp_path):
    source = _clip(tmp_path / "a.mp4", 12)
    assert snap(source, 5.0, is_start=True) == 5.0


@needs_ffmpeg
def test_cut_follows_music_unless_exact(tmp_path):
    song = _two_part_song(tmp_path / "song.wav", 6.0)
    smart = cut(song, [(5.0, None)], tmp_path)
    exact = cut(song, [(5.0, None)], tmp_path, exact=True)
    assert _probe(smart)["duration"] == pytest.approx(6, abs=0.6)
    assert _probe(exact)["duration"] == pytest.approx(7, abs=0.2)


@needs_ffmpeg
def test_short_range_does_not_collapse(tmp_path):
    song = _two_part_song(tmp_path / "song.wav", 6.0)
    out = cut(song, [(5.0, 7.005)], tmp_path)
    assert _probe(out)["duration"] == pytest.approx(2, abs=0.3)


def test_only_the_outer_ends_fade():
    first, middle, last = _fades([(0, 10), (2, 8), (5, None)], duration=20)
    assert first == "afade=t=in:d=0.150,afade=t=out:st=9.980:d=0.020"
    assert middle == "afade=t=in:d=0.020,afade=t=out:st=5.980:d=0.020"
    assert last == "afade=t=in:d=0.020,afade=t=out:st=14.200:d=0.800"


@needs_ffmpeg
def test_align_puts_the_join_on_the_beat(tmp_path):
    drums = tmp_path / "drums.wav"  # a click every 0.8s
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi",
         "-i", "aevalsrc=random(0)*lt(mod(t\\,0.8)\\,0.05):d=30", str(drums)],
        check=True,
    )
    leave, match = align(drums, 12.3, 1.6)  # 1.6s is exactly on a click
    assert leave % 0.8 == pytest.approx(0, abs=0.03) or leave % 0.8 == pytest.approx(0.8, abs=0.03)
    assert abs(leave - 12.3) <= 0.7
    assert match > 0.8
    assert align(drums, 29.5, 1.6) == (29.5, 0.0)  # nothing left to compare


@needs_ffmpeg
def test_align_ignores_sound_without_a_beat(tmp_path):
    drone = tmp_path / "drone.wav"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi",
         "-i", "sine=frequency=440:duration=40", str(drone)],
        check=True,
    )
    assert align(drone, 20.0, 5.0) == (20.0, 0.0)
    assert align(drone, 25.55, 8.1) == (25.55, 0.0)


@needs_ffmpeg
def test_short_removed_gap_stays_removed(tmp_path):
    source = _clip(tmp_path / "a.mp4", 12)  # unchanging sound: nothing snaps
    out = cut(source, [(0.0, 3.0), (3.6, None)], tmp_path)
    assert _probe(out)["duration"] == pytest.approx(11.4, abs=0.1)
