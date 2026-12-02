
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, func

from app.db.session import SessionLocal
from app.service.document_extractor import extract_pdf_pages
from app.service.financial_statement_extraction import (
    extract_financial_statement,
)
from app.service.financial_statement_storage import (
    save_financial_statement_items,
)

# Pydantic models: used for Gemini's extraction response.
from app.schemas.financial_statement_extraction import (
    FinancialStatementExtraction,
    FinancialStatementItem as ExtractionItem,
)

# SQLAlchemy model: used for database queries.
from app.models.financial_statement import (
    FinancialStatementItem as StoredFinancialStatementItem,
)

import app.service.financial_statement_extraction as extraction_service


ORGANIZATION_ID = UUID(
    "4fefa7b1-af79-4649-848f-ce086ee493da"
)

DOCUMENT_ID = UUID(
    "c2ea4016-c53d-4b73-8abd-32c1df2552b0"
)


def test_save_financial_statement_items(monkeypatch):

    # 1. Read the demo financial statement PDF.
    pdf_path = Path(
        "test_files/demo_financial_statement_2025.pdf"
    )

    pages = extract_pdf_pages(pdf_path.read_bytes())

    # 2. Simulate Gemini's structured extraction response.
    fake_extraction = FinancialStatementExtraction(
        statement_type="income_statement",
        reporting_period="Year ended 31 December 2025",
        currency="PKR",
        items=[
            ExtractionItem(
                original_label="Net profit after income tax",
                amount="270,000",
                currency="PKR",
                page_number=1,
                confidence=0.99,
                evidence_quote=(
                    "Net profit after income tax was PKR 270,000."
                ),
            ),
        ],
    )

    # 3. Replace the real Gemini API call with our mock.
    monkeypatch.setattr(
        extraction_service,
        "extract_financial_statement_with_gemini",
        lambda pages: fake_extraction,
    )

    # 4. Run the real extraction service and validation.
    extraction = extract_financial_statement(pages)

    # 5. Save the extracted financial items to PostgreSQL.
    with SessionLocal.begin() as session:

        saved_count = save_financial_statement_items(
            session,
            organization_id=ORGANIZATION_ID,
            source_document_id=DOCUMENT_ID,
            extraction=extraction,
        )

        assert saved_count == len(extraction.items)

    # 6. Verify the records after the transaction commits.
    with SessionLocal() as session:

        stored_count = session.scalar(
            select(func.count())
            .select_from(StoredFinancialStatementItem)
            .where(
                StoredFinancialStatementItem.organization_id
                == ORGANIZATION_ID,
                StoredFinancialStatementItem.source_document_id
                == DOCUMENT_ID,
            )
        )

        assert stored_count == len(extraction.items)

        # Find the net profit record.
        net_profit = session.scalar(
            select(StoredFinancialStatementItem).where(
                StoredFinancialStatementItem.organization_id
                == ORGANIZATION_ID,
                StoredFinancialStatementItem.source_document_id
                == DOCUMENT_ID,
                StoredFinancialStatementItem.original_label.ilike(
                    "%net profit%"
                ),
            )
        )

        # 7. Verify the extracted financial information.
        assert net_profit is not None
        assert net_profit.amount == 270000
        assert net_profit.currency == "PKR"
        assert net_profit.page_number == 1

        print("\nStored financial items:", stored_count)
        print("Net profit:", net_profit.amount)
        print("Currency:", net_profit.currency)
        print("Page:", net_profit.page_number)
