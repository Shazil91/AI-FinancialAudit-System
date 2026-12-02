
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_current_user
from app.api.routes import document as documents_route
from app.main import app
from app.schemas.document_classification import DocumentClassification
from app.service.document_processing import DocumentProcessingError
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
        status="uploaded",
    )


@pytest.fixture
def mock_outcome(mock_document):
    return SimpleNamespace(
        document_id=mock_document.id,
        document_type="financial_statement",
        status="processed",
        classification=DocumentClassification(
            document_type="financial_statement",
            confidence=0.98,
            reason="The document contains financial statements.",
        ),
    )


def mock_membership():
    return SimpleNamespace(
        id=uuid4(),
        role="member",
    )


def processing_url(document_id, organization_id):
    return (
        f"/api/v1/documents/{document_id}/process"
        f"?organization_id={organization_id}"
    )


def test_successful_document_processing(
    client,
    db,
    mock_document,
    mock_outcome,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    get_document_mock = MagicMock(
        return_value=mock_document
    )

    process_mock = MagicMock(
        return_value=mock_outcome
    )

    monkeypatch.setattr(
        documents_route,
        "get_source_document",
        get_document_mock,
    )

    monkeypatch.setattr(
        documents_route,
        "process_source_document",
        process_mock,
    )

    response = client.post(
        processing_url(
            mock_document.id,
            mock_document.organization_id,
        )
    )

    assert response.status_code == 200

    result = response.json()

    assert result["document_id"] == str(mock_document.id)
    assert result["document_type"] == "financial_statement"
    assert result["status"] == "processed"
    assert result["classification"]["confidence"] == 0.98

    get_document_mock.assert_called_once()
    process_mock.assert_called_once_with(
        organization_id=mock_document.organization_id,
        document_id=mock_document.id,
    )

    # Verify the read transaction was closed before processing.
    db.rollback.assert_called_once()

    db.commit.assert_not_called()


def test_processing_rejected_without_organization_membership(
    client,
    db,
    mock_document,
    monkeypatch,
):
    db.scalar.return_value = None

    get_document_mock = MagicMock()
    process_mock = MagicMock()

    monkeypatch.setattr(
        documents_route,
        "get_source_document",
        get_document_mock,
    )

    monkeypatch.setattr(
        documents_route,
        "process_source_document",
        process_mock,
    )

    response = client.post(
        processing_url(
            mock_document.id,
            mock_document.organization_id,
        )
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found."

    get_document_mock.assert_not_called()
    process_mock.assert_not_called()


def test_processing_returns_404_when_document_not_found(
    client,
    db,
    mock_document,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    monkeypatch.setattr(
        documents_route,
        "get_source_document",
        MagicMock(
            side_effect=SourceDocumentError(
                "Document not found."
            )
        ),
    )

    process_mock = MagicMock()

    monkeypatch.setattr(
        documents_route,
        "process_source_document",
        process_mock,
    )

    response = client.post(
        processing_url(
            mock_document.id,
            mock_document.organization_id,
        )
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found."

    process_mock.assert_not_called()


@pytest.mark.parametrize(
    "document_status",
    ["processed", "needs_review", "processing"],
)
def test_processing_rejected_for_ineligible_document_status(
    client,
    db,
    mock_document,
    monkeypatch,
    document_status,
):
    db.scalar.return_value = mock_membership()

    mock_document.status = document_status

    monkeypatch.setattr(
        documents_route,
        "get_source_document",
        MagicMock(return_value=mock_document),
    )

    process_mock = MagicMock()

    monkeypatch.setattr(
        documents_route,
        "process_source_document",
        process_mock,
    )

    response = client.post(
        processing_url(
            mock_document.id,
            mock_document.organization_id,
        )
    )

    assert response.status_code == 409
    assert document_status in response.json()["detail"]

    process_mock.assert_not_called()
    db.rollback.assert_not_called()


def test_processing_returns_500_when_processing_service_fails(
    client,
    db,
    mock_document,
    monkeypatch,
):
    db.scalar.return_value = mock_membership()

    monkeypatch.setattr(
        documents_route,
        "get_source_document",
        MagicMock(return_value=mock_document),
    )

    process_mock = MagicMock(
        side_effect=DocumentProcessingError(
            "Internal processing error."
        )
    )

    monkeypatch.setattr(
        documents_route,
        "process_source_document",
        process_mock,
    )

    response = client.post(
        processing_url(
            mock_document.id,
            mock_document.organization_id,
        )
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Document processing failed."
    )

    db.rollback.assert_called_once()
    process_mock.assert_called_once()


def test_processing_requires_authentication(
    db,
    mock_document,
):
    def override_get_db():
        yield db

    def reject_unauthenticated_user():
        raise HTTPException(
            status_code=401,
            detail="Not authenticated.",
        )

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = (
        reject_unauthenticated_user
    )

    try:
        with TestClient(app) as test_client:
            response = test_client.post(
                processing_url(
                    mock_document.id,
                    mock_document.organization_id,
                )
            )

        assert response.status_code == 401

    finally:
        app.dependency_overrides.clear()
