"""Upload a video to the user's own YouTube channel."""

import os
import warnings
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "yt-dl"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
PRIVACY = ("unlisted", "private", "public")
_CHUNK = 8 * 1024 * 1024

SETUP_HELP = """Uploading needs a one-time setup (about 5 minutes):
  1. Open https://console.cloud.google.com/ and create a project.
  2. APIs & Services > Library > enable "YouTube Data API v3".
  3. Google Auth Platform: set up the app (External), then under Audience
     press "Publish app" (in Testing mode the login expires every 7 days).
  4. Clients > Create client > Desktop app > download the JSON.
  5. Save it as {path}"""


def client_secret_path() -> Path:
    return CONFIG_DIR / "client_secret.json"


def check_upload_ready() -> None:
    """Fail early, before any slow download or encoding."""
    # Google's libraries warn on every run that Python 3.10 is getting old.
    warnings.filterwarnings("ignore", category=FutureWarning, module=r"google\.")
    try:
        import google_auth_oauthlib  # noqa: F401
        import googleapiclient  # noqa: F401
    except ImportError:
        raise ValueError(
            'upload support is not installed: pip install -e ".[upload]"'
        ) from None
    if not client_secret_path().is_file() and not (CONFIG_DIR / "token.json").is_file():
        raise ValueError(SETUP_HELP.format(path=client_secret_path()))


def _save_token(path: Path, text: str) -> None:
    """Write the login token so that only the current user can read it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(text)


def _credentials():
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    token = CONFIG_DIR / "token.json"
    creds = None
    if token.is_file():
        creds = Credentials.from_authorized_user_file(str(token), SCOPES)
        if creds.valid:
            return creds
        if creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                creds = None  # expired or revoked: log in again
        else:
            creds = None
    if not creds:
        if not client_secret_path().is_file():
            raise ValueError(SETUP_HELP.format(path=client_secret_path()))
        flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_path()), SCOPES)
        print("  Opening the browser: sign in and choose your YouTube channel.")
        creds = flow.run_local_server(port=0)
    _save_token(token, creds.to_json())
    return creds


def video_title(path: Path, title: str | None = None) -> str:
    """YouTube allows 100 characters and no angle brackets."""
    text = (title or path.stem).replace("<", "").replace(">", "").strip()
    return text[:100] or "video"


def upload(path: str | Path, title: str | None = None, privacy: str = "unlisted") -> str:
    """Upload one video and return its link."""
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    path = Path(path)
    youtube = build("youtube", "v3", credentials=_credentials())
    request = youtube.videos().insert(
        part="snippet,status",
        body={
            "snippet": {"title": video_title(path, title)},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
        },
        media_body=MediaFileUpload(
            str(path), mimetype="video/*", chunksize=_CHUNK, resumable=True
        ),
    )
    print(f"  Uploading ({privacy}): {path.name}")
    response = None
    try:
        while response is None:
            status, response = request.next_chunk(num_retries=5)
            if status:
                print(f"\r  Uploaded: {status.progress():.0%}", end="", flush=True)
    except HttpError as e:
        raise ValueError(f"YouTube refused the upload: {e.reason}") from None
    link = f"https://youtu.be/{response['id']}"
    print(f"\n  Link: {link}")
    actual = response.get("status", {}).get("privacyStatus", privacy)
    if actual != privacy:
        print(f"  Note: YouTube set this video to {actual}; change it in YouTube Studio.")
    return link
