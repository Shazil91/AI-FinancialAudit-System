
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.schemas.audit_explanation import (
    AuditExplanationResponse,
    FindingExplanation,
)
from app.service.audit_analysis import AuditFinding
from app.service import audit_explanation as explanation_service
from app.service.audit_explanation import (
    AuditExplanationError,
    explain_audit_findings,
)


@pytest.fixture
def sample_finding():
    return AuditFinding(
        finding_id="unbalanced-entry-test-1",
        check_name="unbalanced_journal_entry",
        severity="high",
        title="Posted journal entry is not balanced",
        description="Entry JE-001 has debits of 1000 and credits of 900.",
        recommendation="Review and correct the journal entry.",
        evidence={
            "journal_entry_id": str(uuid4()),
            "reference": "JE-001",
            "total_debits": "1000",
            "total_credits": "900",
            "difference": "100",
        },
    )


def test_successful_explanation_generation(
    sample_finding,
    monkeypatch,
):
    expected = AuditExplanationResponse(
        explanations=[
            FindingExplanation(
                finding_id=sample_finding.finding_id,
                explanation=(
                    "The recorded debit and credit totals differ."
                ),
                risk_context=(
                    "An unbalanced entry may affect the accuracy "
                    "of the accounting records."
                ),
                recommended_actions=[
                    "Inspect the original journal entry.",
                    "Verify the supporting documentation.",
                ],
                limitations=(
                    "This finding alone does not establish fraud "
                    "or determine the cause of the difference."
                ),
            )
        ]
    )

    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = (
        MagicMock(parsed=expected, text=None)
    )

    monkeypatch.setattr(
        explanation_service,
        "client",
        fake_client,
    )

    result = explain_audit_findings([sample_finding])

    assert len(result) == 1
    assert result[0].finding_id == sample_finding.finding_id
    assert result[0].explanation.startswith(
        "The recorded debit"
    )

    fake_client.models.generate_content.assert_called_once()


def test_empty_findings_do_not_call_gemini(monkeypatch):
    fake_client = MagicMock()

    monkeypatch.setattr(
        explanation_service,
        "client",
        fake_client,
    )

    result = explain_audit_findings([])

    assert result == ()
    fake_client.models.generate_content.assert_not_called()


def test_unknown_finding_id_is_rejected(
    sample_finding,
    monkeypatch,
):
    invalid_response = AuditExplanationResponse(
        explanations=[
            FindingExplanation(
                finding_id="invented-finding-id",
                explanation="An explanation.",
                risk_context="A possible risk.",
                recommended_actions=["Review the records."],
                limitations="The evidence is limited.",
            )
        ]
    )

    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = (
        MagicMock(parsed=invalid_response, text=None)
    )

    monkeypatch.setattr(
        explanation_service,
        "client",
        fake_client,
    )

    with pytest.raises(AuditExplanationError):
        explain_audit_findings([sample_finding])


def test_gemini_failure_raises_safe_error(
    sample_finding,
    monkeypatch,
):
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = RuntimeError(
        "Simulated Gemini failure"
    )

    monkeypatch.setattr(
        explanation_service,
        "client",
        fake_client,
    )

    with pytest.raises(
        AuditExplanationError,
        match="AI explanations could not be generated",
    ):
        explain_audit_findings([sample_finding])
