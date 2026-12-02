from decimal import Decimal, InvalidOperation

from app.core.gemini import (
    extract_financial_statement_with_gemini,
)
from app.schemas.financial_statement_extraction import (
    FinancialStatementExtraction,
)


class FinancialStatementExtractionError(Exception):
    """Raised when financial statement extraction fails."""


def extract_financial_statement(
    pages: list[dict],
) -> FinancialStatementExtraction:
    """
    Extract financial statement data and validate its page references
    and monetary amounts.
    """

    if not pages:
        raise ValueError("Pages cannot be empty.")

    try:
        result = extract_financial_statement_with_gemini(pages)

        available_pages = {
            page["page_number"]: page["text"]
            for page in pages
        }

        for item in result.items:

            # Ensure the referenced page actually exists.
            if item.page_number not in available_pages:
                raise ValueError(
                    f"Invalid page number: {item.page_number}"
                )

            # Validate the amount using Decimal.
            amount_text = item.amount.strip().replace(",", "")

            if amount_text.startswith("(") and amount_text.endswith(")"):
                amount_text = "-" + amount_text[1:-1]

            try:
                Decimal(amount_text)
            except InvalidOperation as exc:
                raise ValueError(
                    f"Invalid financial amount: {item.amount}"
                ) from exc

        return result

    except Exception as exc:
        raise FinancialStatementExtractionError(
            "Financial statement extraction failed."
        ) from exc