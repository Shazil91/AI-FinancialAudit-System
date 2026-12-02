
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_current_user
from app.main import app
from app.api.routes import document_qa as document_qa_route


ORGANIZATION_ID = "4fefa7b1-af79-4649-848f-ce086ee493da"


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def test_user():
    return SimpleNamespace(
        id=uuid4(),
        email="test@example.com",
        is_active=True,
    )


@pytest.fixture
def client(db, test_user):
    def override_get_db():
        yield db

    def override_get_current_user():
        return test_user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def valid_payload():
    return {
        "organization_id": ORGANIZATION_ID,
        "question": "What was the net profit in 2025?",
        "limit": 5,
    }


def mock_membership():
    return SimpleNamespace(
        id=uuid4(),
        role="member",
    )


def mock_answer_result():
    source = SimpleNamespace(
        original_filename="demo_financial_statement_2025.pdf",
        page_number=1,
        chunk_index=0,
        score=0.78,
    )

    return SimpleNamespace(
        answer="The net profit was PKR 270,000.",
        sources=[source],
    )


def test_successful_document_question(client, db, monkeypatch):
    db.scalar.return_value = mock_membership()

    monkeypatch.setattr(
        document_qa_route,
        "answer_document_question",
        lambda *args, **kwargs: mock_answer_result(),
    )

    response = client.post(
        "/api/v1/documents/ask",
        json=valid_payload(),
    )

    assert response.status_code == 200
    assert "270,000" in response.json()["answer"]
    assert response.json()["sources"][0]["filename"] == (
        "demo_financial_statement_2025.pdf"
    )
    assert response.json()["sources"][0]["page_number"] == 1


def test_organization_membership_not_found(
    client,
    db,
    monkeypatch,
):
    db.scalar.return_value = None

    service_mock = MagicMock()
    monkeypatch.setattr(
        document_qa_route,
        "answer_document_question",
        service_mock,
    )

    response = client.post(
        "/api/v1/documents/ask",
        json=valid_payload(),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found."

    # The Q&A service must never run for a non-member.
    service_mock.assert_not_called()


def test_user_cannot_access_another_organizations_data(
    client,
    db,
    monkeypatch,
):
    # The authenticated user has no membership in the requested
    # organization. This simulates another tenant's organization.
    db.scalar.return_value = None

    service_mock = MagicMock()
    monkeypatch.setattr(
        document_qa_route,
        "answer_document_question",
        service_mock,
    )

    response = client.post(
        "/api/v1/documents/ask",
        json=valid_payload(),
    )

    assert response.status_code == 404
    service_mock.assert_not_called()


def test_invalid_question_returns_422(client):
    payload = valid_payload()
    payload["question"] = "Hi"

    response = client.post(
        "/api/v1/documents/ask",
        json=payload,
    )

    assert response.status_code == 422


def test_no_relevant_documents(client, db, monkeypatch):
    db.scalar.return_value = mock_membership()

    result = SimpleNamespace(
        answer=(
            "I could not find relevant information "
            "in the available documents."
        ),
        sources=[],
    )

    monkeypatch.setattr(
        document_qa_route,
        "answer_document_question",
        lambda *args, **kwargs: result,
    )

    response = client.post(
        "/api/v1/documents/ask",
        json=valid_payload(),
    )

    assert response.status_code == 200
    assert response.json()["sources"] == []
    assert "could not find relevant information" in (
        response.json()["answer"]
    )


def test_gemini_service_failure_returns_502(
    client,
    db,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    def raise_service_error(*args, **kwargs):
        raise RuntimeError("Gemini service unavailable")

    monkeypatch.setattr(
        document_qa_route,
        "answer_document_question",
        raise_service_error,
    )

    response = client.post(
        "/api/v1/documents/ask",
        json=valid_payload(),
    )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "The document question-answering service failed."
    )
