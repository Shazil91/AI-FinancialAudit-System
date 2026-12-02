from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user, get_db
from app.main import app


@pytest.fixture
def organization_context():
    user = SimpleNamespace(id=uuid4(), is_active=True)
    organization_id = uuid4()

    organization = SimpleNamespace(
        id=organization_id,
        name="Test Company",
        functional_currency="PKR",
        created_at=datetime.now(timezone.utc),
    )

    period = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        name="2026 Financial Year",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        is_closed=False,
    )

    membership = SimpleNamespace(
        id=uuid4(),
        user_id=user.id,
        organization_id=organization_id,
        role="owner",
    )

    db = MagicMock()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    yield {
        "user": user,
        "organization": organization,
        "period": period,
        "membership": membership,
        "db": db,
    }

    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def test_create_organization_assigns_creator_as_owner(
    client,
    organization_context,
    monkeypatch,
):
    from app.api.routes import organization as route

    c = organization_context

    monkeypatch.setattr(
        route,
        "create_organization",
        lambda *args, **kwargs: c["organization"],
    )

    response = client.post(
        "/api/v1/organizations",
        json={
            "name": "Test Company",
            "functional_currency": "PKR",
        },
    )

    assert response.status_code == 201
    assert response.json()["id"] == str(c["organization"].id)

    added_memberships = [
        call.args[0]
        for call in c["db"].add.call_args_list
        if hasattr(call.args[0], "role")
    ]

    assert len(added_memberships) == 1
    assert added_memberships[0].user_id == c["user"].id
    assert added_memberships[0].organization_id == c["organization"].id
    assert added_memberships[0].role == "owner"

    c["db"].commit.assert_called_once()


def test_list_organizations_returns_membership_scoped_results(
    client,
    organization_context,
):
    c = organization_context

    c["db"].scalars.return_value.all.return_value = [
        c["organization"]
    ]

    response = client.get("/api/v1/organizations")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == str(c["organization"].id)

    c["db"].scalars.assert_called_once()


def test_member_can_read_organization(
    client,
    organization_context,
):
    c = organization_context
    c["membership"].role = "member"
    c["db"].get.return_value = c["organization"]

    c["db"].scalar.return_value = c["membership"]

    response = client.get(
        f"/api/v1/organizations/{c['organization'].id}"
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Test Company"


def test_user_without_membership_cannot_read_organization(
    client,
    organization_context,
):
    c = organization_context
    c["db"].scalar.return_value = None

    response = client.get(
        f"/api/v1/organizations/{c['organization'].id}"
    )

    assert response.status_code == 403


def test_member_cannot_create_accounting_period(
    client,
    organization_context,
):
    c = organization_context
    c["membership"].role = "member"
    c["db"].scalar.return_value = c["membership"]

    response = client.post(
        f"/api/v1/organizations/{c['organization'].id}/periods",
        json={
            "name": "2026 Financial Year",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        },
    )

    assert response.status_code == 403
    c["db"].commit.assert_not_called()


def test_owner_can_create_accounting_period(
    client,
    organization_context,
    monkeypatch,
):
    from app.api.routes import organization as route

    c = organization_context
    c["db"].scalar.return_value = c["membership"]

    monkeypatch.setattr(
        route,
        "create_accounting_period",
        lambda *args, **kwargs: c["period"],
    )

    response = client.post(
        f"/api/v1/organizations/{c['organization'].id}/periods",
        json={
            "name": "2026 Financial Year",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        },
    )

    assert response.status_code == 201
    assert response.json()["name"] == "2026 Financial Year"
    c["db"].commit.assert_called_once()


def test_user_without_membership_cannot_create_period(
    client,
    organization_context,
):
    c = organization_context
    c["db"].scalar.return_value = None

    response = client.post(
        f"/api/v1/organizations/{c['organization'].id}/periods",
        json={
            "name": "2026 Financial Year",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        },
    )

    assert response.status_code == 403
    c["db"].commit.assert_not_called()