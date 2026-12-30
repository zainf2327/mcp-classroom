import json
from unittest.mock import MagicMock

import pytest
from googleapiclient.errors import HttpError
from httplib2 import Response

from mcp_classroom.classroom import pages
from mcp_classroom.config import ClassroomError


def test_pagination_keeps_filters():
    resource = MagicMock()
    resource.list.return_value.execute.side_effect = [
        {"items": [1], "nextPageToken": "a"}, {"nextPageToken": "b"}, {"items": [2]}]
    assert list(pages(resource, "items", courseId="c")) == [1, 2]
    assert resource.list.call_args.kwargs == {"courseId": "c", "pageToken": "b"}


def test_repeating_page_is_error():
    resource = MagicMock()
    resource.list.return_value.execute.return_value = {"nextPageToken": "same"}
    with pytest.raises(ClassroomError):
        list(pages(resource, "items"))


def test_states_and_utc_order(client):
    date = {"year": 2030, "month": 1, "day": 1}
    items = [{"id": str(i), "title": "Lab", "dueDate": date, "dueTime": t}
             for i, t in enumerate([{"hours": 10, "minutes": 15}, {"hours": 10}, {}, {"hours": 1}])]
    client.cw.list.return_value.execute.return_value = {"courseWork": items}
    mine = [{"id": "s" + str(i), "courseWorkId": str(i), "userId": "u", "state": "CREATED"}
            for i in range(4)]
    mine[-1]["state"] = "TURNED_IN"
    client.subs.list.return_value.execute.side_effect = [
        {"studentSubmissions": mine[:3], "nextPageToken": "next"}, {"studentSubmissions": mine[3:]}]
    pending = client.coursework("c", True)
    assert [x["id"] for x in pending] == ["2", "1", "0"]
    assert pending[0]["due_utc"].endswith("T00:00:00+00:00")
    assert pending[0]["maxPoints"] is None


def test_unavailable_state_never_becomes_new(client):
    client.cw.list.return_value.execute.return_value = {"courseWork": [{"id": "x", "title": "Lab"}]}
    client.subs.list.return_value.execute.side_effect = HttpError(Response({"status": "403"}), b"denied")
    assert client.coursework("c")[0]["submission_state"] == "UNKNOWN"
    with pytest.raises(HttpError):
        client.coursework("c", True)
    client.subs.list.return_value.execute.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        client.coursework("c", True)


def test_agenda(client):
    client.courses.list.return_value.execute.return_value = {"courses": [
        {"id": "a", "name": "Art"}, {"id": "b", "name": "Math"}]}
    client.cw.list.return_value.execute.side_effect = [
        {"courseWork": [{"id": "w", "title": "Lab"}]},
        {"courseWork": [{"id": "w", "title": "Proof", "dueDate": {"year": 2030, "month": 2, "day": 3}}]}]
    assert [r["course"] for r in client.agenda()] == ["Math", "Art"]
    assert client.courses.list.call_args.kwargs["studentId"] == "me"


def test_progress_uses_one_student_filter_and_preserves_zero(client):
    client.cw.list.return_value.execute.return_value = {"courseWork": [{"id": "w", "title": "Lab"}]}
    client.subs.get.return_value.execute.return_value["assignedGrade"] = 0
    result = client.progress_prompt("c", "student@example.test")
    rows = json.loads(result.split("\n")[-1])
    assert rows[0]["assignedGrade"] == 0 and rows[0]["maxPoints"] is None
    client.subs.list.assert_called_once_with(courseId="c", courseWorkId="-", userId="u")


def test_grading_requires_assessable_content(client):
    entry = client.subs.get.return_value.execute.return_value
    entry.update(state="TURNED_IN", assignmentSubmission={"attachments": [{"driveFile": {"id": "file"}}]})
    with pytest.raises(ClassroomError, match="assessable"):
        client.grading_prompt("c", "w", "student@example.test")
    entry.update(shortAnswerSubmission={"answer": "My answer"})
    text = client.grading_prompt("c", "w", "STUDENT@example.test")
    assert "My answer" in text and "No rubric provided" in text
    client.cw.get.return_value.execute.return_value.pop("maxPoints")
    with pytest.raises(ClassroomError):
        client.grading_prompt("c", "w", "student@example.test")


def test_missing_assignment_or_identity(client):
    with pytest.raises(ClassroomError):
        client.grading_prompt("c", "missing", "student@example.test")
    client.courses.students().get.return_value.execute.return_value["profile"]["emailAddress"] = None
    with pytest.raises(ClassroomError):
        client.grading_prompt("c", "w", "student@example.test")
    client.cw.get.return_value.execute.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        client.solve_prompt("c", "w")
