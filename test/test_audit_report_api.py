
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from unittest.mock import ANY, MagicMock
from app.api.dependencies import get_db, get_current_user
from app.api.routes import audit_report as audit_report_route
from app.main import app

from app.service.trial_balance import TrialBalanceError
from app.service.financial_statement import FinancialStatementError
from app.service.audit_analysis import AuditAnalysisError
from app.service.audit_explanation import AuditExplanationError
from unittest.mock import ANY, MagicMock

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


@pytest.fixture
def mock_organization():
    return SimpleNamespace(
        name="Test Organization",
    )


def setup_successful_report(
    db,
    mock_membership,
    mock_period,
    mock_organization,
    monkeypatch,
):
    # The route performs three scalar queries:
    # 1. Organization membership
    # 2. Accounting period
    # 3. Organization
    db.scalar.side_effect = [
        mock_membership,
        mock_period,
        mock_organization,
    ]

    monkeypatch.setattr(
        audit_report_route,
        "build_trial_balance",
        MagicMock(return_value=MagicMock()),
    )

    monkeypatch.setattr(
        audit_report_route,
        "build_financial_statements",
        MagicMock(return_value=MagicMock()),
    )

    mock_audit_result = SimpleNamespace(
        findings=(),
    )

    monkeypatch.setattr(
        audit_report_route,
        "analyze_accounting_period",
        MagicMock(return_value=mock_audit_result),
    )

    monkeypatch.setattr(
        audit_report_route,
        "explain_audit_findings",
        MagicMock(return_value=()),
    )
    
    # Prevent real transaction reconciliation during tests.
    monkeypatch.setattr(
      audit_report_route,
      "reconcile_transaction_candidates",
       MagicMock(
        return_value={
            "summary": {},
            "records_examined": 0,
            "bank_transactions_examined": 0,
            "comparison_transactions_examined": 0,
            "results": [],
            "limitations": [],
        }
    ),
)

# Prevent real Gemini API calls during tests.
    monkeypatch.setattr(
      audit_report_route,
      "analyze_financial_performance",
      MagicMock(return_value=None),
    )

    pdf_content = b"%PDF-1.4 test financial audit report"

    pdf_mock = MagicMock(return_value=pdf_content)

    monkeypatch.setattr(
        audit_report_route,
        "generate_audit_report_pdf",
        pdf_mock,
    )

    return pdf_mock, pdf_content


def test_successful_pdf_report_download(
    client,
    db,
    mock_membership,
    mock_period,
    mock_organization,
    monkeypatch,
):
    organization_id = mock_period.organization_id
    period_id = mock_period.id

    pdf_mock, pdf_content = setup_successful_report(
        db,
        mock_membership,
        mock_period,
        mock_organization,
        monkeypatch,
    )

    response = client.get(
        f"/api/v1/audit-reports/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 200
    assert response.content == pdf_content
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"

    pdf_mock.assert_called_once()

    pdf_kwargs = pdf_mock.call_args.kwargs

    assert pdf_kwargs["statements"] is not None
    assert pdf_kwargs["audit_result"] is not None
    assert pdf_kwargs["ai_explanations"] == ()
    assert pdf_kwargs["organization_name"] == "Test Organization"

    assert "financial_metrics" in pdf_kwargs
    assert "reconciliation" in pdf_kwargs
    assert "financial_analysis" in pdf_kwargs


def test_user_without_membership_gets_403(
    client,
    db,
    monkeypatch,
):
    organization_id = uuid4()
    period_id = uuid4()

    db.scalar.return_value = None

    report_mock = MagicMock()

    monkeypatch.setattr(
        audit_report_route,
        "generate_audit_report_pdf",
        report_mock,
    )

    response = client.get(
        f"/api/v1/audit-reports/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "You do not have access to this organization."
    )

    report_mock.assert_not_called()


def test_nonexistent_period_gets_404(
    client,
    db,
    mock_membership,
    monkeypatch,
):
    organization_id = uuid4()
    period_id = uuid4()

    # The organization lookup must not happen if the period is missing.
    db.scalar.side_effect = [
        mock_membership,
        None,
    ]

    report_mock = MagicMock()

    monkeypatch.setattr(
        audit_report_route,
        "generate_audit_report_pdf",
        report_mock,
    )

    response = client.get(
        f"/api/v1/audit-reports/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "Accounting period not found."
    )

    assert db.scalar.call_count == 2
    report_mock.assert_not_called()


def test_nonexistent_organization_gets_404(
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
        None,
    ]

    report_mock = MagicMock()

    monkeypatch.setattr(
        audit_report_route,
        "generate_audit_report_pdf",
        report_mock,
    )

    response = client.get(
        f"/api/v1/audit-reports/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found."

    report_mock.assert_not_called()


@pytest.mark.parametrize(
    "service_error",
    [
        TrialBalanceError,
        FinancialStatementError,
        AuditAnalysisError,
    ],
)
def test_invalid_accounting_data_returns_422(
    client,
    db,
    mock_membership,
    mock_period,
    mock_organization,
    monkeypatch,
    service_error,
):
    organization_id = mock_period.organization_id
    period_id = mock_period.id

    # The route performs three scalar queries before building statements.
    db.scalar.side_effect = [
        mock_membership,
        mock_period,
        mock_organization,
    ]

    monkeypatch.setattr(
        audit_report_route,
        "build_trial_balance",
        MagicMock(side_effect=service_error("Test failure")),
    )

    response = client.get(
        f"/api/v1/audit-reports/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Financial audit report could not be generated "
        "from the available accounting data."
    )


def test_gemini_failure_does_not_prevent_pdf_download(
    client,
    db,
    mock_membership,
    mock_period,
    mock_organization,
    monkeypatch,
):
    organization_id = mock_period.organization_id
    period_id = mock_period.id

    pdf_mock, pdf_content = setup_successful_report(
        db,
        mock_membership,
        mock_period,
        mock_organization,
        monkeypatch,
    )

    monkeypatch.setattr(
        audit_report_route,
        "explain_audit_findings",
        MagicMock(
            side_effect=AuditExplanationError(
                "Gemini unavailable"
            )
        ),
    )

    response = client.get(
        f"/api/v1/audit-reports/{period_id}",
        params={"organization_id": str(organization_id)},
    )

    assert response.status_code == 200
    assert response.content == pdf_content
    assert response.headers["content-type"] == "application/pdf"

    pdf_mock.assert_called_once()
