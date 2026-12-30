import hashlib
from unittest.mock import MagicMock

import pytest

from mcp_classroom import actions, uploads
from mcp_classroom.config import ClassroomError, settings


def submit(c, token=None, **options):
    args = dict(file_path=None, drive_file_id=None, attachment_url=None, use_existing=False, turn_in=True)
    return actions.submit(c, "c", "w", confirmation_token=token, **(args | options))


@pytest.fixture
def outbox(tmp_path, monkeypatch):
    root = tmp_path / "outbox"
    root.mkdir()
    (root / "report.pdf").write_bytes(b"sample pdf")
    monkeypatch.setattr(settings, "CLASSROOM_UPLOAD_DIR", str(root))
    return root


@pytest.fixture
def drive(monkeypatch):
    service = MagicMock()
    service.files().list.return_value.execute.return_value = {}
    service.files().create.return_value.execute.return_value = {"id": "copy"}
    monkeypatch.setattr(uploads, "build", MagicMock(return_value=service))
    return service


@pytest.mark.parametrize("options", [
    {}, {"file_path": ""}, {"attachment_url": " "}, {"attachment_url": "file:///foo"},
    {"drive_file_id": "a/b"}, {"use_existing": True}, {"use_existing": True, "turn_in": False},
    {"drive_file_id": "id", "file_path": "foo"}, {"drive_file_id": "id", "use_existing": True},
])
def test_reject_before_write(client, options):
    with pytest.raises(ClassroomError):
        submit(client, **options)
    client.subs.turnIn.assert_not_called()
    client.subs.modifyAttachments.assert_not_called()


@pytest.mark.parametrize("state", ["TURNED_IN", "RETURNED", "UNKNOWN"])
def test_closed_submission(client, state):
    client.subs.get.return_value.execute.return_value["state"] = state
    with pytest.raises(ClassroomError):
        submit(client, drive_file_id="file")


def test_wrong_project_or_type(client):
    client.subs.get.return_value.execute.return_value["associatedWithDeveloper"] = False
    with pytest.raises(ClassroomError, match="project"):
        submit(client, drive_file_id="file")
    client.cw.get.return_value.execute.return_value["workType"] = "SHORT_ANSWER_QUESTION"
    with pytest.raises(ClassroomError, match="ASSIGNMENT"):
        submit(client, drive_file_id="file")


def test_disabled_and_unsafe_paths(client, tmp_path, monkeypatch):
    with pytest.raises(ClassroomError):
        submit(client, file_path="report.pdf")
    root = tmp_path / "outbox"
    root.mkdir()
    monkeypatch.setattr(settings, "CLASSROOM_UPLOAD_DIR", str(root))
    (root / "empty").touch()
    (root / "credentials.json").write_text("fake")
    for path in ["../outside.txt", ".env", "credentials.json", "empty", "unknown", str(root / "empty")]:
        with pytest.raises(ClassroomError):
            submit(client, file_path=path)


def test_large_file_rejected(client, outbox, monkeypatch):
    monkeypatch.setattr(settings, "CLASSROOM_MAX_FILE_MB", 1)
    (outbox / "big").write_bytes(b"x" * (1024 * 1024 + 1))
    with pytest.raises(ClassroomError):
        submit(client, file_path="big")


def test_local_preview_then_submit(client, outbox, drive):
    preview = submit(client, file_path="report.pdf")
    assert preview["status"] == "preview"
    assert preview["details"]["add"]["sha256"] == hashlib.sha256(b"sample pdf").hexdigest()
    drive.files().create.assert_not_called()
    client.subs.modifyAttachments.assert_not_called()
    result = submit(client, preview["confirmation_token"], file_path="report.pdf")
    assert result["turned_in"] and result["drive_file_id"] == "copy"
    args = drive.files().create.call_args.kwargs
    assert args["media_body"].getbytes(0, 10) == b"sample pdf"
    assert args["media_body"].resumable()
    assert args["body"]["name"] == "report.pdf"
    assert client.subs.modifyAttachments.call_args.kwargs["body"] == {
        "addAttachments": [{"driveFile": {"id": "copy"}}]}
    drive.permissions.assert_not_called()
    client.subs.turnIn.assert_called_once_with(courseId="c", courseWorkId="w", id="s", body={})


def test_changed_file_invalidates_preview(client, outbox, drive):
    preview = submit(client, file_path="report.pdf")
    (outbox / "report.pdf").write_bytes(b"replaced")
    with pytest.raises(ClassroomError, match="changed"):
        submit(client, preview["confirmation_token"], file_path="report.pdf")
    drive.files().create.assert_not_called()


def test_reuse_previous_upload(client, outbox, drive):
    drive.files().list.return_value.execute.return_value = {"files": [
        {"id": "old", "name": "report.pdf", "sha256Checksum": hashlib.sha256(b"sample pdf").hexdigest()}]}
    preview = submit(client, file_path="report.pdf")
    result = submit(client, preview["confirmation_token"], file_path="report.pdf")
    assert result["drive_file_id"] == "old"
    drive.files().create.assert_not_called()


def test_partial_attach_failure(client, outbox, drive):
    client.subs.modifyAttachments.side_effect = TimeoutError
    preview = submit(client, file_path="report.pdf")
    result = submit(client, preview["confirmation_token"], file_path="report.pdf")
    assert result["status"] == "check_required" and result["drive_file_id"] == "copy"
    assert result["unconfirmed_stage"] == "attach"
    client.subs.turnIn.assert_not_called()


def test_turn_in_failure_recovery(client):
    client.subs.turnIn.return_value.execute.side_effect = TimeoutError
    opts = {"attachment_url": "https://example.test/work"}
    token = submit(client, **opts)["confirmation_token"]
    result = submit(client, token, **opts)
    assert result["attached"] and result["unconfirmed_stage"] == "turn_in"
    client.subs.turnIn.return_value.execute.side_effect = None
    retry = submit(client, use_existing=True)["confirmation_token"]
    assert submit(client, retry, use_existing=True)["turned_in"]
    client.subs.modifyAttachments.assert_called_once()


def test_deduplicate_and_attach_only(client):
    for _ in range(2):
        opts = {"drive_file_id": "existing", "turn_in": False}
        token = submit(client, **opts)["confirmation_token"]
        assert submit(client, token, **opts)["status"] == "attached"
    client.subs.modifyAttachments.assert_called_once()
    client.subs.turnIn.assert_not_called()


def test_changed_attachments_block_turn_in(client):
    token = submit(client, drive_file_id="a")["confirmation_token"]
    client.subs.get.return_value.execute.return_value = {
        "id": "s", "state": "CREATED", "userId": "u", "courseWorkId": "w",
        "assignmentSubmission": {"attachments": [{"driveFile": {"id": "other"}}]},
    }
    result = submit(client, token, drive_file_id="a")
    assert result["unconfirmed_stage"] == "verify"
    client.subs.turnIn.assert_not_called()


def test_upload_timeout_never_turns_in(client, outbox, drive):
    drive.files().create.return_value.execute.side_effect = TimeoutError
    token = submit(client, file_path="report.pdf")["confirmation_token"]
    result = submit(client, token, file_path="report.pdf")
    assert result["status"] == "check_required" and result["unconfirmed_stage"] == "upload"
    client.subs.modifyAttachments.assert_not_called()
    client.subs.turnIn.assert_not_called()


def test_thumbnail_change_does_not_invalidate_review(client):
    attachment = {"driveFile": {"id": "f", "title": "Draft", "thumbnailUrl": "temporary"}}
    client.subs.get.return_value.execute.return_value["assignmentSubmission"]["attachments"] = [attachment]
    preview = submit(client, use_existing=True)
    assert "thumbnailUrl" not in str(preview)
    attachment["driveFile"]["thumbnailUrl"] = "rotated"
    assert submit(client, preview["confirmation_token"], use_existing=True)["turned_in"]
