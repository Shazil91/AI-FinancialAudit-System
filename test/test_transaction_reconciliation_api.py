from datetime import date
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user, get_db
from app.main import app
from app.api.routes import transaction_reconciliation as reconciliation_route


@pytest.fixture
def api_context(monkeypatch):
    organization_id = uuid4()
    user = SimpleNamespace(id=uuid4(), is_active=True)
    membership = SimpleNamespace(
        id=uuid4(),
        user_id=user.id,
        organization_id=organization_id,
        role="member",
    )
    db = MagicMock()
    db.scalar.return_value = membership

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    report = {
        "organization_id": str(organization_id),
        "date_range": {
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
        },
        "tolerance_days": 3,
        "records_examined": 3,
        "bank_transactions_examined": 2,
        "comparison_transactions_examined": 1,
        "summary": {
            "matched": 1,
            "unmatched": 0,
            "amount_mismatch": 0,
            "date_mismatch": 0,
            "currency_mismatch": 0,
            "possible_duplicate": 0,
            "needs_review": 1,
        },
        "results": [
            {
                "status": "matched",
                "match_type": "partial_payment",
                "bank_transaction": {"description": "Payment A"},
                "comparison_transaction": {"description": "Invoice A"},
                "partial_payment_group": {
                    "invoice_amount": "100000",
                    "total_paid": "100000",
                    "payment_count": 2,
                    "fully_paid": True,
                },
            }
        ],
        "unmatched_comparison_transactions": [],
        "limitations": [
            "A match is a suggested reconciliation result, not an approval."
        ],
    }

    service_mock = MagicMock(return_value=report)
    monkeypatch.setattr(
        reconciliation_route,
        "reconcile_transaction_candidates",
        service_mock,
    )

    yield {
        "organization_id": organization_id,
        "user": user,
        "membership": membership,
        "db": db,
        "report": report,
        "service_mock": service_mock,
    }

    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def test_reconciliation_api_returns_report(client, api_context):
    context = api_context

    response = client.get(
        "/api/v1/transaction-reconciliation",
        params={
            "organization_id": str(context["organization_id"]),
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
            "tolerance_days": 3,
            "limit": 100,
        },
    )

    assert response.status_code == 200
    body = response.json()

    assert body["organization_id"] == str(context["organization_id"])
    assert body["summary"]["matched"] == 1
    assert body["summary"]["needs_review"] == 1
    assert body["results"][0]["match_type"] == "partial_payment"
    assert body["results"][0]["partial_payment_group"]["fully_paid"] is True

    context["service_mock"].assert_called_once_with(
        db=context["db"],
        organization_id=context["organization_id"],
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        tolerance_days=3,
        limit=100,
    )


def test_reconciliation_api_rejects_user_without_membership(client, api_context):
    context = api_context
    context["db"].scalar.return_value = None

    response = client.get(
        "/api/v1/transaction-reconciliation",
        params={"organization_id": str(context["organization_id"])},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "You do not have access to this organization."
    )
    context["service_mock"].assert_not_called()


def test_reconciliation_api_requires_organization_id(client, api_context):
    response = client.get("/api/v1/transaction-reconciliation")
    assert response.status_code == 422
    api_context["service_mock"].assert_not_called()


@pytest.mark.parametrize(
    ("parameter", "value"),
    [
        ("tolerance_days", -1),
        ("tolerance_days", 366),
        ("limit", 0),
        ("limit", 5001),
    ],
)
def test_reconciliation_api_validates_numeric_parameters(
    client,
    api_context,
    parameter,
    value,
):
    response = client.get(
        "/api/v1/transaction-reconciliation",
        params={
            "organization_id": str(api_context["organization_id"]),
            parameter: value,
        },
    )

    assert response.status_code == 422
    api_context["service_mock"].assert_not_called()


def test_reconciliation_api_returns_422_for_invalid_date_range(
    client,
    api_context,
    monkeypatch,
):
    def raise_invalid_range(**kwargs):
        raise ValueError("start_date cannot be after end_date.")

    monkeypatch.setattr(
        reconciliation_route,
        "reconcile_transaction_candidates",
        raise_invalid_range,
    )

    response = client.get(
        "/api/v1/transaction-reconciliation",
        params={
            "organization_id": str(api_context["organization_id"]),
            "start_date": "2026-02-01",
            "end_date": "2026-01-01",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "start_date cannot be after end_date."
    )


def test_reconciliation_api_rejects_invalid_date_format(client, api_context):
    response = client.get(
        "/api/v1/transaction-reconciliation",
        params={
            "organization_id": str(api_context["organization_id"]),
            "start_date": "not-a-date",
        },
    )

    assert response.status_code == 422
    api_context["service_mock"].assert_not_called()
