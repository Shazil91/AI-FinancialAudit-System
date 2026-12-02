
import csv
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path

import openpyxl

from app.service.document_extractor import extract_document_text


class TabularExtractionError(Exception):
    """Raised when structured tabular extraction fails."""


def _value_to_text(value) -> str:
    """Convert spreadsheet values into readable, stable text."""

    if value is None:
        return ""

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Decimal):
        return str(value)

    return str(value).strip()


def _build_evidence(
    *,
    headers: list[str],
    values: list[str],
    row_number: int,
) -> str:
    """Build readable evidence while preserving column positions."""

    lines = [f"Source row: {row_number}"]

    for index, value in enumerate(values):
        if not value:
            continue

        column = (
            headers[index]
            if index < len(headers) and headers[index]
            else f"Column {index + 1}"
        )

        lines.append(f"{column}: {value}")

    return "\n".join(lines)


def _build_row(
    *,
    file_type: str,
    row_number: int,
    values: list[str],
    headers: list[str],
    sheet_name: str | None = None,
) -> dict:
    """Build a row with stable source-location metadata."""

    if file_type == "csv":
        locator = f"csv:row:{row_number}"
    else:
        locator = (
            f"xlsx:sheet:{sheet_name}:row:{row_number}"
        )

    return {
        "source_locator": locator,
        "source_row_number": row_number,
        "source_sheet_name": sheet_name,
        "is_header_row": row_number == 1,
        "headers": headers,
        "values": values,
        "evidence_text": _build_evidence(
            headers=headers,
            values=values,
            row_number=row_number,
        ),
    }


def extract_csv_rows(file_data: bytes) -> list[dict]:
    """
    Extract CSV rows while preserving original row numbers.

    The existing document extractor is called first to enforce
    its file validation and CSV security limits.
    """

    if not file_data:
        raise TabularExtractionError("CSV file is empty.")

    try:
        extract_document_text(file_data, "source.csv")

        text = file_data.decode("utf-8-sig")

        reader = csv.reader(StringIO(text))

        raw_rows = list(reader)

        if not raw_rows:
            return []

        first_nonempty = next(
            (
                row
                for row in raw_rows
                if any(str(value).strip() for value in row)
            ),
            None,
        )

        if first_nonempty is None:
            return []

        headers = [
            str(value).strip()
            for value in first_nonempty
        ]

        results = []

        for row_number, row in enumerate(raw_rows, start=1):
            values = [
                str(value).strip()
                for value in row
            ]

            if not any(values):
                continue

            results.append(
                _build_row(
                    file_type="csv",
                    row_number=row_number,
                    values=values,
                    headers=headers,
                )
            )

        return results

    except TabularExtractionError:
        raise

    except Exception as exc:
        raise TabularExtractionError(
            "Could not extract structured CSV rows."
        ) from exc


def extract_excel_rows(file_data: bytes) -> list[dict]:
    """
    Extract Excel worksheet rows while preserving worksheet names
    and original Excel row numbers.
    """

    if not file_data:
        raise TabularExtractionError("Excel file is empty.")

    try:
        extract_document_text(file_data, "source.xlsx")

        workbook = openpyxl.load_workbook(
            BytesIO(file_data),
            read_only=True,
            data_only=False,
        )

        results = []

        try:
            for worksheet in workbook.worksheets:
                raw_rows = list(
                    worksheet.iter_rows(values_only=True)
                )

                first_nonempty = next(
                    (
                        row
                        for row in raw_rows
                        if any(
                            _value_to_text(value)
                            for value in row
                        )
                    ),
                    None,
                )

                if first_nonempty is None:
                    continue

                headers = [
                    _value_to_text(value)
                    for value in first_nonempty
                ]

                for row_number, row in enumerate(
                    raw_rows,
                    start=1,
                ):
                    values = [
                        _value_to_text(value)
                        for value in row
                    ]

                    if not any(values):
                        continue

                    results.append(
                        _build_row(
                            file_type="xlsx",
                            row_number=row_number,
                            values=values,
                            headers=headers,
                            sheet_name=worksheet.title,
                        )
                    )

        finally:
            workbook.close()

        return results

    except TabularExtractionError:
        raise

    except Exception as exc:
        raise TabularExtractionError(
            "Could not extract structured Excel rows."
        ) from exc


def extract_tabular_rows(
    file_data: bytes,
    filename: str,
) -> list[dict]:
    """Choose the appropriate structured tabular extractor."""

    extension = Path(filename).suffix.lower()

    if extension == ".csv":
        return extract_csv_rows(file_data)

    if extension == ".xlsx":
        return extract_excel_rows(file_data)

    raise TabularExtractionError(
        "Structured tabular extraction supports CSV and XLSX only."
    )
