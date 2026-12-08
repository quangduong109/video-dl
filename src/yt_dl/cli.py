import argparse
import subprocess
from pathlib import Path

import yt_dlp

from .batch import download_batch
from .downloader import check_dependency, download
from .editor import cut, join, parse_range

_BROWSERS = ("chrome", "firefox", "safari", "edge", "brave")


def _range_arg(text: str):
    try:
        return parse_range(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _edit(action) -> None:
    check_dependency("ffmpeg")
    try:
        action()
    except ValueError as e:
        print(f"Error: {e}")
        raise SystemExit(1) from None
    except subprocess.CalledProcessError as e:
        # ffmpeg prints its own message; ffprobe's is captured.
        print(f"Error: {(e.stderr or '').strip() or 'ffmpeg failed'}")
        raise SystemExit(1) from None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="yt-dl",
        description=(
            "Download videos (YouTube, Facebook, and more) "
            "or extract audio as MP3."
        ),
    )
    parser.add_argument(
        "url",
        nargs="?",
        help="Video URL (YouTube, Facebook, or other yt-dlp-supported site)",
    )
    parser.add_argument(
        "--format",
        choices=["video", "mp3"],
        default="video",
        help="Output format (default: video)",
    )
    parser.add_argument(
        "--output",
        default="./downloads",
        help="Output directory (default: ./downloads)",
    )
    parser.add_argument(
        "--batch",
        help="Path to a text file with URLs (one per line)",
    )
    parser.add_argument(
        "--cookies",
        help="Path to a Netscape cookies.txt file (for HD/private videos)",
    )
    parser.add_argument(
        "--cookies-from-browser",
        choices=_BROWSERS,
        dest="cookies_from_browser",
        help="Read cookies from a browser: chrome|firefox|safari|edge|brave",
    )

    parser.add_argument(
        "--cut",
        action="append",
        type=_range_arg,
        metavar="START-END",
        help=(
            "Keep this part, e.g. 1:27-3:30 or 1:27- (repeat to join parts); "
            "url may then be a local file"
        ),
    )
    parser.add_argument(
        "--exact",
        action="store_true",
        help="Cut at exactly the given times (default: adjust to the music)",
    )
    parser.add_argument(
        "--join",
        nargs="+",
        metavar="FILE",
        help="Join local files, in order, into one",
    )

    args = parser.parse_args(argv)

    if args.join:
        if args.url or args.batch or args.cut:
            parser.error("--join takes only files (plus --output).")
        if len(args.join) < 2:
            parser.error("--join needs at least two files.")
        _edit(lambda: join(args.join, args.output, args.format == "mp3"))
        return

    if args.cut and args.batch:
        parser.error("--cut cannot be used with --batch.")

    if not args.url and not args.batch:
        parser.error("Provide a URL or use --batch to specify a file of URLs.")

    if args.cookies and args.cookies_from_browser:
        parser.error("Use --cookies OR --cookies-from-browser, not both.")

    if args.batch:
        download_batch(
            args.batch,
            args.output,
            args.format,
            args.cookies,
            args.cookies_from_browser,
        )
    elif args.cut and Path(args.url).is_file():
        _edit(lambda: cut(
            args.url, args.cut, args.output, args.format == "mp3", args.exact
        ))
    else:
        try:
            files = download(
                args.url,
                args.output,
                args.format,
                args.cookies,
                args.cookies_from_browser,
            )
        except yt_dlp.utils.DownloadError:
            # yt-dlp has already printed the error; skip the traceback.
            raise SystemExit(1) from None
        if args.cut:
            for path in files:
                _edit(lambda: cut(path, args.cut, args.output, exact=args.exact))


if __name__ == "__main__":
    main()
