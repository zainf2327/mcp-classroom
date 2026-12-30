"""Local outbox policy and private Drive uploads."""
import hashlib
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path

from googleapiclient.discovery import build
from googleapiclient.http import MediaInMemoryUpload

from .classroom import pages
from .config import ClassroomError, settings


@dataclass(frozen=True)
class Upload:
    name: str
    data: bytes

    def metadata(self):
        return {"name": self.name, "size_bytes": len(self.data),
                "sha256": hashlib.sha256(self.data).hexdigest(),
                "mime_type": mimetypes.guess_type(self.name)[0] or "application/octet-stream"}


def load_file(file_path):
    if not settings.CLASSROOM_UPLOAD_DIR:
        raise ClassroomError("Set CLASSROOM_UPLOAD_DIR to a dedicated submission folder before uploading.")
    folder = Path(settings.CLASSROOM_UPLOAD_DIR).expanduser()
    path = Path(file_path)
    if (not folder.is_absolute() or not folder.is_dir() or path.anchor
            or not path.parts or any(part.startswith(".") or ":" in part for part in path.parts)):
        raise ClassroomError("Use a relative file path within the configured absolute upload folder.")
    root = folder.resolve()
    if root in (Path.home().resolve(), Path(root.anchor), Path.cwd().resolve()):
        raise ClassroomError("Choose a dedicated upload subfolder, separate from home, root and the working directory.")
    target = root
    for part in path.parts:
        target = target / part
        if target.is_symlink() or getattr(target, "is_junction", lambda: False)():
            raise ClassroomError("Symlinks and junctions are not allowed in the upload folder.")
    target = target.resolve()
    if (not target.is_relative_to(root) or not target.is_file() or target.stat().st_nlink != 1
            or re.match(r"^(client_secret.*|tokens?|credentials)\.json$|.*\.(pem|key|p12)$", target.name, re.I)):
        raise ClassroomError("Choose an ordinary, non-credential file inside the submission folder.")
    limit = settings.CLASSROOM_MAX_FILE_MB * 1024 * 1024
    with target.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ClassroomError(f"File must be nonempty and at most {settings.CLASSROOM_MAX_FILE_MB} MiB.")
    return Upload(path.name, data)


def drive_upload(client, upload, target):
    meta = upload.metadata()
    # The marker only identifies a copy for this student, assignment and file.
    key = hashlib.sha256("\0".join([client.me["id"], *target, upload.name, meta["sha256"]]).encode()).hexdigest()
    drive = build("drive", "v3", credentials=client.creds, cache_discovery=False)
    try:
        files = drive.files()
        query = f"trashed = false and appProperties has {{ key='classroomUpload' and value='{key}' }}"
        for item in pages(files, "files", q=query, spaces="drive",
                          fields="nextPageToken,files(id,name,sha256Checksum)"):
            if item.get("sha256Checksum") == meta["sha256"] and item.get("name") == upload.name:
                return item["id"]
        media = MediaInMemoryUpload(upload.data, mimetype=meta["mime_type"], resumable=True,
                                    chunksize=5 * 1024 * 1024)
        result = files.create(body={"name": upload.name, "appProperties": {"classroomUpload": key}},
                              media_body=media, fields="id").execute()
        return result["id"]
    finally:
        drive.close()
