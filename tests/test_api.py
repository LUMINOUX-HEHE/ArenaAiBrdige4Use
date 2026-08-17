from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from lmarena_bridge.api.dependencies import (
    get_auth_manager,
    get_conversation_manager,
    get_request_router,
    get_session_manager,
)
from lmarena_bridge.config import settings
from lmarena_bridge.core.auth_manager import AuthManager
from lmarena_bridge.core.conversation_manager import ConversationManager
from lmarena_bridge.core.request_router import RequestRouter
from lmarena_bridge.core.session_manager import SessionManager
from lmarena_bridge.main import app
from lmarena_bridge.models import SessionStatus

pytestmark = pytest.mark.asyncio


@pytest.fixture
def admin_token(monkeypatch) -> str:
    token = "admin-secret"
    monkeypatch.setattr(settings, "admin_token", SecretStr(token))
    return token


@pytest.fixture
def client(tmp_path, admin_token, monkeypatch) -> TestClient:
    auth_manager = AuthManager()
    session_manager = SessionManager(auth_manager=auth_manager)
    conversation_manager = ConversationManager()
    request_router = RequestRouter(
        session_manager=session_manager,
        conversation_manager=conversation_manager,
    )

    async def fake_validate(self, session) -> SessionStatus:
        session.status = SessionStatus.ACTIVE
        session.record_success()
        return SessionStatus.ACTIVE

    monkeypatch.setattr(auth_manager.__class__, "validate", fake_validate)

    app.dependency_overrides[get_session_manager] = lambda: session_manager
    app.dependency_overrides[get_auth_manager] = lambda: auth_manager
    app.dependency_overrides[get_conversation_manager] = lambda: conversation_manager
    app.dependency_overrides[get_request_router] = lambda: request_router
    return TestClient(app)


async def test_health(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


async def test_missing_auth_headers(client) -> None:
    response = client.post("/v1/chat/completions", json={"model": "auto", "messages": []})
    assert response.status_code == 401
    data = response.json()
    assert "error" in data


async def test_admin_session_lifecycle(client) -> None:
    creds = {
        "arena-auth-prod-v1.0": "auth-token",
        "cf_clearance": "cf-token",
    }
    response = client.post(
        "/admin/sessions", json=creds, headers={"Authorization": "Bearer admin-secret"}
    )
    assert response.status_code == 200
    data = response.json()
    session_id = data["session_id"]

    response = client.get("/admin/sessions", headers={"Authorization": "Bearer admin-secret"})
    assert response.status_code == 200
    sessions = response.json()
    assert any(s["id"] == session_id for s in sessions)

    response = client.delete(
        f"/admin/sessions/{session_id}", headers={"Authorization": "Bearer admin-secret"}
    )
    assert response.status_code == 200
    assert response.json()["deleted"] is True


async def test_models_endpoint_with_session(client) -> None:
    creds = {
        "arena-auth-prod-v1.0": "auth-token",
        "cf_clearance": "cf-token",
    }
    response = client.post(
        "/admin/sessions", json=creds, headers={"Authorization": "Bearer admin-secret"}
    )
    assert response.status_code == 200
    session_id = response.json()["session_id"]

    response = client.get(
        "/v1/models",
        headers={"X-Session-Id": session_id},
    )
    assert response.status_code == 200
    data = response.json()
    assert "data" in data
    assert any(m["id"] == "gpt-4o" for m in data["data"])
