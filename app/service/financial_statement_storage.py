from decimal import Decimal, InvalidOperation

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.financial_statement import FinancialStatementItem
from app.schemas.financial_statement_extraction import (
    FinancialStatementExtraction,
)


class FinancialStatementStorageError(Exception):
    """Raised when financial statement data cannot be stored."""


def _parse_financial_amount(amount_text: str) -> Decimal:
    """Convert a reported amount into a Decimal."""

    normalized = amount_text.strip().replace(",", "")

    # Convert accounting-style negative amounts:
    # (1,400,000) -> -1400000
    if normalized.startswith("(") and normalized.endswith(")"):
        normalized = "-" + normalized[1:-1]

    try:
        amount = Decimal(normalized)

        if not amount.is_finite():
            raise ValueError("Financial amount must be finite.")

        return amount

    except InvalidOperation as exc:
        raise ValueError(
            f"Invalid financial amount: {amount_text}"
        ) from exc


def save_financial_statement_items(
    session: Session,
    *,
    organization_id,
    source_document_id,
    extraction: FinancialStatementExtraction,
) -> int:
    """
    Replace existing extracted financial items and save the new ones.

    The caller is responsible for managing the database transaction.
    """

    if not extraction.items:
        raise ValueError("No financial statement items to save.")

    try:
        # 1. Remove previously extracted items for this document.
        session.execute(
            delete(FinancialStatementItem).where(
                FinancialStatementItem.organization_id == organization_id,
                FinancialStatementItem.source_document_id == source_document_id,
            )
        )

        # 2. Prepare new database records.
        records = []

        for item in extraction.items:

            amount = _parse_financial_amount(item.amount)

            currency = item.currency or extraction.currency

            if currency is not None:
                currency = currency.upper()

                if len(currency) != 3:
                    raise ValueError(
                        f"Invalid currency code: {currency}"
                    )

            records.append(
                FinancialStatementItem(
                    organization_id=organization_id,
                    source_document_id=source_document_id,
                    statement_type=extraction.statement_type,
                    reporting_period=extraction.reporting_period,
                    original_label=item.original_label,
                    reported_amount_text=item.amount,
                    amount=amount,
                    currency=currency,
                    page_number=item.page_number,
                    confidence=Decimal(str(item.confidence)),
                    evidence_quote=item.evidence_quote,
                )
            )

        # 3. Add all new records.
        session.add_all(records)

        # Flush sends the records to PostgreSQL without committing.
        session.flush()

        return len(records)

    except Exception as exc:
        raise FinancialStatementStorageError(
            "Could not save financial statement items."
        ) from exc