
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from app.schemas.transaction_extraction import ExtractedTransaction


CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


def _issue(code: str, message: str, severity: str = "warning") -> dict:
    return {
        "code": code,
        "message": message,
        "severity": severity,
    }


def _parse_amount(value: str) -> Decimal | None:
    """Parse a positive decimal without guessing ambiguous formats."""

    if not value:
        return None

    cleaned = value.strip().replace(",", "")

    try:
        amount = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None

    if not amount.is_finite() or amount <= 0:
        return None

    return amount


def _parse_date(value: str | None) -> date | None:
    """Accept ISO dates only; do not guess ambiguous date formats."""

    if not value:
        return None

    try:
        return date.fromisoformat(value.strip())
    except (ValueError, TypeError):
        return None


def _normalize_currency(value: str | None) -> str | None:
    if not value:
        return None

    normalized = value.strip().upper()

    if not CURRENCY_PATTERN.fullmatch(normalized):
        return None

    return normalized


def validate_transaction(
    transaction: ExtractedTransaction,
) -> dict:
    """
    Validate one Gemini-extracted transaction.

    Returns normalized values and validation issues.
    This function never approves or posts transactions.
    """

    issues = []

    # -----------------------------------------
    # Amount validation
    # -----------------------------------------

    amount = _parse_amount(transaction.amount)

    if amount is None:
        issues.append(
            _issue(
                "invalid_amount",
                "Amount is missing, invalid, or not a positive number.",
                "error",
            )
        )

    # -----------------------------------------
    # Date validation
    # -----------------------------------------

    transaction_date = _parse_date(
        transaction.transaction_date
    )

    if not transaction.transaction_date:
        issues.append(
            _issue(
                "missing_transaction_date",
                "Transaction date was not identified.",
            )
        )
    elif transaction_date is None:
        issues.append(
            _issue(
                "invalid_or_ambiguous_date",
                "Date could not be safely interpreted as YYYY-MM-DD.",
                "error",
            )
        )

    # -----------------------------------------
    # Currency validation
    # -----------------------------------------

    currency = _normalize_currency(transaction.currency)

    if not transaction.currency:
        issues.append(
            _issue(
                "missing_currency",
                "Transaction currency was not identified.",
            )
        )
    elif currency is None:
        issues.append(
            _issue(
                "invalid_currency",
                "Currency must be an identifiable three-letter code.",
                "error",
            )
        )

    # -----------------------------------------
    # Description validation
    # -----------------------------------------

    description = transaction.description.strip()

    if not description:
        issues.append(
            _issue(
                "missing_description",
                "Transaction description is missing.",
                "error",
            )
        )

    # -----------------------------------------
    # Counterparty validation
    # -----------------------------------------

    counterparty = (
        transaction.counterparty.strip()
        if transaction.counterparty
        else None
    )

    if not counterparty:
        issues.append(
            _issue(
                "missing_counterparty",
                "Vendor, customer, or other counterparty was not identified.",
            )
        )

    # -----------------------------------------
    # Reference validation
    # -----------------------------------------

    reference = (
        transaction.reference.strip()
        if transaction.reference
        else None
    )

    if not reference:
        issues.append(
            _issue(
                "missing_reference",
                "No transaction reference was identified.",
            )
        )

    # -----------------------------------------
    # Debit / credit validation
    # -----------------------------------------

    direction = transaction.direction

    if direction not in {"debit", "credit", "unknown"}:
        issues.append(
            _issue(
                "invalid_direction",
                "Transaction direction is invalid.",
                "error",
            )
        )
        direction = "unknown"

    if direction == "unknown":
        issues.append(
            _issue(
                "unknown_direction",
                "Debit or credit direction requires review.",
            )
        )

    # -----------------------------------------
    # Evidence validation
    # -----------------------------------------

    evidence_quote = transaction.evidence_quote.strip()

    if not evidence_quote:
        issues.append(
            _issue(
                "missing_evidence",
                "No supporting source quotation was extracted.",
                "error",
            )
        )

    # -----------------------------------------
    # Confidence validation
    # -----------------------------------------

    confidence = transaction.confidence

    if confidence < 0.70:
        issues.append(
            _issue(
                "low_extraction_confidence",
                "Extraction confidence is below 70%.",
            )
        )

    # -----------------------------------------
    # Return normalized candidate data
    # -----------------------------------------

    return {
        "transaction_date": transaction_date,
        "description": description,
        "counterparty": counterparty,
        "reference": reference,
        "amount": amount,
        "currency": currency,
        "direction": direction,
        "extraction_confidence": confidence,
        "evidence_text": evidence_quote,
        "validation_issues": issues,
        "review_status": "pending_review",
    }


def build_duplicate_fingerprint(candidate: dict) -> tuple | None:
    """
    Build a conservative fingerprint for possible duplicate detection.

    This identifies possible duplicates; it does not prove that two
    transactions are duplicates.
    """

    amount = candidate.get("amount")
    transaction_date = candidate.get("transaction_date")
    currency = candidate.get("currency")

    if (
        amount is None
        or transaction_date is None
        or currency is None
    ):
        return None

    counterparty = (
        candidate.get("counterparty") or ""
    ).strip().casefold()

    reference = (
        candidate.get("reference") or ""
    ).strip().casefold()

    description = (
        candidate.get("description") or ""
    ).strip().casefold()

    return (
        transaction_date,
        amount,
        currency,
        counterparty,
        reference,
        description,
    )


def flag_possible_duplicates(candidates: list[dict]) -> list[dict]:
    """
    Flag repeated fingerprints within the supplied batch.

    Candidates remain pending review.
    """

    seen = set()

    for candidate in candidates:
        fingerprint = build_duplicate_fingerprint(candidate)

        if fingerprint is None:
            continue

        if fingerprint in seen:
            candidate["validation_issues"].append(
                _issue(
                    "possible_duplicate",
                    "Another extracted transaction has the same date, amount, currency, and identifying details.",
                )
            )
        else:
            seen.add(fingerprint)

    return candidates
