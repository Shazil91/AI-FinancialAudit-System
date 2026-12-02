
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_current_user
from app.api.routes import financial_statement as financial_statement_route
from app.main import app
from app.service.trial_balance import TrialBalanceError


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
def mock_period():
    return SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
    )


def test_successful_financial_statements_retrieval(
    client,
    db,
    mock_membership,
    mock_period,
    monkeypatch,
):
    organization_id = mock_period.organization_id
    period_id = mock_period.id

    db.scalar.side_effect = [
        mock_membership,
        mock_period,
    ]

    mock_trial_balance = SimpleNamespace(
        organization_id=organization_id,
        period_id=period_id,
    )

    mock_statements = {
        "organization_id": str(organization_id),
        "period_id": str(period_id),
        "income_statement": {
            "total_revenue": "100000.00",
        },
        "statement_of_financial_position": {
            "total_assets": "80000.00",
        },
        "cash_flow_statement": {
            "operating_cash_flow": "25000.00",
            "investing_cash_flow": "-5000.00",
            "financing_cash_flow": "10000.00",
            "unclassified_cash_flow": "0.00",
            "net_change_in_cash": "30000.00",
            "is_reconciled": True,
        },
    }

    build_trial_balance_mock = MagicMock(
        return_value=mock_trial_balance
    )

    build_financial_statements_mock = MagicMock(
        return_value=mock_statements
    )

    monkeypatch.setattr(
        financial_statement_route,
        "build_trial_balance",
        build_trial_balance_mock,
    )

    monkeypatch.setattr(
        financial_statement_route,
        "build_financial_statements",
        build_financial_statements_mock,
    )

    response = client.get(
        f"/api/v1/financial-statements/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["organization_id"] == str(organization_id)
    assert result["period_id"] == str(period_id)

    assert result["cash_flow_statement"]["operating_cash_flow"] == "25000.00"
    assert result["cash_flow_statement"]["net_change_in_cash"] == "30000.00"
    assert result["cash_flow_statement"]["is_reconciled"] is True

    build_trial_balance_mock.assert_called_once()
    build_financial_statements_mock.assert_called_once_with(
        mock_trial_balance,
        session=db,
    )


def test_user_without_membership_gets_403(
    client,
    db,
):
    organization_id = uuid4()
    period_id = uuid4()

    db.scalar.return_value = None

    response = client.get(
        f"/api/v1/financial-statements/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "You do not have access to this organization."
    )

    assert db.scalar.call_count == 1


def test_nonexistent_period_gets_404(
    client,
    db,
    mock_membership,
    monkeypatch,
):
    organization_id = uuid4()
    period_id = uuid4()

    db.scalar.side_effect = [
        mock_membership,
        None,
    ]

    build_trial_balance_mock = MagicMock()

    monkeypatch.setattr(
        financial_statement_route,
        "build_trial_balance",
        build_trial_balance_mock,
    )

    response = client.get(
        f"/api/v1/financial-statements/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Accounting period not found."

    build_trial_balance_mock.assert_not_called()


def test_trial_balance_error_returns_422(
    client,
    db,
    mock_membership,
    mock_period,
    monkeypatch,
):
    organization_id = mock_period.organization_id
    period_id = mock_period.id

    db.scalar.side_effect = [
        mock_membership,
        mock_period,
    ]

    monkeypatch.setattr(
        financial_statement_route,
        "build_trial_balance",
        MagicMock(
            side_effect=TrialBalanceError(
                "Trial balance is invalid."
            )
        ),
    )

    response = client.get(
        f"/api/v1/financial-statements/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 422
    assert "Financial statements could not be generated" in (
        response.json()["detail"]
    )
