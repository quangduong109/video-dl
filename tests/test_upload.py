import stat
from pathlib import Path

import pytest

from yt_dl import cli, upload as up


def test_title_is_cleaned_and_limited():
    assert up.video_title(Path("Mẹ <tập>.mp4")) == "Mẹ tập"
    assert up.video_title(Path("a.mp4"), "x" * 150) == "x" * 100


def test_token_is_private(tmp_path):
    token = tmp_path / "sub" / "token.json"
    up._save_token(token, "{}")
    assert stat.S_IMODE(token.stat().st_mode) == 0o600


@pytest.fixture
def uploads(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "check_upload_ready", lambda: None)
    monkeypatch.setattr(cli, "has_video", lambda path: not str(path).endswith(".mp3"))
    monkeypatch.setattr(cli, "upload", lambda *a: calls.append(a))
    return calls


def test_upload_local_file(tmp_path, uploads, monkeypatch):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(cli, "download", lambda *a: pytest.fail("must not download"))
    cli.main([str(video), "--upload", "--title", "Hi"])
    assert uploads == [(str(video), "Hi", "unlisted")]


def test_upload_after_download(uploads, monkeypatch):
    monkeypatch.setattr(cli, "download", lambda *a, **k: ["got.mp4"])
    cli.main(["https://youtu.be/abc", "--upload", "--privacy", "private"])
    assert uploads == [("got.mp4", None, "private")]


@pytest.mark.parametrize(
    "extra",
    [["--upload", "--format", "mp3"], ["--title", "x"], ["--upload", "--batch", "u.txt"]],
)
def test_upload_rejects_bad_combinations(extra, uploads):
    with pytest.raises(SystemExit):
        cli.main(["a.mp4", *extra])
    assert uploads == []


def test_missing_setup_explains_how(tmp_path, monkeypatch):
    pytest.importorskip("googleapiclient")
    pytest.importorskip("google_auth_oauthlib")
    monkeypatch.setattr(up, "CONFIG_DIR", tmp_path)
    with pytest.raises(ValueError, match="client_secret.json"):
        up.check_upload_ready()


@pytest.mark.parametrize("files", [["a.mp4", "b.mp4"], [], ["song.mp3"]])
def test_never_uploads_playlists_or_audio(files, uploads, monkeypatch):
    def fake_download(*a, single):
        assert single
        return files

    monkeypatch.setattr(cli, "download", fake_download)
    with pytest.raises(SystemExit):
        cli.main(["https://youtu.be/abc?list=x", "--upload"])
    assert uploads == []


def test_failed_upload_says_how_to_retry(uploads, monkeypatch, capsys):
    def offline(*a):
        raise OSError("network is down")

    monkeypatch.setattr(cli, "upload", offline)
    monkeypatch.setattr(cli, "download", lambda *a, **k: ["got.mp4"])
    with pytest.raises(SystemExit):
        cli.main(["https://youtu.be/abc", "--upload"])
    assert 'yt-dl "got.mp4" --upload' in capsys.readouterr().out
