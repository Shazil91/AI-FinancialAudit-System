
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_current_user
from app.api.routes import audit_analysis as audit_analysis_route
from app.main import app
from app.service.audit_analysis import (
    AuditAnalysisError,
    AuditFinding,
)
from app.service.audit_explanation import AuditExplanationError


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


def test_successful_audit_analysis_retrieval(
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

    mock_finding = AuditFinding(
        finding_id="unbalanced-entry-test",
        check_name="unbalanced_journal_entry",
        severity="high",
        title="Posted journal entry is not balanced",
        description="Journal entry JE-001 is unbalanced.",
        recommendation="Review the journal entry.",
        evidence={
            "reference": "JE-001",
            "total_debits": "1000",
            "total_credits": "900",
        },
    )

    mock_result = SimpleNamespace(
        organization_id=organization_id,
        period_id=period_id,
        period_start="2026-01-01",
        period_end="2026-12-31",
        entries_reviewed=10,
        posted_entries_reviewed=8,
        findings=(mock_finding,),
        summary={
            "total": 1,
            "high": 1,
            "medium": 0,
            "low": 0,
        },
    )

    monkeypatch.setattr(
        audit_analysis_route,
        "analyze_accounting_period",
        MagicMock(return_value=mock_result),
    )

    explanation_mock = MagicMock(
        return_value=(
            {
                "finding_id": "unbalanced-entry-test",
                "explanation": "The debit and credit totals differ.",
                "risk_context": "This may affect accounting accuracy.",
                "recommended_actions": [
                    "Inspect the supporting records."
                ],
                "limitations": (
                    "The cause of the difference is not established."
                ),
            },
        )
    )

    monkeypatch.setattr(
        audit_analysis_route,
        "explain_audit_findings",
        explanation_mock,
    )

    response = client.get(
        f"/api/v1/audit-analysis/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["summary"]["total"] == 1
    assert result["findings"][0]["finding_id"] == (
        "unbalanced-entry-test"
    )

    assert result["ai_explanation_status"] == "completed"
    assert len(result["ai_explanations"]) == 1

    assert (
        result["ai_explanations"][0]["finding_id"]
        == "unbalanced-entry-test"
    )

    explanation_mock.assert_called_once_with(
        (mock_finding,)
    )


def test_user_without_membership_gets_403(
    client,
    db,
    monkeypatch,
):
    organization_id = uuid4()
    period_id = uuid4()

    db.scalar.return_value = None

    analyze_mock = MagicMock()

    monkeypatch.setattr(
        audit_analysis_route,
        "analyze_accounting_period",
        analyze_mock,
    )

    response = client.get(
        f"/api/v1/audit-analysis/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "You do not have access to this organization."
    )

    assert db.scalar.call_count == 1
    analyze_mock.assert_not_called()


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

    analyze_mock = MagicMock()

    monkeypatch.setattr(
        audit_analysis_route,
        "analyze_accounting_period",
        analyze_mock,
    )

    response = client.get(
        f"/api/v1/audit-analysis/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "Accounting period not found."
    )

    analyze_mock.assert_not_called()


def test_audit_analysis_error_returns_422(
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
        audit_analysis_route,
        "analyze_accounting_period",
        MagicMock(
            side_effect=AuditAnalysisError(
                "Audit analysis failed."
            )
        ),
    )

    response = client.get(
        f"/api/v1/audit-analysis/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Audit analysis could not be completed."
    )


def test_gemini_failure_keeps_deterministic_findings(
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

    mock_finding = AuditFinding(
        finding_id="test-finding",
        check_name="unbalanced_journal_entry",
        severity="high",
        title="Unbalanced entry",
        description="Debit and credit totals differ.",
        recommendation="Review the entry.",
        evidence={},
    )

    mock_result = SimpleNamespace(
        organization_id=organization_id,
        period_id=period_id,
        period_start="2026-01-01",
        period_end="2026-12-31",
        entries_reviewed=1,
        posted_entries_reviewed=1,
        findings=(mock_finding,),
        summary={
            "total": 1,
            "high": 1,
            "medium": 0,
            "low": 0,
        },
    )

    monkeypatch.setattr(
        audit_analysis_route,
        "analyze_accounting_period",
        MagicMock(return_value=mock_result),
    )

    monkeypatch.setattr(
        audit_analysis_route,
        "explain_audit_findings",
        MagicMock(
            side_effect=AuditExplanationError(
                "Simulated Gemini failure."
            )
        ),
    )

    response = client.get(
        f"/api/v1/audit-analysis/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["summary"]["total"] == 1
    assert result["findings"][0]["finding_id"] == "test-finding"
    assert result["ai_explanation_status"] == "unavailable"
    assert result["ai_explanations"] == []
