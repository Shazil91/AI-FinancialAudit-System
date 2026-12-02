
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user, get_db
from app.main import app


@pytest.fixture
def account_context():
    user = SimpleNamespace(id=uuid4(), is_active=True)
    organization_id = uuid4()

    membership = SimpleNamespace(
        id=uuid4(),
        user_id=user.id,
        organization_id=organization_id,
        role="owner",
    )

    account = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        code="1200",
        name="Accounts Receivable",
        account_type="asset",
        is_active=True,
        is_cash_equivalent=False,
        cash_flow_category=None,
        description="Customer balances receivable",
    )

    db = MagicMock()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    yield {
        "user": user,
        "organization_id": organization_id,
        "membership": membership,
        "account": account,
        "db": db,
    }

    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def test_owner_can_create_account(
    client,
    account_context,
    monkeypatch,
):
    from app.api.routes import chart_of_accounts as route

    c = account_context
    c["db"].scalar.return_value = c["membership"]

    captured = {}

    def fake_create_account(db, **kwargs):
        captured.update(kwargs)
        return c["account"]

    monkeypatch.setattr(
        route,
        "create_account",
        fake_create_account,
    )

    response = client.post(
        f"/api/v1/organizations/{c['organization_id']}/accounts",
        json={
            "code": "1200",
            "name": "Accounts Receivable",
            "account_type": "asset",
            "is_cash_equivalent": False,
            "cash_flow_category": None,
            "description": "Customer balances receivable",
        },
    )

    assert response.status_code == 201
    assert response.json()["code"] == "1200"
    assert response.json()["account_type"] == "asset"

    assert captured["organization_id"] == c["organization_id"]
    assert captured["code"] == "1200"
    assert captured["cash_flow_category"] is None

    c["db"].commit.assert_called_once()
    c["db"].refresh.assert_called_once_with(c["account"])


def test_member_cannot_create_account(
    client,
    account_context,
):
    c = account_context
    c["membership"].role = "member"
    c["db"].scalar.return_value = c["membership"]

    response = client.post(
        f"/api/v1/organizations/{c['organization_id']}/accounts",
        json={
            "code": "1200",
            "name": "Accounts Receivable",
            "account_type": "asset",
        },
    )

    assert response.status_code == 403
    c["db"].commit.assert_not_called()


def test_user_without_membership_cannot_create_account(
    client,
    account_context,
):
    c = account_context
    c["db"].scalar.return_value = None

    response = client.post(
        f"/api/v1/organizations/{c['organization_id']}/accounts",
        json={
            "code": "1200",
            "name": "Accounts Receivable",
            "account_type": "asset",
        },
    )

    assert response.status_code == 403
    c["db"].commit.assert_not_called()


def test_member_can_list_accounts_and_inactive_are_hidden_by_default(
    client,
    account_context,
    monkeypatch,
):
    from app.api.routes import chart_of_accounts as route

    c = account_context
    c["membership"].role = "member"
    c["db"].scalar.return_value = c["membership"]

    captured = {}

    def fake_list_accounts(db, **kwargs):
        captured.update(kwargs)
        return [c["account"]]

    monkeypatch.setattr(
        route,
        "list_accounts",
        fake_list_accounts,
    )

    response = client.get(
        f"/api/v1/organizations/{c['organization_id']}/accounts"
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["code"] == "1200"
    assert captured["organization_id"] == c["organization_id"]
    assert captured["include_inactive"] is False


def test_member_can_request_inactive_accounts(
    client,
    account_context,
    monkeypatch,
):
    from app.api.routes import chart_of_accounts as route

    c = account_context
    c["membership"].role = "member"
    c["db"].scalar.return_value = c["membership"]

    captured = {}

    def fake_list_accounts(db, **kwargs):
        captured.update(kwargs)
        return [c["account"]]

    monkeypatch.setattr(
        route,
        "list_accounts",
        fake_list_accounts,
    )

    response = client.get(
        f"/api/v1/organizations/{c['organization_id']}/accounts"
        "?include_inactive=true"
    )

    assert response.status_code == 200
    assert captured["include_inactive"] is True


def test_member_can_get_account(
    client,
    account_context,
    monkeypatch,
):
    from app.api.routes import chart_of_accounts as route

    c = account_context
    c["membership"].role = "member"
    c["db"].scalar.return_value = c["membership"]

    captured = {}

    def fake_get_account(db, **kwargs):
        captured.update(kwargs)
        return c["account"]

    monkeypatch.setattr(
        route,
        "get_account",
        fake_get_account,
    )

    response = client.get(
        f"/api/v1/organizations/{c['organization_id']}"
        f"/accounts/{c['account'].id}"
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(c["account"].id)
    assert captured["organization_id"] == c["organization_id"]
    assert captured["account_id"] == c["account"].id


def test_account_from_another_organization_is_not_found(
    client,
    account_context,
    monkeypatch,
):
    from app.api.routes import chart_of_accounts as route

    c = account_context
    c["db"].scalar.return_value = c["membership"]

    monkeypatch.setattr(
        route,
        "get_account",
        lambda *args, **kwargs: None,
    )

    response = client.get(
        f"/api/v1/organizations/{c['organization_id']}"
        f"/accounts/{uuid4()}"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Account not found."
