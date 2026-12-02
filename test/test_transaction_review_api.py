from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user, get_db
from app.main import app


@pytest.fixture
def review_context():
    organization_id = uuid4()
    candidate_id = uuid4()
    user = SimpleNamespace(id=uuid4(), is_active=True)
    membership = SimpleNamespace(
        id=uuid4(), user_id=user.id,
        organization_id=organization_id, role="admin",
    )
    candidate = SimpleNamespace(
        id=candidate_id,
        organization_id=organization_id,
        source_document_id=uuid4(),
        source_locator="pdf:page:1:transaction:1",
        source_page_number=1,
        source_row_number=None,
        evidence_text="Invoice total PKR 1200",
        transaction_date=date(2026, 1, 5),
        description="Office supplies",
        counterparty="ABC Supplies",
        reference="INV-100",
        amount=Decimal("1200.0000"),
        currency="PKR",
        direction="debit",
        suggested_account_code="6100",
        suggested_account_name="Office expenses",
        extraction_confidence=Decimal("0.9900"),
        classification_confidence=Decimal("0.9100"),
        validation_issues=[],
        review_status="pending_review",
        reviewed_by=None,
        reviewed_at=None,
        review_note=None,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    document = SimpleNamespace(
        id=candidate.source_document_id,
        original_filename="invoice.pdf",
        document_type="invoice",
        status="processed",
        uploaded_at=datetime.now(timezone.utc),
    )

    db = MagicMock()
    db.scalar.side_effect = [membership, 1]
    db.execute.return_value.first.return_value = (candidate, document)
    db.execute.return_value.all.return_value = [(candidate, document)]

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    yield {
        "organization_id": organization_id,
        "candidate_id": candidate_id,
        "user": user,
        "membership": membership,
        "candidate": candidate,
        "document": document,
        "db": db,
    }
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def test_list_pending_reviews(client, review_context):
    c = review_context
    response = client.get(
        "/api/v1/transaction-review",
        params={"organization_id": str(c["organization_id"])},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["description"] == "Office supplies"
    assert body["items"][0]["source_document"]["original_filename"] == "invoice.pdf"


def test_get_review_detail(client, review_context):
    c = review_context
    response = client.get(
        f"/api/v1/transaction-review/{c['candidate_id']}",
        params={"organization_id": str(c["organization_id"])},
    )
    assert response.status_code == 200
    assert response.json()["evidence_text"] == "Invoice total PKR 1200"


def test_admin_can_approve_and_audit_fields_are_set(client, review_context):
    c = review_context
    response = client.post(
        f"/api/v1/transaction-review/{c['candidate_id']}/approve",
        params={"organization_id": str(c["organization_id"])},
        json={"note": "Evidence checked."},
    )
    assert response.status_code == 200
    assert c["candidate"].review_status == "approved"
    assert c["candidate"].reviewed_by == c["user"].id
    assert c["candidate"].reviewed_at is not None
    assert c["candidate"].review_note == "Evidence checked."
    c["db"].commit.assert_called_once()


@pytest.mark.parametrize(
    ("action", "note"),
    [("reject", "Duplicate invoice."), ("request-information", "Please provide the PO.")],
)
def test_reject_and_request_information_require_note(
    client, review_context, action, note
):
    c = review_context
    response = client.post(
        f"/api/v1/transaction-review/{c['candidate_id']}/{action}",
        params={"organization_id": str(c["organization_id"])},
        json={"note": note},
    )
    assert response.status_code == 200
    expected = "rejected" if action == "reject" else "needs_information"
    assert c["candidate"].review_status == expected
    assert c["candidate"].review_note == note


def test_reject_without_note_returns_422(client, review_context):
    c = review_context
    response = client.post(
        f"/api/v1/transaction-review/{c['candidate_id']}/reject",
        params={"organization_id": str(c["organization_id"])},
        json={},
    )
    assert response.status_code == 422
    c["db"].commit.assert_not_called()


def test_member_cannot_change_review_status(client, review_context):
    c = review_context
    c["membership"].role = "member"
    response = client.post(
        f"/api/v1/transaction-review/{c['candidate_id']}/approve",
        params={"organization_id": str(c["organization_id"])},
        json={},
    )
    assert response.status_code == 403
    c["db"].commit.assert_not_called()


def test_user_without_membership_cannot_read(client, review_context):
    c = review_context
    c["db"].scalar.side_effect = [None]
    response = client.get(
        "/api/v1/transaction-review",
        params={"organization_id": str(c["organization_id"])},
    )
    assert response.status_code == 403


def test_already_reviewed_candidate_cannot_be_changed_again(client, review_context):
    c = review_context
    c["candidate"].review_status = "approved"
    response = client.post(
        f"/api/v1/transaction-review/{c['candidate_id']}/reject",
        params={"organization_id": str(c["organization_id"])},
        json={"note": "Change decision."},
    )
    assert response.status_code == 409
    c["db"].commit.assert_not_called()
