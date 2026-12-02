from pathlib import Path

from app.service.document_extractor import extract_pdf_pages


def test_extract_pdf_pages():
    pdf_path = Path("test_files/demo_financial_statement_2025.pdf")

    file_data = pdf_path.read_bytes()

    pages = extract_pdf_pages(file_data)

    # Check that pages were extracted
    assert len(pages) > 0

    # Check that page numbers start at 1 and are sequential
    page_numbers = [page["page_number"] for page in pages]

    assert page_numbers == list(range(1, len(pages) + 1))

    # Check that every extracted page contains text
    for page in pages:
        assert page["text"].strip()

    print(f"\nTotal pages extracted: {len(pages)}")

    for page in pages:
        print(f"\n--- Page {page['page_number']} ---")
        print(page["text"][:200])