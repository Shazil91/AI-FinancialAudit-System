
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db
from app.core.security import create_access_token, hash_password
from app.main import app


JWT_SECRET = "test-only-secret-key-for-authentication-tests"
JWT_ALGORITHM = "HS256"


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", JWT_SECRET)
    monkeypatch.setenv("JWT_ALGORITHM", JWT_ALGORITHM)

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def active_user():
    return SimpleNamespace(
        id=uuid4(),
        email="test@example.com",
        hashed_password=hash_password("CorrectPassword123!"),
        is_active=True,
    )


@pytest.fixture
def inactive_user(active_user):
    active_user.is_active = False
    return active_user


def valid_payload():
    return {
        "email": "test@example.com",
        "password": "CorrectPassword123!",
    }


def test_login_successful(client, db, active_user):
    db.scalar.return_value = active_user

    response = client.post(
        "/api/v1/auth/login",
        json=valid_payload(),
    )

    assert response.status_code == 200
    assert "access_token" in response.json()
    assert response.json()["token_type"].lower() == "bearer"


def test_login_wrong_password(client, db, active_user):
    db.scalar.return_value = active_user

    payload = valid_payload()
    payload["password"] = "WrongPassword123!"

    response = client.post(
        "/api/v1/auth/login",
        json=payload,
    )

    assert response.status_code == 401


def test_login_unknown_email(client, db):
    db.scalar.return_value = None

    response = client.post(
        "/api/v1/auth/login",
        json=valid_payload(),
    )

    assert response.status_code == 401


def test_login_inactive_user(client, db, inactive_user):
    db.scalar.return_value = inactive_user

    response = client.post(
        "/api/v1/auth/login",
        json=valid_payload(),
    )

    assert response.status_code == 401


def test_missing_token_returns_401(client, db):
    response = client.post(
        "/api/v1/documents/ask",
        json={
            "organization_id": str(uuid4()),
            "question": "What is the net profit?",
            "limit": 5,
        },
    )

    assert response.status_code == 401
    db.scalar.assert_not_called()


@pytest.mark.parametrize(
    "token",
    [
        "this-is-not-a-valid-jwt",
        "",
    ],
)
def test_invalid_token_returns_401(client, db, token):
    response = client.post(
        "/api/v1/documents/ask",
        json={
            "organization_id": str(uuid4()),
            "question": "What is the net profit?",
            "limit": 5,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    db.scalar.assert_not_called()


def test_expired_token_returns_401(client, db, active_user):
    expired_payload = {
        "sub": str(active_user.id),
        "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
    }

    expired_token = jwt.encode(
        expired_payload,
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    response = client.post(
        "/api/v1/documents/ask",
        json={
            "organization_id": str(uuid4()),
            "question": "What is the net profit?",
            "limit": 5,
        },
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401
    db.scalar.assert_not_called()


def test_inactive_user_token_returns_401(
    client,
    db,
    inactive_user,
):
    token = create_access_token(str(inactive_user.id))
    db.scalar.return_value = inactive_user

    response = client.post(
        "/api/v1/documents/ask",
        json={
            "organization_id": str(uuid4()),
            "question": "What is the net profit?",
            "limit": 5,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401



def test_valid_token_authenticates_active_user(
    client,
    db,
    active_user,
    monkeypatch,
):
    from app.api.routes import document_qa as document_qa_route

    token = create_access_token(str(active_user.id))

    membership = SimpleNamespace(
        id=uuid4(),
        role="member",
    )

    db.scalar.side_effect = [
        active_user,
        membership,
    ]

    monkeypatch.setattr(
        document_qa_route,
        "answer_document_question",
        lambda *args, **kwargs: SimpleNamespace(
            answer="Test answer.",
            sources=[],
        ),
    )

    response = client.post(
        "/api/v1/documents/ask",
        json={
            "organization_id": str(uuid4()),
            "question": "What is the net profit?",
            "limit": 5,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "Test answer."
