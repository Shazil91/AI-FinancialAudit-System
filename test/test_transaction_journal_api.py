
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user, get_db
from app.main import app
from app.service import transaction_journal_service as journal_service
from app.service.transaction_journal_service import (
    DuplicateJournalEntryError,
    TransactionJournalError,
)


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------

def make_candidate(**overrides):
    values = {
        "id": uuid4(),
        "organization_id": uuid4(),
        "source_document_id": uuid4(),
        "transaction_date": date(2026, 1, 5),
        "description": "Office supplies",
        "amount": Decimal("1200.0000"),
        "currency": "PKR",
        "review_status": "approved",
        "validation_issues": [],
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def make_entry(candidate_id, organization_id, period_id):
    return SimpleNamespace(
        id=uuid4(),
        source_transaction_candidate_id=candidate_id,
        organization_id=organization_id,
        period_id=period_id,
        reference=f"TC-{candidate_id}",
        entry_date=date(2026, 1, 5),
        description="Office supplies",
        status="draft",
        lines=[
            SimpleNamespace(
                debit=Decimal("1200.0000"),
                credit=Decimal("0.0000"),
            ),
            SimpleNamespace(
                debit=Decimal("0.0000"),
                credit=Decimal("1200.0000"),
            ),
        ],
    )


def make_approved_source_candidate(context):
    return SimpleNamespace(
        id=context["candidate_id"],
        organization_id=context["organization_id"],
        review_status="approved",
    )


def configure_posting_lookups(context, source_candidate=None):
    """
    Posting route lookup order:
    1. Organization membership
    2. Organization-scoped journal entry
    3. Source transaction candidate, when the journal has one
    """
    if source_candidate is None:
        source_candidate = make_approved_source_candidate(context)

    context["db"].scalar.side_effect = [
        context["membership"],
        context["entry"],
        source_candidate,
    ]


def make_successful_poster(entry):
    """Mock posting service and simulate its successful status change."""

    def post(*args, **kwargs):
        entry.status = "posted"
        return entry

    return MagicMock(side_effect=post)


# ---------------------------------------------------------
# API fixtures
# ---------------------------------------------------------

@pytest.fixture
def journal_context():
    organization_id = uuid4()
    candidate_id = uuid4()
    period_id = uuid4()
    debit_account_id = uuid4()
    credit_account_id = uuid4()

    user = SimpleNamespace(
        id=uuid4(),
        is_active=True,
    )

    membership = SimpleNamespace(
        id=uuid4(),
        user_id=user.id,
        organization_id=organization_id,
        role="admin",
    )

    db = MagicMock()
    db.scalar.return_value = membership

    entry = make_entry(
        candidate_id,
        organization_id,
        period_id,
    )

    previous_overrides = app.dependency_overrides.copy()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    yield {
        "organization_id": organization_id,
        "candidate_id": candidate_id,
        "period_id": period_id,
        "debit_account_id": debit_account_id,
        "credit_account_id": credit_account_id,
        "user": user,
        "membership": membership,
        "db": db,
        "entry": entry,
    }

    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)


@pytest.fixture
def client():
    return TestClient(app)


def request_payload(context):
    return {
        "organization_id": str(context["organization_id"]),
        "period_id": str(context["period_id"]),
        "debit_account_id": str(context["debit_account_id"]),
        "credit_account_id": str(context["credit_account_id"]),
    }


def create_endpoint_request(client, context):
    return client.post(
        (
            f"/api/v1/transaction-journal/"
            f"{context['candidate_id']}/create-draft"
        ),
        params={
            "organization_id": str(context["organization_id"]),
        },
        json=request_payload(context),
    )


def post_endpoint_request(client, context):
    return client.post(
        f"/api/v1/transaction-journal/{context['entry'].id}/post",
        params={
            "organization_id": str(context["organization_id"]),
        },
    )


# ---------------------------------------------------------
# Create-draft API tests
# ---------------------------------------------------------

def test_admin_can_create_draft_journal(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context

    converter = MagicMock(return_value=context["entry"])

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.create_draft_from_candidate",
        converter,
    )

    response = create_endpoint_request(client, context)

    assert response.status_code == 201

    body = response.json()

    assert body["journal_entry_id"] == str(context["entry"].id)
    assert body["transaction_candidate_id"] == str(context["candidate_id"])
    assert body["organization_id"] == str(context["organization_id"])
    assert body["status"] == "draft"
    assert Decimal(body["debit_total"]) == Decimal("1200.0000")
    assert Decimal(body["credit_total"]) == Decimal("1200.0000")
    assert "not been posted" in body["message"]

    converter.assert_called_once()
    context["db"].commit.assert_called_once()
    context["db"].refresh.assert_called_once_with(context["entry"])


def test_owner_can_create_draft_journal(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    context["membership"].role = "owner"

    converter = MagicMock(return_value=context["entry"])

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.create_draft_from_candidate",
        converter,
    )

    response = create_endpoint_request(client, context)

    assert response.status_code == 201
    converter.assert_called_once()
    context["db"].commit.assert_called_once()


def test_member_cannot_create_draft_journal(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    context["membership"].role = "member"

    converter = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.create_draft_from_candidate",
        converter,
    )

    response = create_endpoint_request(client, context)

    assert response.status_code == 403
    converter.assert_not_called()
    context["db"].commit.assert_not_called()


def test_user_without_membership_cannot_create_draft(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    context["db"].scalar.return_value = None

    converter = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.create_draft_from_candidate",
        converter,
    )

    response = create_endpoint_request(client, context)

    assert response.status_code == 403
    converter.assert_not_called()
    context["db"].commit.assert_not_called()


def test_request_organization_must_match_query_organization(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context

    converter = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.create_draft_from_candidate",
        converter,
    )

    payload = request_payload(context)
    payload["organization_id"] = str(uuid4())

    response = client.post(
        (
            f"/api/v1/transaction-journal/"
            f"{context['candidate_id']}/create-draft"
        ),
        params={
            "organization_id": str(context["organization_id"]),
        },
        json=payload,
    )

    assert response.status_code == 422
    converter.assert_not_called()
    context["db"].commit.assert_not_called()


def test_duplicate_journal_returns_409(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context

    converter = MagicMock(
        side_effect=DuplicateJournalEntryError(
            "A journal entry already exists."
        )
    )

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.create_draft_from_candidate",
        converter,
    )

    response = create_endpoint_request(client, context)

    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]
    context["db"].rollback.assert_called_once()
    context["db"].commit.assert_not_called()


def test_invalid_candidate_returns_422(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context

    converter = MagicMock(
        side_effect=TransactionJournalError(
            "Only approved transaction candidates can create journal entries."
        )
    )

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.create_draft_from_candidate",
        converter,
    )

    response = create_endpoint_request(client, context)

    assert response.status_code == 422
    assert "Only approved" in response.json()["detail"]
    context["db"].rollback.assert_called_once()
    context["db"].commit.assert_not_called()


def test_database_integrity_error_returns_409(
    client,
    journal_context,
    monkeypatch,
):
    from sqlalchemy.exc import IntegrityError

    context = journal_context

    converter = MagicMock(
        side_effect=IntegrityError(
            "INSERT",
            {},
            Exception("unique constraint"),
        )
    )

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.create_draft_from_candidate",
        converter,
    )

    response = create_endpoint_request(client, context)

    assert response.status_code == 409
    context["db"].rollback.assert_called_once()
    context["db"].commit.assert_not_called()


# ---------------------------------------------------------
# Conversion service tests
# ---------------------------------------------------------

def make_service_context(candidate=None):
    candidate = candidate or make_candidate()

    organization = SimpleNamespace(
        id=candidate.organization_id,
        functional_currency="PKR",
    )

    session = MagicMock()

    # Expected service lookup order:
    # 1. Candidate
    # 2. Existing journal entry
    # 3. Organization
    session.scalar.side_effect = [
        candidate,
        None,
        organization,
    ]

    return {
        "candidate": candidate,
        "organization": organization,
        "session": session,
    }


def test_service_creates_draft_with_explicit_accounts(monkeypatch):
    context = make_service_context()

    candidate = context["candidate"]
    session = context["session"]

    period_id = uuid4()
    debit_account_id = uuid4()
    credit_account_id = uuid4()

    expected_entry = make_entry(
        candidate.id,
        candidate.organization_id,
        period_id,
    )

    create_draft = MagicMock(return_value=expected_entry)

    monkeypatch.setattr(
        journal_service,
        "create_draft_entry",
        create_draft,
    )

    result = journal_service.create_draft_from_candidate(
        session,
        candidate_id=candidate.id,
        organization_id=candidate.organization_id,
        period_id=period_id,
        debit_account_id=debit_account_id,
        credit_account_id=credit_account_id,
    )

    assert result is expected_entry

    kwargs = create_draft.call_args.kwargs

    assert kwargs["organization_id"] == candidate.organization_id
    assert kwargs["period_id"] == period_id
    assert kwargs["source_document_id"] == candidate.source_document_id
    assert kwargs["source_transaction_candidate_id"] == candidate.id
    assert kwargs["reference"] == f"TC-{candidate.id}"

    assert kwargs["lines"][0]["account_id"] == debit_account_id
    assert kwargs["lines"][0]["debit"] == candidate.amount

    assert kwargs["lines"][1]["account_id"] == credit_account_id
    assert kwargs["lines"][1]["credit"] == candidate.amount

    session.commit.assert_not_called()


def test_service_rejects_unapproved_candidate(monkeypatch):
    candidate = make_candidate(review_status="pending_review")
    context = make_service_context(candidate)

    create_draft = MagicMock()

    monkeypatch.setattr(
        journal_service,
        "create_draft_entry",
        create_draft,
    )

    with pytest.raises(
        TransactionJournalError,
        match="Only approved",
    ):
        journal_service.create_draft_from_candidate(
            context["session"],
            candidate_id=candidate.id,
            organization_id=candidate.organization_id,
            period_id=uuid4(),
            debit_account_id=uuid4(),
            credit_account_id=uuid4(),
        )

    create_draft.assert_not_called()


def test_service_rejects_existing_journal_entry(monkeypatch):
    candidate = make_candidate()
    context = make_service_context(candidate)

    context["session"].scalar.side_effect = [
        candidate,
        uuid4(),
    ]

    create_draft = MagicMock()

    monkeypatch.setattr(
        journal_service,
        "create_draft_entry",
        create_draft,
    )

    with pytest.raises(
        DuplicateJournalEntryError,
        match="journal entry already exists",
    ):
        journal_service.create_draft_from_candidate(
            context["session"],
            candidate_id=candidate.id,
            organization_id=candidate.organization_id,
            period_id=uuid4(),
            debit_account_id=uuid4(),
            credit_account_id=uuid4(),
        )

    create_draft.assert_not_called()


@pytest.mark.parametrize(
    "candidate_changes",
    [
        {"transaction_date": None},
        {"currency": None},
        {"description": ""},
        {"amount": Decimal("0")},
        {"amount": Decimal("-10")},
    ],
)
def test_service_rejects_incomplete_or_invalid_candidate(
    candidate_changes,
    monkeypatch,
):
    candidate = make_candidate(**candidate_changes)
    context = make_service_context(candidate)

    create_draft = MagicMock()

    monkeypatch.setattr(
        journal_service,
        "create_draft_entry",
        create_draft,
    )

    with pytest.raises(TransactionJournalError):
        journal_service.create_draft_from_candidate(
            context["session"],
            candidate_id=candidate.id,
            organization_id=candidate.organization_id,
            period_id=uuid4(),
            debit_account_id=uuid4(),
            credit_account_id=uuid4(),
        )

    create_draft.assert_not_called()


def test_service_rejects_currency_mismatch(monkeypatch):
    candidate = make_candidate(currency="USD")
    context = make_service_context(candidate)

    create_draft = MagicMock()

    monkeypatch.setattr(
        journal_service,
        "create_draft_entry",
        create_draft,
    )

    with pytest.raises(
        TransactionJournalError,
        match="does not match",
    ):
        journal_service.create_draft_from_candidate(
            context["session"],
            candidate_id=candidate.id,
            organization_id=candidate.organization_id,
            period_id=uuid4(),
            debit_account_id=uuid4(),
            credit_account_id=uuid4(),
        )

    create_draft.assert_not_called()


@pytest.mark.parametrize(
    "issue",
    [
        {
            "code": "invalid_amount",
            "message": "Invalid amount.",
            "severity": "error",
        },
        {
            "code": "possible_duplicate",
            "message": "Possible duplicate.",
        },
    ],
)
def test_service_blocks_validation_errors_and_duplicates(
    issue,
    monkeypatch,
):
    candidate = make_candidate(validation_issues=[issue])
    context = make_service_context(candidate)

    create_draft = MagicMock()

    monkeypatch.setattr(
        journal_service,
        "create_draft_entry",
        create_draft,
    )

    with pytest.raises(
        TransactionJournalError,
        match="blocking validation issues",
    ):
        journal_service.create_draft_from_candidate(
            context["session"],
            candidate_id=candidate.id,
            organization_id=candidate.organization_id,
            period_id=uuid4(),
            debit_account_id=uuid4(),
            credit_account_id=uuid4(),
        )

    create_draft.assert_not_called()


def test_service_allows_non_blocking_validation_warnings(monkeypatch):
    candidate = make_candidate(
        validation_issues=[
            {
                "code": "missing_counterparty",
                "message": "Counterparty not identified.",
                "severity": "warning",
            }
        ]
    )

    context = make_service_context(candidate)

    expected_entry = make_entry(
        candidate.id,
        candidate.organization_id,
        uuid4(),
    )

    create_draft = MagicMock(return_value=expected_entry)

    monkeypatch.setattr(
        journal_service,
        "create_draft_entry",
        create_draft,
    )

    result = journal_service.create_draft_from_candidate(
        context["session"],
        candidate_id=candidate.id,
        organization_id=candidate.organization_id,
        period_id=uuid4(),
        debit_account_id=uuid4(),
        credit_account_id=uuid4(),
    )

    assert result is expected_entry
    create_draft.assert_called_once()


def test_service_rejects_same_debit_and_credit_account(monkeypatch):
    candidate = make_candidate()
    context = make_service_context(candidate)

    account_id = uuid4()

    create_draft = MagicMock()

    monkeypatch.setattr(
        journal_service,
        "create_draft_entry",
        create_draft,
    )

    with pytest.raises(
        TransactionJournalError,
        match="must be different",
    ):
        journal_service.create_draft_from_candidate(
            context["session"],
            candidate_id=candidate.id,
            organization_id=candidate.organization_id,
            period_id=uuid4(),
            debit_account_id=account_id,
            credit_account_id=account_id,
        )

    create_draft.assert_not_called()


# ---------------------------------------------------------
# Journal posting API tests
# ---------------------------------------------------------

def test_admin_can_post_draft_journal(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    entry = context["entry"]

    configure_posting_lookups(context)

    poster = make_successful_poster(entry)

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 200

    body = response.json()

    assert body["journal_entry_id"] == str(entry.id)
    assert body["organization_id"] == str(context["organization_id"])
    assert body["status"] == "posted"
    assert Decimal(body["debit_total"]) == Decimal("1200.0000")
    assert Decimal(body["credit_total"]) == Decimal("1200.0000")
    assert "successfully posted" in body["message"]

    poster.assert_called_once_with(
        context["db"],
        entry_id=entry.id,
    )

    context["db"].commit.assert_called_once()
    context["db"].refresh.assert_called_once_with(entry)


def test_owner_can_post_draft_journal(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    context["membership"].role = "owner"

    entry = context["entry"]

    configure_posting_lookups(context)

    poster = make_successful_poster(entry)

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 200
    assert response.json()["status"] == "posted"

    poster.assert_called_once()
    context["db"].commit.assert_called_once()


def test_member_cannot_post_journal(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    context["membership"].role = "member"

    poster = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 403
    poster.assert_not_called()
    context["db"].commit.assert_not_called()


def test_user_without_membership_cannot_post_journal(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    context["db"].scalar.return_value = None

    poster = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 403
    poster.assert_not_called()
    context["db"].commit.assert_not_called()


def test_user_cannot_post_journal_from_another_organization(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context

    context["db"].scalar.side_effect = [
        context["membership"],
        None,
    ]

    poster = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 404
    poster.assert_not_called()
    context["db"].commit.assert_not_called()


def test_cannot_post_journal_if_source_candidate_was_rejected(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context

    rejected_candidate = SimpleNamespace(
        id=context["candidate_id"],
        organization_id=context["organization_id"],
        review_status="rejected",
    )

    configure_posting_lookups(
        context,
        source_candidate=rejected_candidate,
    )

    poster = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 409
    poster.assert_not_called()
    context["db"].commit.assert_not_called()


def test_cannot_post_journal_if_source_candidate_is_missing(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context

    configure_posting_lookups(
        context,
        source_candidate=None,
    )

    # Explicitly configure the third lookup as missing.
    context["db"].scalar.side_effect = [
        context["membership"],
        context["entry"],
        None,
    ]

    poster = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 409
    poster.assert_not_called()
    context["db"].commit.assert_not_called()


def test_posting_service_error_returns_422(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    entry = context["entry"]

    configure_posting_lookups(context)

    poster = MagicMock(
        side_effect=journal_service.LedgerError(
            "Only draft journal entries can be posted."
        )
    )

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 422
    assert "Only draft" in response.json()["detail"]

    poster.assert_called_once()
    context["db"].rollback.assert_called_once()
    context["db"].commit.assert_not_called()


def test_already_posted_journal_cannot_be_posted_again(
    client,
    journal_context,
    monkeypatch,
):
    context = journal_context
    entry = context["entry"]
    entry.status = "posted"

    configure_posting_lookups(context)

    poster = MagicMock()

    monkeypatch.setattr(
        "app.api.routes.transaction_journal.post_entry",
        poster,
    )

    response = post_endpoint_request(client, context)

    assert response.status_code == 409
    poster.assert_not_called()
    context["db"].commit.assert_not_called()
