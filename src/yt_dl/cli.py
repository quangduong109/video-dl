import argparse
import subprocess
from pathlib import Path

import yt_dlp

from .batch import download_batch
from .downloader import check_dependency, download
from .editor import cut, has_video, join, parse_range
from .upload import PRIVACY, check_upload_ready, upload

_BROWSERS = ("chrome", "firefox", "safari", "edge", "brave")


def _range_arg(text: str):
    try:
        return parse_range(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _edit(action):
    check_dependency("ffmpeg")
    return _report(action)


def _report(action):
    """Run action, turning expected failures into a message and exit code 1."""
    try:
        return action()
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

    parser.add_argument(
        "--upload",
        action="store_true",
        help="Upload the result to your YouTube channel and print the link",
    )
    parser.add_argument("--title", help="YouTube title (default: file name)")
    parser.add_argument(
        "--privacy",
        choices=PRIVACY,
        default="unlisted",
        help="YouTube visibility (default: unlisted, anyone with the link)",
    )

    args = parser.parse_args(argv)

    if args.upload:
        if args.batch:
            parser.error("--upload cannot be used with --batch.")
        if args.format == "mp3":
            parser.error("YouTube only takes video; drop --format mp3.")
    elif args.title:
        parser.error("--title is only used with --upload.")

    if args.join:
        if args.url or args.batch or args.cut:
            parser.error("--join takes only files (plus --output).")
        if len(args.join) < 2:
            parser.error("--join needs at least two files.")
        if args.upload:
            _report(check_upload_ready)
        out = _edit(lambda: join(args.join, args.output, args.format == "mp3"))
        if args.upload:
            _upload([out], args)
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
        return

    if args.upload:
        _report(check_upload_ready)

    if (args.cut or args.upload) and Path(args.url).is_file():
        files = [args.url]
    else:
        try:
            files = download(
                args.url,
                args.output,
                args.format,
                args.cookies,
                args.cookies_from_browser,
                single=args.upload,
            )
        except yt_dlp.utils.DownloadError:
            # yt-dlp has already printed the error; skip the traceback.
            raise SystemExit(1) from None

    if args.upload and len(files) != 1:
        print(
            f"Error: --upload takes one video, this gave {len(files)}. "
            "Upload files one at a time: yt-dl FILE --upload"
        )
        raise SystemExit(1)

    if args.cut:
        files = [
            _edit(lambda: cut(
                path, args.cut, args.output, args.format == "mp3", args.exact
            ))
            for path in files
        ]

    if args.upload:
        _upload(files, args)


def _upload(files: list, args: argparse.Namespace) -> None:
    path = files[0]
    check_dependency("ffmpeg")
    if not has_video(path):
        print(f"Error: not a video, so not uploaded: {path}")
        raise SystemExit(1)
    try:
        _report(lambda: upload(path, args.title, args.privacy))
    except (Exception, KeyboardInterrupt) as e:
        # Sign-in cancelled, network down, and so on.
        print(f"\nError: upload did not finish: {e or type(e).__name__}")
        print(f'The video is saved. Try again with: yt-dl "{path}" --upload')
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
