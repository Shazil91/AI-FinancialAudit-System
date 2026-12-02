from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_current_user
from app.main import app
from app.api.routes import document as documents_route
from app.service.source_document import SourceDocumentError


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
    app.dependency_overrides[get_current_user] = (
        override_get_current_user
    )

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def mock_document(test_user):
    return SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        original_filename="financial_statement.pdf",
        content_type="application/pdf",
        file_size_bytes=1024,
        document_type="financial_statement",
        status="uploaded",
        description="Annual financial statement",
        uploaded_by=test_user.id,
        uploaded_at=datetime.now(timezone.utc),
    )


def valid_form_data(organization_id):
    return {
        "organization_id": str(organization_id),
        "document_type": "financial_statement",
        "description": "Annual financial statement",
    }


def mock_membership():
    return SimpleNamespace(
        id=uuid4(),
        role="member",
    )


def test_successful_document_upload(
    client,
    db,
    test_user,
    mock_document,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    register_mock = MagicMock(return_value=mock_document)

    monkeypatch.setattr(
        documents_route,
        "register_source_document",
        register_mock,
    )

    organization_id = uuid4()

    response = client.post(
        "/api/v1/documents/upload",
        data=valid_form_data(organization_id),
        files={
            "file": (
                "financial_statement.pdf",
                b"mock PDF content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201

    result = response.json()

    assert result["id"] == str(mock_document.id)
    assert result["original_filename"] == (
        "financial_statement.pdf"
    )
    assert result["document_type"] == "financial_statement"
    assert result["status"] == "uploaded"
    assert result["uploaded_by"] == str(test_user.id)

    # Verify that the existing service was called correctly.
    register_mock.assert_called_once()

    kwargs = register_mock.call_args.kwargs

    assert kwargs["organization_id"] == organization_id
    assert kwargs["uploaded_by"] == test_user.id
    assert kwargs["file_data"] == b"mock PDF content"

    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(mock_document)


def test_upload_rejected_without_organization_membership(
    client,
    db,
    monkeypatch,
):
    db.scalar.return_value = None

    register_mock = MagicMock()

    monkeypatch.setattr(
        documents_route,
        "register_source_document",
        register_mock,
    )

    response = client.post(
        "/api/v1/documents/upload",
        data=valid_form_data(uuid4()),
        files={
            "file": (
                "financial_statement.pdf",
                b"mock PDF content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found."

    register_mock.assert_not_called()
    db.commit.assert_not_called()


def test_duplicate_document_returns_409(
    client,
    db,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    monkeypatch.setattr(
        documents_route,
        "register_source_document",
        MagicMock(
            side_effect=SourceDocumentError(
                "This file has already been uploaded "
                "by this organization."
            )
        ),
    )

    response = client.post(
        "/api/v1/documents/upload",
        data=valid_form_data(uuid4()),
        files={
            "file": (
                "financial_statement.pdf",
                b"mock PDF content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 409
    assert "already been uploaded" in response.json()["detail"]

    db.rollback.assert_called_once()
    db.commit.assert_not_called()


def test_invalid_document_returns_400(
    client,
    db,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    monkeypatch.setattr(
        documents_route,
        "register_source_document",
        MagicMock(
            side_effect=SourceDocumentError(
                "Invalid document file."
            )
        ),
    )

    response = client.post(
        "/api/v1/documents/upload",
        data=valid_form_data(uuid4()),
        files={
            "file": (
                "financial_statement.pdf",
                b"invalid file content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid document file."

    db.rollback.assert_called_once()
    db.commit.assert_not_called()


def test_file_larger_than_limit_returns_413(
    client,
    db,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    monkeypatch.setattr(
        documents_route,
        "MAX_SOURCE_DOCUMENT_SIZE_BYTES",
        5,
    )

    register_mock = MagicMock()

    monkeypatch.setattr(
        documents_route,
        "register_source_document",
        register_mock,
    )

    response = client.post(
        "/api/v1/documents/upload",
        data=valid_form_data(uuid4()),
        files={
            "file": (
                "financial_statement.pdf",
                b"123456",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
    assert response.json()["detail"] == (
        "File size cannot exceed 25 MB."
    )

    register_mock.assert_not_called()
    db.commit.assert_not_called()


def test_missing_file_returns_422(client):
    response = client.post(
        "/api/v1/documents/upload",
        data=valid_form_data(uuid4()),
    )

    assert response.status_code == 422


def test_invalid_document_type_returns_400(
    client,
    db,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    monkeypatch.setattr(
        documents_route,
        "register_source_document",
        MagicMock(
            side_effect=SourceDocumentError(
                "Invalid document type: unknown."
            )
        ),
    )

    response = client.post(
        "/api/v1/documents/upload",
        data={
            "organization_id": str(uuid4()),
            "document_type": "unknown",
        },
        files={
            "file": (
                "financial_statement.pdf",
                b"mock PDF content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 400
    assert "Invalid document type" in response.json()["detail"]

    db.rollback.assert_called_once()
    db.commit.assert_not_called()

