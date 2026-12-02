import csv
import zlib
import threading

from io import BytesIO, StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import openpyxl
import pymupdf
from docx import Document


# ============================================================
# CONFIGURATION: DOCUMENT SECURITY LIMITS
# ============================================================

MAX_DOCUMENT_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_EXTRACTED_TEXT_CHARS = 5_000_000

MAX_PDF_PAGES = 500

# Office document ZIP limits
MAX_ZIP_ENTRIES = 1000
MAX_ZIP_TOTAL_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_ZIP_SINGLE_FILE_BYTES = 50 * 1024 * 1024
MAX_ZIP_COMPRESSION_RATIO = 200

# Excel limits
MAX_EXCEL_WORKSHEETS = 50
MAX_EXCEL_ROWS = 100_000
MAX_EXCEL_COLUMNS = 200
MAX_EXCEL_CELLS = 500_000

# CSV limits
MAX_CSV_ROWS = 100_000
MAX_CSV_COLUMNS = 200
MAX_CSV_FIELD_SIZE = 1_000_000

# csv.field_size_limit is process-wide.
# This lock prevents concurrent calls through this module
# from changing the setting while another call is using it.
_CSV_FIELD_SIZE_LOCK = threading.Lock()


# ============================================================
# CUSTOM EXCEPTION
# ============================================================

class DocumentExtractionError(Exception):
    """Raised when document validation or extraction fails."""


# ============================================================
# COMMON VALIDATION HELPERS
# ============================================================

def _validate_file_data(file_data: bytes) -> None:
    """Validate document type, emptiness, and maximum file size."""

    if not isinstance(file_data, bytes):
        raise DocumentExtractionError(
            "Document data must be bytes."
        )

    if not file_data:
        raise DocumentExtractionError(
            "Document file cannot be empty."
        )

    if len(file_data) > MAX_DOCUMENT_SIZE_BYTES:
        raise DocumentExtractionError(
            "Document exceeds the maximum allowed size of 25 MB."
        )


def _append_limited(
    content: list[str],
    text: str,
    current_size: int,
    separator_chars: int = 1,
) -> int:
    """
    Append text while enforcing the extracted-text character limit.

    separator_chars accounts for the separator used when the final
    list is joined into a string.
    """

    new_size = current_size + len(text) + separator_chars

    if new_size > MAX_EXTRACTED_TEXT_CHARS:
        raise DocumentExtractionError(
            "Extracted document text exceeds the maximum allowed size."
        )

    content.append(text)

    return new_size


def _get_file_extension(filename: str) -> str:
    """Return a normalized file extension."""

    if not isinstance(filename, str) or not filename.strip():
        raise DocumentExtractionError(
            "A valid filename is required."
        )

    return Path(filename).suffix.lower()


# ============================================================
# PDF VALIDATION
# ============================================================

def _validate_pdf(file_data: bytes) -> None:
    """
    Validate the PDF signature and ensure the document can be opened
    and does not exceed the permitted page count.
    """

    if not file_data.startswith(b"%PDF-"):
        raise DocumentExtractionError(
            "Could not read the PDF document. "
            "File content does not match PDF format."
        )

    try:
        with pymupdf.open(
            stream=file_data,
            filetype="pdf",
        ) as pdf:

            if pdf.page_count == 0:
                raise DocumentExtractionError(
                    "PDF document contains no pages."
                )

            if pdf.page_count > MAX_PDF_PAGES:
                raise DocumentExtractionError(
                    "PDF exceeds the maximum allowed page count."
                )

    except DocumentExtractionError:
        raise

    except Exception as exc:
        raise DocumentExtractionError(
            "Could not read the PDF document."
        ) from exc


# ============================================================
# PDF EXTRACTION
# ============================================================

def extract_pdf_pages(file_data: bytes) -> list[dict]:
    """Extract PDF text while preserving individual page numbers."""

    _validate_file_data(file_data)
    _validate_pdf(file_data)

    try:
        extracted_pages = []
        total_chars = 0

        with pymupdf.open(
            stream=file_data,
            filetype="pdf",
        ) as pdf:

            for page_number, page in enumerate(pdf, start=1):

                page_text = page.get_text("text").strip()

                if not page_text:
                    continue

                total_chars += len(page_text)

                if total_chars > MAX_EXTRACTED_TEXT_CHARS:
                    raise DocumentExtractionError(
                        "Extracted PDF text exceeds the maximum allowed size."
                    )

                extracted_pages.append({
                    "page_number": page_number,
                    "text": page_text,
                })

        if not extracted_pages:
            raise DocumentExtractionError(
                "No selectable text found in PDF. "
                "The document may be scanned or image-based."
            )

        return extracted_pages

    except DocumentExtractionError:
        raise

    except Exception as exc:
        raise DocumentExtractionError(
            "Could not read the PDF document."
        ) from exc


def extract_pdf_text(file_data: bytes) -> str:
    """Extract text from a PDF stored as bytes."""

    extracted_pages = extract_pdf_pages(file_data)

    extracted_content = []
    total_chars = 0

    for page in extracted_pages:

        page_content = (
            f"--- Page {page['page_number']} ---\n"
            f"{page['text']}"
        )

        total_chars = _append_limited(
            extracted_content,
            page_content,
            total_chars,
            separator_chars=2,
        )

    return "\n\n".join(extracted_content)


# ============================================================
# OFFICE DOCUMENT VALIDATION
# ============================================================

def _validate_office_archive(
    file_data: bytes,
    file_extension: str,
) -> None:
    """
    Validate DOCX/XLSX ZIP archives.

    Checks:
    - ZIP validity
    - Required Office files
    - Duplicate ZIP entry names
    - Encrypted entries
    - ZIP entry count
    - Individual uncompressed entry size
    - Total uncompressed size
    - Compression ratio
    - Actual decompressed data size
    - ZIP entry integrity
    """

    if file_extension == ".docx":
        required_files = {
            "[Content_Types].xml",
            "word/document.xml",
        }

    elif file_extension == ".xlsx":
        required_files = {
            "[Content_Types].xml",
            "xl/workbook.xml",
        }

    else:
        raise DocumentExtractionError(
            "Unsupported Office document format."
        )

    try:
        with ZipFile(BytesIO(file_data)) as archive:

            entries = archive.infolist()

            # 1. Limit the number of ZIP entries.
            if len(entries) > MAX_ZIP_ENTRIES:
                raise DocumentExtractionError(
                    "Office document contains too many ZIP entries."
                )

            # 2. Check duplicate entry names.
            file_names = {
                entry.filename
                for entry in entries
            }

            if len(file_names) != len(entries):
                raise DocumentExtractionError(
                    "Office document contains duplicate ZIP entries."
                )

            # 3. Check required Office files.
            if not required_files.issubset(file_names):
                raise DocumentExtractionError(
                    f"File content does not match {file_extension} format."
                )

            # 4. Check metadata-based aggregate size before reading.
            metadata_total = sum(
                entry.file_size
                for entry in entries
            )

            if metadata_total > MAX_ZIP_TOTAL_UNCOMPRESSED_BYTES:
                raise DocumentExtractionError(
                    "Office document exceeds the maximum uncompressed size."
                )

            actual_total_uncompressed = 0

            # 5. Validate and read every ZIP entry.
            for entry in entries:

                # Reject encrypted entries.
                if entry.flag_bits & 0x1:
                    raise DocumentExtractionError(
                        "Encrypted Office documents are not supported."
                    )

                # Reject oversized individual entries.
                if entry.file_size > MAX_ZIP_SINGLE_FILE_BYTES:
                    raise DocumentExtractionError(
                        "Office document contains an excessively large ZIP entry."
                    )

                # Validate compression metadata.
                if entry.compress_size == 0 and entry.file_size > 0:
                    raise DocumentExtractionError(
                        "Office document contains an invalid ZIP compression ratio."
                    )

                if entry.compress_size > 0:

                    compression_ratio = (
                        entry.file_size / entry.compress_size
                    )

                    if compression_ratio > MAX_ZIP_COMPRESSION_RATIO:
                        raise DocumentExtractionError(
                            "Office document exceeds the maximum ZIP compression ratio."
                        )

                # Read in chunks rather than loading the entire
                # decompressed entry into memory.
                actual_entry_size = 0

                with archive.open(entry) as zip_file:

                    while True:

                        chunk = zip_file.read(64 * 1024)

                        if not chunk:
                            break

                        chunk_size = len(chunk)

                        actual_entry_size += chunk_size
                        actual_total_uncompressed += chunk_size

                        # Enforce actual individual entry size.
                        if actual_entry_size > MAX_ZIP_SINGLE_FILE_BYTES:
                            raise DocumentExtractionError(
                                "Office document contains an oversized ZIP entry."
                            )

                        # Enforce actual aggregate decompressed size.
                        if (
                            actual_total_uncompressed
                            > MAX_ZIP_TOTAL_UNCOMPRESSED_BYTES
                        ):
                            raise DocumentExtractionError(
                                "Office document exceeds the maximum uncompressed size."
                            )

                # Compare actual decompressed size with ZIP metadata.
                if actual_entry_size != entry.file_size:
                    raise DocumentExtractionError(
                        "Office document contains a corrupted ZIP entry."
                    )

    except DocumentExtractionError:
        raise

    except (
        BadZipFile,
        OSError,
        RuntimeError,
        EOFError,
        zlib.error,
    ) as exc:

        if file_extension == ".docx":
            message = (
                "Could not read the DOCX document: "
                "file is not a valid ZIP container."
            )
        else:
            message = (
                "Could not read the Excel document: "
                "file is not a valid ZIP container."
            )

        raise DocumentExtractionError(message) from exc

    except Exception as exc:
        raise DocumentExtractionError(
            "Could not validate Office document."
        ) from exc


# ============================================================
# DOCX EXTRACTION
# ============================================================

def extract_docx_text(file_data: bytes) -> str:
    """Extract paragraphs and tables from a Word document."""

    _validate_file_data(file_data)

    _validate_office_archive(
        file_data,
        ".docx",
    )

    try:
        document = Document(BytesIO(file_data))

        extracted_content = []
        total_chars = 0

        # 1. Extract paragraphs.
        for paragraph in document.paragraphs:

            paragraph_text = paragraph.text.strip()

            if not paragraph_text:
                continue

            total_chars = _append_limited(
                extracted_content,
                paragraph_text,
                total_chars,
            )

        # 2. Extract tables.
        for table_number, table in enumerate(
            document.tables,
            start=1,
        ):

            table_header = f"--- Table {table_number} ---"

            table_rows = []

            for row in table.rows:

                row_values = [
                    cell.text.strip()
                    for cell in row.cells
                ]

                row_text = " | ".join(row_values)

                if row_text.strip():
                    table_rows.append(row_text)

            # Do not add an empty table header when the table
            # contains no extractable text.
            if not table_rows:
                continue

            total_chars = _append_limited(
                extracted_content,
                table_header,
                total_chars,
            )

            for row_text in table_rows:

                total_chars = _append_limited(
                    extracted_content,
                    row_text,
                    total_chars,
                )

        if not extracted_content:
            raise DocumentExtractionError(
                "No extractable text found in DOCX document."
            )

        return "\n".join(extracted_content)

    except DocumentExtractionError:
        raise

    except Exception as exc:
        raise DocumentExtractionError(
            "Could not read the DOCX document."
        ) from exc


# ============================================================
# EXCEL EXTRACTION
# ============================================================

def extract_excel_text(file_data: bytes) -> str:
    """
    Extract cell values from all worksheets in an Excel file.

    Enforces:
    - Worksheet limit
    - Row limit
    - Column limit
    - Iterated cell limit
    - Extracted text limit

    Iteration is explicitly bounded so an unexpectedly large
    worksheet cannot cause unbounded iteration.
    """

    _validate_file_data(file_data)

    _validate_office_archive(
        file_data,
        ".xlsx",
    )

    workbook = None

    try:
        workbook = openpyxl.load_workbook(
            BytesIO(file_data),
            read_only=True,
            data_only=False,
            keep_links=False,
        )

        worksheets = workbook.worksheets

        if len(worksheets) > MAX_EXCEL_WORKSHEETS:
            raise DocumentExtractionError(
                "Excel document contains too many worksheets."
            )

        extracted_content = []
        total_chars = 0
        total_cells = 0
        has_content = False

        for worksheet in worksheets:

            # Check dimensions reported by the worksheet.
            max_row = worksheet.max_row or 0
            max_column = worksheet.max_column or 0

            if max_row > MAX_EXCEL_ROWS:
                raise DocumentExtractionError(
                    "Excel worksheet contains too many rows."
                )

            if max_column > MAX_EXCEL_COLUMNS:
                raise DocumentExtractionError(
                    "Excel worksheet contains too many columns."
                )

            worksheet_has_content = False

            # Explicit bounds protect against unexpectedly large
            # worksheet dimensions.
            for row_number, row in enumerate(
                worksheet.iter_rows(
                    min_row=1,
                    max_row=MAX_EXCEL_ROWS + 1,
                    min_col=1,
                    max_col=MAX_EXCEL_COLUMNS + 1,
                ),
                start=1,
            ):

                # Check for actual content beyond the permitted row limit.
                if row_number > MAX_EXCEL_ROWS:

                    if any(cell.value is not None for cell in row):
                        raise DocumentExtractionError(
                            "Excel worksheet contains too many rows."
                        )

                    continue

                row_values = []

                for column_number, cell in enumerate(row, start=1):

                    total_cells += 1

                    if total_cells > MAX_EXCEL_CELLS:
                        raise DocumentExtractionError(
                            "Excel document contains too many cells."
                        )

                    # Check for actual content beyond the permitted
                    # column limit.
                    if column_number > MAX_EXCEL_COLUMNS:

                        if cell.value is not None:
                            raise DocumentExtractionError(
                                "Excel worksheet contains too many columns."
                            )

                        continue

                    if cell.value is None:
                        continue

                    value = cell.value

                    if isinstance(value, str) and not value.strip():
                        continue

                    row_values.append(
                        f"{cell.coordinate}={value!r}"
                    )

                if not row_values:
                    continue

                row_text = " | ".join(row_values)

                # Add the worksheet heading only when the first
                # nonempty row is found.
                if not worksheet_has_content:

                    worksheet_header = (
                        f"--- Worksheet: {worksheet.title} ---"
                    )

                    total_chars = _append_limited(
                        extracted_content,
                        worksheet_header,
                        total_chars,
                    )

                    worksheet_has_content = True
                    has_content = True

                total_chars = _append_limited(
                    extracted_content,
                    row_text,
                    total_chars,
                )

        if not has_content:
            raise DocumentExtractionError(
                "No extractable data found in Excel document."
            )

        return "\n".join(extracted_content)

    except DocumentExtractionError:
        raise

    except Exception as exc:
        raise DocumentExtractionError(
            "Could not read the Excel document."
        ) from exc

    finally:

        if workbook is not None:
            workbook.close()


# ============================================================
# CSV EXTRACTION
# ============================================================

def extract_csv_text(file_data: bytes) -> str:
    """
    Extract rows and columns from a CSV file.

    Enforces:
    - Row limit
    - Column limit
    - Field-size limit
    - Extracted-text limit

    Restores csv.field_size_limit after extraction because that
    setting is shared across the Python process.
    """

    _validate_file_data(file_data)

    try:
        csv_text = file_data.decode("utf-8-sig")

        # newline="" allows the CSV parser to handle line endings
        # and quoted fields correctly.
        csv_file = StringIO(
            csv_text,
            newline="",
        )

        extracted_rows = []
        total_chars = 0

        with _CSV_FIELD_SIZE_LOCK:

            previous_field_size = csv.field_size_limit()

            try:
                csv.field_size_limit(MAX_CSV_FIELD_SIZE)

                reader = csv.reader(csv_file)

                for row_number, row in enumerate(
                    reader,
                    start=1,
                ):

                    if row_number > MAX_CSV_ROWS:
                        raise DocumentExtractionError(
                            "CSV document contains too many rows."
                        )

                    if len(row) > MAX_CSV_COLUMNS:
                        raise DocumentExtractionError(
                            "CSV document contains too many columns."
                        )

                    cleaned_row = [
                        cell.strip()
                        for cell in row
                    ]

                    if not any(cleaned_row):
                        continue

                    row_text = " | ".join(cleaned_row)

                    total_chars = _append_limited(
                        extracted_rows,
                        row_text,
                        total_chars,
                    )

            finally:
                csv.field_size_limit(previous_field_size)

        if not extracted_rows:
            raise DocumentExtractionError(
                "No extractable data found in CSV file."
            )

        return "\n".join(extracted_rows)

    except DocumentExtractionError:
        raise

    except UnicodeDecodeError as exc:
        raise DocumentExtractionError(
            "Could not read the CSV document. "
            "CSV file must use UTF-8 encoding."
        ) from exc

    except csv.Error as exc:
        raise DocumentExtractionError(
            "Could not read the CSV document. "
            "The CSV structure is invalid or exceeds its limits."
        ) from exc

    except Exception as exc:
        raise DocumentExtractionError(
            "Could not read the CSV document."
        ) from exc


# ============================================================
# CENTRAL DOCUMENT FORMAT VALIDATION
# ============================================================

def validate_document_format(
    file_data: bytes,
    filename: str,
) -> None:
    """
    Validate that file contents match the filename extension.

    Supported formats:
    - PDF
    - DOCX
    - XLSX
    - CSV
    """

    file_extension = _get_file_extension(filename)

    _validate_file_data(file_data)

    if file_extension == ".pdf":

        _validate_pdf(file_data)

    elif file_extension == ".docx":

        _validate_office_archive(
            file_data,
            ".docx",
        )

    elif file_extension == ".xlsx":

        _validate_office_archive(
            file_data,
            ".xlsx",
        )

    elif file_extension == ".csv":

        try:
            file_data.decode("utf-8-sig")

        except UnicodeDecodeError as exc:
            raise DocumentExtractionError(
                "Could not read the CSV document. "
                "CSV file must use UTF-8 encoding."
            ) from exc

    else:
        raise DocumentExtractionError(
            f"Unsupported document format: {file_extension}"
        )


# ============================================================
# CENTRAL DOCUMENT EXTRACTION
# ============================================================

def extract_document_text(
    file_data: bytes,
    filename: str,
) -> str:
    """
    Validate the document and extract its text.

    This is the main extraction function used by the
    document-processing pipeline.
    """

    validate_document_format(
        file_data,
        filename,
    )

    file_extension = _get_file_extension(filename)

    if file_extension == ".pdf":
        return extract_pdf_text(file_data)

    if file_extension == ".docx":
        return extract_docx_text(file_data)

    if file_extension == ".xlsx":
        return extract_excel_text(file_data)

    if file_extension == ".csv":
        return extract_csv_text(file_data)

    raise DocumentExtractionError(
        f"Unsupported document format: {file_extension}"
    )