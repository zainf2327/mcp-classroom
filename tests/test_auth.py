import json
import os
from unittest.mock import MagicMock

import pytest

from mcp_classroom import auth
from mcp_classroom.config import ClassroomError, settings


def test_scope_and_profile_isolation(monkeypatch):
    original = auth.token_path()
    assert not any(scope.endswith("drive.file") for scope in auth.scopes())
    monkeypatch.setattr(settings, "CLASSROOM_UPLOAD_DIR", "outbox")
    assert any(scope.endswith("drive.file") for scope in auth.scopes())
    assert auth.token_path() != original
    monkeypatch.setattr(settings, "CLASSROOM_READ_ONLY", True)
    assert all(s.endswith(("readonly", ".emails")) for s in auth.scopes())
    readonly = auth.token_path()
    monkeypatch.setattr(settings, "CLASSROOM_PROFILE", "work")
    assert auth.token_path() != readonly
    other = auth.token_path()
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "another")
    assert auth.token_path() != other


def test_first_login_and_atomic_cache(monkeypatch, capsys):
    flow = MagicMock()
    creds = flow.return_value.run_local_server.return_value
    creds.granted_scopes = auth.scopes()
    creds.to_json.return_value = '{"token":"sample"}'
    monkeypatch.setattr(auth.InstalledAppFlow, "from_client_config", flow)
    auth.credentials()
    kwargs = flow.return_value.run_local_server.call_args.kwargs
    assert kwargs["authorization_prompt_message"] is None and kwargs["timeout_seconds"] == 120
    assert kwargs["port"] == 0
    assert json.loads(auth.token_path().read_text())["token"] == "sample"
    if os.name != "nt":
        assert auth.token_path().stat().st_mode & 0o077 == 0
    assert capsys.readouterr().out == ""


def test_missing_scopes_rejected(monkeypatch):
    flow = MagicMock()
    flow.return_value.run_local_server.return_value.granted_scopes = []
    monkeypatch.setattr(auth.InstalledAppFlow, "from_client_config", flow)
    with pytest.raises(ClassroomError, match="permissions"):
        auth.credentials()
    assert not auth.token_path().exists()


def test_wrong_account_closes_service(monkeypatch):
    monkeypatch.setattr(settings, "CLASSROOM_EMAIL", "desired@example.test")
    service = MagicMock()
    service.userProfiles().get.return_value.execute.return_value = {"id": "1", "emailAddress": "wrong@example.test"}
    monkeypatch.setattr(auth, "credentials", lambda: None)
    monkeypatch.setattr(auth, "build", lambda *args, **kwargs: service)
    with pytest.raises(ClassroomError, match="does not match"):
        auth.connect()
    service.close.assert_called_once()


def test_invalid_callback(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_REDIRECT_URI", "https://example.test")
    with pytest.raises(ClassroomError):
        auth.credentials()


def test_no_overwrite_on_interrupted_write(monkeypatch):
    path = auth.token_path()
    creds = MagicMock()
    creds.to_json.return_value = "previous"
    auth._store(path, creds)
    creds.to_json.return_value = "new"
    monkeypatch.setattr(auth.os, "replace", MagicMock(side_effect=OSError))
    with pytest.raises(OSError):
        auth._store(path, creds)
    assert path.read_text() == "previous"
    assert list(path.parent.iterdir()) == [path]


def test_config_check_does_not_expose_credentials(monkeypatch, capsys):
    from mcp_classroom import server

    monkeypatch.setattr(server.sys, "argv", ["mcp-classroom", "--check"])
    monkeypatch.setattr(settings, "LLM_API_KEY", "private-provider-value")
    assert server.main() == 0
    output = capsys.readouterr()
    assert not output.out and json.loads(output.err)["desktop_client_configured"]
    assert "fixture" not in output.err and "private-provider-value" not in output.err


def test_expired_token_refresh(monkeypatch):
    creds = MagicMock(client_id=settings.GOOGLE_CLIENT_ID, scopes=auth.scopes(), valid=False,
                      refresh_token="fake", granted_scopes=" ".join(auth.scopes()))
    creds.refresh.side_effect = lambda request: setattr(creds, "valid", True)
    creds.to_json.return_value = "cached"
    auth._store(auth.token_path(), creds)
    monkeypatch.setattr(auth.Credentials, "from_authorized_user_file", lambda path: creds)
    assert auth.credentials() is creds
    creds.refresh.assert_called_once()
