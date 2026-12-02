
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user, get_db
from app.main import app


@pytest.fixture
def period_context():
    user = SimpleNamespace(id=uuid4(), is_active=True)
    organization_id = uuid4()

    membership = SimpleNamespace(
        user_id=user.id,
        organization_id=organization_id,
        role="owner",
    )

    period = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        name="2026 Financial Year",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        is_closed=True,
    )

    db = MagicMock()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    yield {
        "user": user,
        "organization_id": organization_id,
        "membership": membership,
        "period": period,
        "db": db,
    }

    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def test_owner_can_close_period(
    client,
    period_context,
    monkeypatch,
):
    from app.api.routes import organization as route

    c = period_context
    c["db"].scalar.return_value = c["membership"]

    def fake_close(db, **kwargs):
        assert kwargs["organization_id"] == c["organization_id"]
        assert kwargs["period_id"] == c["period"].id
        return c["period"]

    monkeypatch.setattr(
        route,
        "close_accounting_period",
        fake_close,
    )

    response = client.post(
        f"/api/v1/organizations/{c['organization_id']}"
        f"/periods/{c['period'].id}/close"
    )

    assert response.status_code == 200
    assert response.json()["is_closed"] is True
    c["db"].commit.assert_called_once()


def test_member_cannot_close_period(
    client,
    period_context,
):
    c = period_context
    c["membership"].role = "member"
    c["db"].scalar.return_value = c["membership"]

    response = client.post(
        f"/api/v1/organizations/{c['organization_id']}"
        f"/periods/{c['period'].id}/close"
    )

    assert response.status_code == 403
    c["db"].commit.assert_not_called()


def test_nonmember_cannot_close_period(
    client,
    period_context,
):
    c = period_context
    c["db"].scalar.return_value = None

    response = client.post(
        f"/api/v1/organizations/{c['organization_id']}"
        f"/periods/{c['period'].id}/close"
    )

    assert response.status_code == 403
    c["db"].commit.assert_not_called()


def test_draft_entries_prevent_period_closing(
    client,
    period_context,
    monkeypatch,
):
    from app.api.routes import organization as route
    from app.service.organization import OrganizationWorkflowError

    c = period_context
    c["db"].scalar.return_value = c["membership"]

    def fake_close(*args, **kwargs):
        raise OrganizationWorkflowError(
            "Cannot close this period while draft journal entries exist."
        )

    monkeypatch.setattr(
        route,
        "close_accounting_period",
        fake_close,
    )

    response = client.post(
        f"/api/v1/organizations/{c['organization_id']}"
        f"/periods/{c['period'].id}/close"
    )

    assert response.status_code == 409
    assert "draft journal entries" in response.json()["detail"]
    c["db"].rollback.assert_called_once()
    c["db"].commit.assert_not_called()


def test_missing_period_returns_404(
    client,
    period_context,
    monkeypatch,
):
    from app.api.routes import organization as route
    from app.service.organization import OrganizationWorkflowError

    c = period_context
    c["db"].scalar.return_value = c["membership"]

    def fake_close(*args, **kwargs):
        raise OrganizationWorkflowError(
            "Accounting period not found in this organization."
        )

    monkeypatch.setattr(
        route,
        "close_accounting_period",
        fake_close,
    )

    response = client.post(
        f"/api/v1/organizations/{c['organization_id']}"
        f"/periods/{c['period'].id}/close"
    )

    assert response.status_code == 404
    c["db"].commit.assert_not_called()
