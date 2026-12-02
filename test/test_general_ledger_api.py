
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_current_user
from app.api.routes import general_ledger as general_ledger_route
from app.main import app
from app.service.general_ledger import GeneralLedgerError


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
def mock_membership():
    return SimpleNamespace(
        id=uuid4(),
        role="member",
    )


@pytest.fixture
def mock_ledger():
    organization_id = uuid4()
    account_id = uuid4()

    return SimpleNamespace(
        organization_id=organization_id,
        account_id=account_id,
        account_code="1000",
        account_name="Cash",
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        opening_balance=Decimal("1000.00"),
        rows=(
            SimpleNamespace(
                entry_id=uuid4(),
                entry_date=date(2026, 1, 5),
                reference="JE-001",
                description="Cash received",
                line_no=1,
                debit=Decimal("500.00"),
                credit=Decimal("0.00"),
                running_balance=Decimal("1500.00"),
                balance_side="debit",
            ),
        ),
        total_debits=Decimal("500.00"),
        total_credits=Decimal("0.00"),
        closing_balance=Decimal("1500.00"),
    )


def test_successful_general_ledger_retrieval(
    client,
    db,
    mock_membership,
    mock_ledger,
    monkeypatch,
):
    organization_id = mock_ledger.organization_id
    account_id = mock_ledger.account_id

    db.scalar.return_value = mock_membership

    build_ledger_mock = MagicMock(
        return_value=mock_ledger
    )

    monkeypatch.setattr(
        general_ledger_route,
        "build_general_ledger",
        build_ledger_mock,
    )

    response = client.get(
        f"/api/v1/general-ledger/{account_id}",
        params={
            "organization_id": str(organization_id),
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["organization_id"] == str(organization_id)
    assert result["account_id"] == str(account_id)
    assert result["account_code"] == "1000"
    assert result["account_name"] == "Cash"
    assert Decimal(str(result["opening_balance"])) == Decimal("1000.00")
    assert Decimal(str(result["total_debits"])) == Decimal("500.00")
    assert Decimal(str(result["total_credits"])) == Decimal("0.00")
    assert Decimal(str(result["closing_balance"])) == Decimal("1500.00")


    assert len(result["rows"]) == 1
    assert result["rows"][0]["description"] == "Cash received"
    assert Decimal(str(result["rows"][0]["running_balance"])) == Decimal("1500.00")

    build_ledger_mock.assert_called_once_with(
        db,
        organization_id=organization_id,
        account_id=account_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )


def test_user_without_membership_gets_403(
    client,
    db,
    monkeypatch,
):
    db.scalar.return_value = None

    build_ledger_mock = MagicMock()

    monkeypatch.setattr(
        general_ledger_route,
        "build_general_ledger",
        build_ledger_mock,
    )

    response = client.get(
        f"/api/v1/general-ledger/{uuid4()}",
        params={
            "organization_id": str(uuid4()),
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "You do not have access to this organization."
    )

    build_ledger_mock.assert_not_called()


def test_invalid_account_returns_422(
    client,
    db,
    mock_membership,
    monkeypatch,
):
    db.scalar.return_value = mock_membership

    monkeypatch.setattr(
        general_ledger_route,
        "build_general_ledger",
        MagicMock(
            side_effect=GeneralLedgerError(
                "The account does not exist."
            )
        ),
    )

    response = client.get(
        f"/api/v1/general-ledger/{uuid4()}",
        params={
            "organization_id": str(uuid4()),
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "The account does not exist."
    )


def test_invalid_date_range_returns_422(
    client,
    db,
    mock_membership,
    monkeypatch,
):
    db.scalar.return_value = mock_membership

    monkeypatch.setattr(
        general_ledger_route,
        "build_general_ledger",
        MagicMock(
            side_effect=GeneralLedgerError(
                "The start date cannot be after the end date."
            )
        ),
    )

    response = client.get(
        f"/api/v1/general-ledger/{uuid4()}",
        params={
            "organization_id": str(uuid4()),
            "start_date": "2026-02-01",
            "end_date": "2026-01-01",
        },
    )

    assert response.status_code == 422
    assert "start date cannot be after" in (
        response.json()["detail"]
    )


def test_missing_date_parameter_returns_422(
    client,
):
    response = client.get(
        f"/api/v1/general-ledger/{uuid4()}",
        params={
            "organization_id": str(uuid4()),
        },
    )

    assert response.status_code == 422
