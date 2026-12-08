from pathlib import Path

import pytest
import yt_dlp

from yt_dl.batch import download_batch
from yt_dl.cli import main
from yt_dl.downloader import _needs_cookies, build_ydl_opts


def _fail(*args, **kwargs):
    raise yt_dlp.utils.DownloadError("boom")


def test_youtube_video_is_merged_to_mp4():
    opts = build_ydl_opts("https://youtu.be/abc", "video", Path("out"))
    assert opts["merge_output_format"] == "mp4"


def test_missing_format_does_not_suggest_cookies():
    assert not _needs_cookies(Exception("Requested format is not available"))
    assert _needs_cookies(Exception("This video is not available"))


def test_batch_with_failure_exits_nonzero(tmp_path, monkeypatch):
    urls = tmp_path / "urls.txt"
    urls.write_text("https://youtu.be/abc\n")
    monkeypatch.setattr("yt_dl.batch.download", _fail)
    with pytest.raises(SystemExit) as exc:
        download_batch(str(urls), str(tmp_path))
    assert exc.value.code == 1


def test_cli_download_error_exits_without_traceback(monkeypatch):
    monkeypatch.setattr("yt_dl.cli.download", _fail)
    with pytest.raises(SystemExit) as exc:
        main(["https://youtu.be/abc"])
    assert exc.value.code == 1


def test_video_id_containing_403_does_not_suggest_cookies():
    assert not _needs_cookies(Exception("[facebook] 1234035678: Cannot parse data"))


def test_batch_continues_after_missing_dependency(tmp_path, monkeypatch):
    urls = tmp_path / "urls.txt"
    urls.write_text("https://youtu.be/a\nhttps://youtu.be/b\n")
    seen = []

    def missing_dep(url, *args):
        seen.append(url)
        raise SystemExit(1)

    monkeypatch.setattr("yt_dl.batch.download", missing_dep)
    with pytest.raises(SystemExit):
        download_batch(str(urls), str(tmp_path))
    assert len(seen) == 2
