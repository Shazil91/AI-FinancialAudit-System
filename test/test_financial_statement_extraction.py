
from pathlib import Path

from app.service.document_extractor import extract_pdf_pages
from app.service.financial_statement_extraction import (
    extract_financial_statement,
)

from app.schemas.financial_statement_extraction import (
    FinancialStatementExtraction,
    FinancialStatementItem as ExtractionItem,
)

import app.service.financial_statement_extraction as extraction_service


def test_financial_statement_extraction(monkeypatch):

    # 1. Read the actual demo financial statement PDF.
    pdf_path = Path(
        "test_files/demo_financial_statement_2025.pdf"
    )

    file_data = pdf_path.read_bytes()

    # 2. Extract the PDF pages using the real extraction function.
    pages = extract_pdf_pages(file_data)

    # 3. Create a mock Gemini response.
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

    # 4. Replace the real Gemini API call with our mock.
    monkeypatch.setattr(
        extraction_service,
        "extract_financial_statement_with_gemini",
        lambda pages: fake_extraction,
    )

    # 5. Run the real financial statement extraction service.
    result = extract_financial_statement(pages)

    # 6. Display the extracted information.
    print("\nStatement type:", result.statement_type)
    print("Reporting period:", result.reporting_period)
    print("Currency:", result.currency)

    for item in result.items:
        print(
            f"\n{item.original_label}"
            f" | Amount: {item.amount}"
            f" | Currency: {item.currency}"
            f" | Page: {item.page_number}"
            f" | Confidence: {item.confidence}"
        )

    # 7. Verify the extraction results.
    assert result.statement_type == "income_statement"
    assert result.reporting_period == "Year ended 31 December 2025"
    assert result.currency == "PKR"

    assert result.items

    net_profit = next(
        (
            item
            for item in result.items
            if "net profit" in item.original_label.lower()
        ),
        None,
    )

    assert net_profit is not None
    assert net_profit.amount == "270,000"
    assert net_profit.currency == "PKR"
    assert net_profit.page_number == 1
    assert net_profit.confidence == 0.99
