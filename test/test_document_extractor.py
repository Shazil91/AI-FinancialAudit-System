import pymupdf
import pytest

from app.service.document_extractor import (
    DocumentExtractionError,
    extract_pdf_text,
)
from io import BytesIO
from docx import Document
import openpyxl
from app.service.document_extractor import extract_excel_text
from app.service.document_extractor import extract_docx_text
from app.service.document_extractor import extract_csv_text
from app.service.document_extractor import extract_document_text
from app.service.document_extractor import validate_document_format
def create_test_pdf(text: str | None = "Hello Financial Audit"):
    """Create a PDF in memory for testing."""

    pdf = pymupdf.open()

    page = pdf.new_page()

    if text:
        page.insert_text(
            (72, 72),
            text,
        )

    file_data = pdf.tobytes()

    pdf.close()

    return file_data


def test_extract_pdf_text():
    file_data = create_test_pdf(
        "Invoice Number: INV-001"
    )

    result = extract_pdf_text(file_data)

    assert "Invoice Number: INV-001" in result
    assert "--- Page 1 ---" in result


def test_extract_pdf_text_from_multiple_pages():
    pdf = pymupdf.open()

    first_page = pdf.new_page()
    first_page.insert_text((72, 72), "First page")

    second_page = pdf.new_page()
    second_page.insert_text((72, 72), "Second page")

    file_data = pdf.tobytes()
    pdf.close()

    result = extract_pdf_text(file_data)

    assert "First page" in result
    assert "Second page" in result
    assert "--- Page 1 ---" in result
    assert "--- Page 2 ---" in result


def test_empty_pdf_data_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="cannot be empty",
    ):
        extract_pdf_text(b"")


def test_non_bytes_pdf_data_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="must be bytes",
    ):
        extract_pdf_text("not a PDF")


def test_invalid_pdf_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="Could not read the PDF",
    ):
        extract_pdf_text(b"This is not a PDF file")


def test_pdf_without_selectable_text_is_rejected():
    file_data = create_test_pdf(text=None)

    with pytest.raises(
        DocumentExtractionError,
        match="No selectable text found",
    ):
        extract_pdf_text(file_data)
        
def create_test_docx():
    """Create a Word document in memory for testing."""

    document = Document()

    document.add_paragraph("Invoice Number: INV-001")
    document.add_paragraph("Customer: ABC Company")

    table = document.add_table(
        rows=2,
        cols=2,
    )

    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Price"

    table.cell(1, 0).text = "Laptop"
    table.cell(1, 1).text = "$1000"

    file_data = BytesIO()

    document.save(file_data)

    return file_data.getvalue()


def test_extract_docx_paragraphs():
    file_data = create_test_docx()

    result = extract_docx_text(file_data)

    assert "Invoice Number: INV-001" in result
    assert "Customer: ABC Company" in result


def test_extract_docx_tables():
    file_data = create_test_docx()

    result = extract_docx_text(file_data)

    assert "--- Table 1 ---" in result
    assert "Item | Price" in result
    assert "Laptop | $1000" in result


def test_empty_docx_data_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="cannot be empty",
    ):
        extract_docx_text(b"")


def test_non_bytes_docx_data_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="must be bytes",
    ):
        extract_docx_text("not a DOCX")


def test_invalid_docx_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="Could not read the DOCX",
    ):
        extract_docx_text(b"This is not a Word document")


def test_docx_without_content_is_rejected():
    document = Document()

    file_data = BytesIO()
    document.save(file_data)

    with pytest.raises(
        DocumentExtractionError,
        match="No extractable text found",
    ):
        extract_docx_text(file_data.getvalue())
        
def create_test_excel():
    """Create an Excel workbook in memory."""

    workbook = openpyxl.Workbook()

    # First worksheet.
    worksheet = workbook.active
    worksheet.title = "Income Statement"

    worksheet.append(["Account", "Amount"])
    worksheet.append(["Revenue", 100000])
    worksheet.append(["Expenses", 40000])
    worksheet.append(["Net Income", "=B2-B3"])

    # Second worksheet.
    second_sheet = workbook.create_sheet("Balance Sheet")

    second_sheet.append(["Account", "Amount"])
    second_sheet.append(["Assets", 200000])
    second_sheet.append(["Liabilities", 50000])

    file_data = BytesIO()

    workbook.save(file_data)
    workbook.close()

    return file_data.getvalue()


def test_extract_excel_multiple_worksheets():
    file_data = create_test_excel()

    result = extract_excel_text(file_data)

    assert "--- Worksheet: Income Statement ---" in result
    assert "--- Worksheet: Balance Sheet ---" in result


def test_extract_excel_cell_values():
    file_data = create_test_excel()

    result = extract_excel_text(file_data)

    assert "Revenue" in result
    assert "100000" in result
    assert "Expenses" in result
    assert "40000" in result


def test_extract_excel_formulas():
    file_data = create_test_excel()

    result = extract_excel_text(file_data)

    assert "=B2-B3" in result


def test_empty_excel_data_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="cannot be empty",
    ):
        extract_excel_text(b"")


def test_non_bytes_excel_data_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="must be bytes",
    ):
        extract_excel_text("not an Excel file")


def test_invalid_excel_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="Could not read the Excel",
    ):
        extract_excel_text(b"This is not an Excel file")


def test_excel_without_content_is_rejected():
    workbook = openpyxl.Workbook()

    file_data = BytesIO()
    workbook.save(file_data)
    workbook.close()

    with pytest.raises(
        DocumentExtractionError,
        match="No extractable data found",
    ):
        extract_excel_text(file_data.getvalue())
    
def test_extract_csv_rows():
    csv_content = (
        "Account,Debit,Credit\n"
        "Cash,1000,0\n"
        "Sales,0,1000\n"
    )

    result = extract_csv_text(
        csv_content.encode("utf-8")
    )

    assert "Account | Debit | Credit" in result
    assert "Cash | 1000 | 0" in result
    assert "Sales | 0 | 1000" in result


def test_extract_csv_removes_empty_rows():
    csv_content = (
        "Account,Amount\n"
        "Cash,1000\n"
        "\n"
        "Sales,2000\n"
    )

    result = extract_csv_text(
        csv_content.encode("utf-8")
    )

    assert "Cash | 1000" in result
    assert "Sales | 2000" in result
    assert result.count("\n") == 2


def test_extract_csv_utf8_bom():
    csv_content = (
        "\ufeffAccount,Amount\n"
        "Cash,1000\n"
    )

    result = extract_csv_text(
        csv_content.encode("utf-8")
    )

    assert "Account | Amount" in result
    assert "\ufeff" not in result


def test_empty_csv_data_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="cannot be empty",
    ):
        extract_csv_text(b"")


def test_non_bytes_csv_data_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="must be bytes",
    ):
        extract_csv_text("Account,Amount")


def test_invalid_csv_encoding_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="Could not read the CSV",
    ):
        extract_csv_text(b"\xff\xfe\xff")


def test_csv_without_content_is_rejected():
    csv_content = "\n\n   \n"

    with pytest.raises(
        DocumentExtractionError,
        match="No extractable data found",
    ):
        extract_csv_text(
            csv_content.encode("utf-8")
        )

def test_central_extractor_with_pdf():
    file_data = create_test_pdf("Financial Report")

    result = extract_document_text(
        file_data,
        "report.pdf",
    )

    assert "Financial Report" in result


def test_central_extractor_with_docx():
    file_data = create_test_docx()

    result = extract_document_text(
        file_data,
        "invoice.docx",
    )

    assert "Invoice Number: INV-001" in result


def test_central_extractor_with_excel():
    file_data = create_test_excel()

    result = extract_document_text(
        file_data,
        "trial_balance.xlsx",
    )

    assert "Income Statement" in result
    assert "Balance Sheet" in result
    assert "Revenue" in result
    assert "100000" in result

def test_central_extractor_with_csv():
    csv_content = (
        "Account,Debit,Credit\n"
        "Cash,1000,0\n"
        "Sales,0,1000\n"
    )

    result = extract_document_text(
        csv_content.encode("utf-8"),
        "ledger.csv",
    )

    assert "Cash | 1000 | 0" in result


def test_central_extractor_rejects_unsupported_format():
    with pytest.raises(
        DocumentExtractionError,
        match="Unsupported document format",
    ):
        extract_document_text(
            b"Some document data",
            "report.txt",
        )


def test_central_extractor_rejects_empty_filename():
    with pytest.raises(
        DocumentExtractionError,
        match="valid filename",
    ):
        extract_document_text(
            b"Some document data",
            "",
        )


def test_central_extractor_rejects_empty_file():
    with pytest.raises(
        DocumentExtractionError,
        match="cannot be empty",
    ):
        extract_document_text(
            b"",
            "report.pdf",
        )


def test_central_extractor_rejects_non_bytes_data():
    with pytest.raises(
        DocumentExtractionError,
        match="must be bytes",
    ):
        extract_document_text(
            "not bytes",
            "report.pdf",
        )
        
def test_pdf_with_wrong_extension_is_rejected():
    file_data = b"This is not a PDF."

    with pytest.raises(
        DocumentExtractionError,
        match="does not match PDF",
    ):
        validate_document_format(
            file_data,
            "report.pdf",
        )


def test_docx_with_wrong_content_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="not a valid ZIP",
    ):
        validate_document_format(
            b"This is not a Word document.",
            "report.docx",
        )


def test_xlsx_with_docx_content_is_rejected():
    file_data = create_test_docx()

    with pytest.raises(
        DocumentExtractionError,
        match="does not match .xlsx",
    ):
        validate_document_format(
            file_data,
            "report.xlsx",
        )


def test_docx_with_xlsx_content_is_rejected():
    file_data = create_test_excel()

    with pytest.raises(
        DocumentExtractionError,
        match="does not match .docx",
    ):
        validate_document_format(
            file_data,
            "report.docx",
        )


def test_valid_pdf_signature_is_accepted():
    file_data = create_test_pdf("Financial Report")

    validate_document_format(
        file_data,
        "report.pdf",
    )


def test_valid_docx_signature_is_accepted():
    file_data = create_test_docx()

    validate_document_format(
        file_data,
        "report.docx",
    )


def test_valid_xlsx_signature_is_accepted():
    file_data = create_test_excel()

    validate_document_format(
        file_data,
        "report.xlsx",
    )


def test_valid_csv_encoding_is_accepted():
    file_data = "Account,Amount\nCash,1000".encode("utf-8")

    validate_document_format(
        file_data,
        "ledger.csv",
    )


def test_csv_with_invalid_encoding_is_rejected():
    with pytest.raises(
        DocumentExtractionError,
        match="UTF-8 encoding",
    ):
        validate_document_format(
            b"\xff\xfe\xff",
            "ledger.csv",
        )