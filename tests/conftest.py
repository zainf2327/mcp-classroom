import os
from unittest.mock import MagicMock

import pytest

# Prevent import-time dotenv settings or an authenticated user's profile from
# affecting the offline suite. No test needs real credentials.
os.environ.update(GOOGLE_CLIENT_ID="fixture", GOOGLE_CLIENT_SECRET="fixture",
                  LLM_API_KEY="", LLM_BASE_URL="", LLM_MODEL_ID="",
                  CLASSROOM_UPLOAD_DIR="", CLASSROOM_EMAIL="", CLASSROOM_READ_ONLY="false")

from mcp_classroom import auth, review
from mcp_classroom.classroom import Classroom
from mcp_classroom.config import settings


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def unexpected(*args, **kwargs):
        raise AssertionError("Unexpected live provider call")

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(auth, "build", unexpected)
    monkeypatch.setattr("mcp_classroom.uploads.build", unexpected)
    monkeypatch.setattr("mcp_classroom.polish.httpx.post", unexpected)
    monkeypatch.setattr(auth.InstalledAppFlow, "from_client_config", unexpected)
    monkeypatch.setattr(settings, "GOOGLE_REDIRECT_URI", "http://127.0.0.1:0")
    review._pending.clear()


@pytest.fixture
def client(monkeypatch):
    service = MagicMock()
    me = {"id": "u", "emailAddress": "student@example.test"}
    c = Classroom(service, None, me)
    c.cw.get.return_value.execute.return_value = {
        "id": "w", "title": "Lab", "description": "Show your work.", "maxPoints": 10, "workType": "ASSIGNMENT",
    }
    c.courses.students().get.return_value.execute.return_value = {
        "userId": "u", "profile": {"emailAddress": me["emailAddress"]},
    }
    c.cw.rubrics().list.return_value.execute.return_value = {}
    raw = {"id": "s", "userId": "u", "courseWorkId": "w", "state": "CREATED",
           "associatedWithDeveloper": True, "assignmentSubmission": {"attachments": []}}
    c.subs.list.return_value.execute.return_value = {"studentSubmissions": [raw]}
    c.subs.get.return_value.execute.return_value = raw

    def attach(**kwargs):
        request = MagicMock()
        request.execute.side_effect = lambda: raw["assignmentSubmission"]["attachments"].extend(
            kwargs["body"]["addAttachments"])
        return request

    c.subs.modifyAttachments.side_effect = attach
    monkeypatch.setattr(auth, "connect", lambda: (service, None, me))
    return c
