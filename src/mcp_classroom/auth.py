import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from .config import ClassroomError, settings

_login_lock = threading.Lock()


def scopes():
    suffix = ".readonly" if settings.CLASSROOM_READ_ONLY else ""
    names = [
        "classroom.courses.readonly", "classroom.rosters.readonly", "classroom.profile.emails",
        "classroom.coursework.me" + suffix, "classroom.coursework.students" + suffix,
        "classroom.announcements" + suffix,
    ]
    if settings.CLASSROOM_UPLOAD_DIR and not settings.CLASSROOM_READ_ONLY:
        names.append("drive.file")
    return ["https://www.googleapis.com/auth/" + name for name in names]


def token_path():
    key = [settings.GOOGLE_CLIENT_ID, settings.CLASSROOM_EMAIL.casefold(), *scopes()]
    digest = hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24]
    return Path.home() / ".mcp-classroom" / f"{settings.CLASSROOM_PROFILE}-{digest}.json"


def _store(path, creds):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt":
        path.parent.chmod(0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(creds.to_json())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _authorize():
    uri = urlsplit(settings.GOOGLE_REDIRECT_URI)
    if (uri.scheme != "http" or uri.hostname not in {"localhost", "127.0.0.1"}
            or uri.path not in {"", "/"} or uri.query or uri.fragment or uri.username):
        raise ClassroomError("Use a loopback GOOGLE_REDIRECT_URI with an optional port.")
    config = {"installed": {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": [settings.GOOGLE_REDIRECT_URI],
    }}
    flow = InstalledAppFlow.from_client_config(config, scopes(), autogenerate_code_verifier=True)
    return flow.run_local_server(
        host=uri.hostname, port=uri.port or 0, timeout_seconds=120,
        authorization_prompt_message=None, prompt="select_account consent",
    )


def credentials():
    if not (settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET):
        raise ClassroomError("Configure GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET for desktop OAuth.")
    with _login_lock:
        path = token_path()
        creds = None
        if path.exists():
            try:
                candidate = Credentials.from_authorized_user_file(str(path))
                if candidate.client_id == settings.GOOGLE_CLIENT_ID and set(candidate.scopes or []) == set(scopes()):
                    creds = candidate
            except (ValueError, KeyError):
                pass  # Invalid cache. Reauthorize before replacing it.
        if creds and creds.valid:
            return creds
        if creds and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError as exc:
                raise ClassroomError("Google refresh failed. Run mcp-classroom --logout and sign in again.") from exc
        else:
            creds = _authorize()
        granted = creds.granted_scopes if creds.granted_scopes is not None else creds.scopes
        if isinstance(granted, str):
            granted = granted.split()
        if not creds.valid or not set(scopes()).issubset(granted or []):
            raise ClassroomError("Missing Google permissions. Grant the requested scopes and retry.")
        _store(path, creds)
        return creds


def connect():
    creds = credentials()
    service = build("classroom", "v1", credentials=creds, cache_discovery=False)
    try:
        me = service.userProfiles().get(userId="me").execute()
        if not me.get("id"):
            raise ClassroomError("Google account identity unavailable.")
        if settings.CLASSROOM_EMAIL and me.get("emailAddress", "").casefold() != settings.CLASSROOM_EMAIL.casefold():
            raise ClassroomError("Signed-in account does not match CLASSROOM_EMAIL. Log out and switch accounts.")
        return service, creds, me
    except Exception:
        service.close()
        raise
