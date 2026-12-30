"""Use the actual discovery client and serialization, with transport replaced."""
import json
from unittest.mock import Mock

from googleapiclient.discovery import build
from httplib2 import Response

from mcp_classroom import actions, uploads
from mcp_classroom.classroom import Classroom


def test_drive_to_classroom_requests(monkeypatch, tmp_path):
    outbox = tmp_path / "submission"
    outbox.mkdir()
    (outbox / "report.pdf").write_bytes(b"%PDF-test")
    monkeypatch.setattr(uploads.settings, "CLASSROOM_UPLOAD_DIR", str(outbox))
    requests = []
    attachment = {"driveFile": {"id": "file123"}}
    submission = {"id": "s", "courseWorkId": "w", "state": "CREATED",
                  "associatedWithDeveloper": True, "userId": "user"}
    events = [
        ("GET", "/courseWork/w?", {"id": "w", "title": "Lab", "workType": "ASSIGNMENT"}),
        ("GET", "/studentSubmissions?", {"studentSubmissions": [submission]}),
        ("GET", "/courseWork/w?", {"id": "w", "title": "Lab", "workType": "ASSIGNMENT"}),
        ("GET", "/studentSubmissions?", {"studentSubmissions": [submission]}),
        ("GET", "/drive/v3/files?", {"files": []}),
        ("POST", "/upload/drive/v3/files?", {}),
        ("PUT", "example.test/resumable", {"id": "file123"}),
        ("POST", "/s:modifyAttachments", {}),
        ("GET", "/studentSubmissions/s?", {**submission, "assignmentSubmission": {"attachments": [attachment]}}),
        ("POST", "/s:turnIn", {}),
    ]

    def send(uri, method="GET", body=None, **kwargs):
        header = {"status": "200", "content-type": "application/json"}
        if "/upload/drive/" in uri:
            header["location"] = "https://example.test/resumable"
        requests.append((method, uri, body))
        return Response(header), json.dumps(events[len(requests) - 1][2]).encode()

    http = Mock(credentials=None)
    http.request.side_effect = send
    service = build("classroom", "v1", http=http, static_discovery=True, cache_discovery=False)
    drive = build("drive", "v3", http=http, static_discovery=True, cache_discovery=False)
    monkeypatch.setattr(uploads, "build", lambda *a, **kw: drive)
    c = Classroom(service, None, {"id": "user"})
    args = (c, "c", "w", "report.pdf", None, None, False, True)
    preview = actions.submit(*args, None)
    assert len(requests) == 2
    result = actions.submit(*args, preview["confirmation_token"])
    assert result["turned_in"], result
    assert len(events) == len(requests)
    for (method, part, _), (actual, uri, _) in zip(events, requests):
        assert method == actual and part in uri
    assert "uploadType=resumable" in requests[5][1]
    assert json.loads(requests[7][2]) == {"addAttachments": [attachment]}
