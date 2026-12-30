import asyncio
import json
from unittest.mock import MagicMock

import httpx
import pytest

from mcp_classroom import actions, polish, review, server
from mcp_classroom.config import ClassroomError, settings


@pytest.mark.parametrize("day,clock", [(None, "12:00"), ("2027-02-29", None), ("2030-01-01", "25:99"),
                                       ("2027-02-3", None), ("2028-01-01", "10:30:01")])
def test_reject_invalid_dates(day, clock):
    with pytest.raises(ClassroomError):
        actions._date_fields(day, clock)


def test_preview_and_publish_once(client):
    args = [client, "c", "Lab", "Original", 10, "2028-02-29", None]
    preview = actions.create_work(*args, None)
    client.cw.create.assert_not_called()
    assert preview["details"]["assignment"]["dueTime"] == {"hours": 23, "minutes": 59}
    client.cw.create.return_value.execute.return_value = {"id": "posted"}
    token = preview["confirmation_token"]
    assert actions.create_work(*args, token)["id"] == "posted"
    with pytest.raises(ClassroomError):
        actions.create_work(*args, token)
    client.cw.create.assert_called_once()


def test_token_bound_to_content_and_account_and_expiry(client, monkeypatch):
    def token():
        return actions.announce(client, "c", "hello", None)["confirmation_token"]
    with pytest.raises(ClassroomError):
        actions.announce(client, "c", "changed", token())
    t = token()
    client.me["id"] = "other"
    with pytest.raises(ClassroomError):
        actions.announce(client, "c", "hello", t)
    now = review.time.monotonic()
    t = token()
    monkeypatch.setattr(review.time, "monotonic", lambda: now + 301)
    with pytest.raises(ClassroomError):
        actions.announce(client, "c", "hello", t)
    client.courses.announcements().create.assert_not_called()


@pytest.mark.parametrize("grade", [-1, float("inf"), float("nan")])
def test_invalid_grades(client, grade):
    with pytest.raises(ClassroomError):
        actions.grade(client, "c", "w", "s", grade, None, None)


def test_explicit_zero_grade_is_preserved(client):
    args = [client, "c", "w", "s", 0, 0]
    preview = actions.grade(*args, None)
    client.subs.patch.assert_not_called()
    client.subs.patch.return_value.execute.return_value = {"draftGrade": 0, "assignedGrade": 0}
    result = actions.grade(*args, preview["confirmation_token"])
    assert result["assignedGrade"] == 0 and result["returned_by_tool"] is False
    assert client.subs.patch.call_args.kwargs["updateMask"] == "draftGrade,assignedGrade"
    client.subs.return_.assert_not_called()


def test_read_only_mode_blocks_actions_before_connect(monkeypatch):
    monkeypatch.setattr(settings, "CLASSROOM_READ_ONLY", True)
    with pytest.raises(ClassroomError, match="Read-only"):
        asyncio.run(server.create_google_announcement("c", "hello"))


def test_polish_needs_review_and_never_publishes(client, monkeypatch, capsys):
    monkeypatch.setattr(settings, "LLM_API_KEY", "secret-test-value")
    monkeypatch.setattr(settings, "LLM_MODEL_ID", "demo")
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://example.test/v1")
    post = MagicMock(side_effect=httpx.TimeoutException("sensitive provider error"))
    monkeypatch.setattr(polish.httpx, "post", post)
    args = [client, "Test", "brief"]
    preview = polish.polish(*args, None)
    assert "secret-test-value" not in json.dumps(preview)
    post.assert_not_called()
    with pytest.raises(ClassroomError, match="Nothing was published"):
        polish.polish(*args, preview["confirmation_token"])
    client.courses.announcements().create.assert_not_called()
    assert capsys.readouterr().out == ""


def test_list_tool_paging_and_sanitized_errors(client):
    client.courses.list.return_value.execute.return_value = {"courses": [
        {"id": "1", "name": "A"}, {"id": "2", "name": "B"}]}
    data = json.loads(asyncio.run(server.list_google_courses(limit=1)))
    assert data["total"] == 2 and data["next_offset"] == 1
    client.courses.list.return_value.execute.side_effect = ValueError("private provider data")
    with pytest.raises(ClassroomError) as exc:
        asyncio.run(server.list_google_courses())
    assert "private" not in str(exc.value)
