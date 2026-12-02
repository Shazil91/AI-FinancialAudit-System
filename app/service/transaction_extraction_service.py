from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.schemas.transaction_extraction import ExtractedTransaction
from app.core.gemini import extract_transactions_with_gemini
from app.service.document_extractor import extract_pdf_pages
from app.service.tabular_transaction_extractor import extract_tabular_rows
from app.service.transaction_candidate_service import save_transaction_candidates


SUPPORTED_DOCUMENT_TYPES = {
    "invoice",
    "receipt",
    "bank_statement",
    "general_ledger",
}

MAX_TABULAR_ROWS_PER_EXTRACTION = 250


def _normalize_text(value: str) -> str:
    return " ".join(value.casefold().split())


def _quote_exists_in_source(evidence_quote: str, source_text: str) -> bool:
    quote = _normalize_text(evidence_quote)
    source = _normalize_text(source_text)
    return bool(quote) and quote in source


def _extract_from_source_text(
    source_text: str,
    source_locator_prefix: str,
) -> tuple[list[tuple[ExtractedTransaction, str]], set[str], int]:

    if not source_text or not source_text.strip():
        return [], set(), 0

    extraction = extract_transactions_with_gemini(source_text)

    accepted = []
    allowed_locators = set()
    rejected_evidence = 0

    for transaction_number, transaction in enumerate(
        extraction.transactions,
        start=1,
    ):
        source_locator = (
            f"{source_locator_prefix}:transaction:{transaction_number}"
        )

        if not _quote_exists_in_source(
            transaction.evidence_quote,
            source_text,
        ):
            rejected_evidence += 1
            continue

        accepted.append((transaction, source_locator))
        allowed_locators.add(source_locator)

    return accepted, allowed_locators, rejected_evidence


def _is_empty_tabular_row(row: dict[str, Any]) -> bool:
    values = row.get("values", [])

    if not values:
        return True

    return all(
        value is None or str(value).strip() == ""
        for value in values
    )


def _is_header_row(row: dict[str, Any]) -> bool:
    if row.get("is_header_row"):
        return True

    headers = row.get("headers") or []
    values = row.get("values") or []

    if not headers or not values:
        return False

    normalized_headers = [
        _normalize_text(str(value)) if value is not None else ""
        for value in headers
    ]
    normalized_values = [
        _normalize_text(str(value)) if value is not None else ""
        for value in values
    ]

    return normalized_headers == normalized_values


def prepare_transaction_candidates(
    *,
    file_data: bytes,
    filename: str,
    document_type: str,
) -> dict[str, Any]:
    """
    Extract and validate source evidence without accessing the database.

    Python assigns all source locators. This function does not save
    candidates or create journal entries.
    """
    normalized_document_type = document_type.strip().lower()

    if normalized_document_type not in SUPPORTED_DOCUMENT_TYPES:
        raise ValueError(
            f"Transaction extraction is not supported for document type: "
            f"{document_type}"
        )

    if not file_data:
        raise ValueError("The uploaded document is empty.")

    extension = Path(filename).suffix.lower()

    if extension not in {".pdf", ".csv", ".xlsx"}:
        raise ValueError(
            f"Transaction extraction currently supports PDF, CSV, "
            f"and XLSX files. Received: {extension or 'no extension'}"
        )

    extracted_transactions = []
    allowed_source_locators = set()
    rejected_evidence_quotes = 0
    processed_sources = 0

    if extension == ".pdf":
        pages = extract_pdf_pages(file_data)

        for page in pages:
            page_number = page.get("page_number")
            page_text = page.get("text", "")

            if not page_number or not page_text.strip():
                continue

            accepted, locators, rejected = _extract_from_source_text(
                source_text=page_text,
                source_locator_prefix=f"pdf:page:{page_number}",
            )

            extracted_transactions.extend(accepted)
            allowed_source_locators.update(locators)
            rejected_evidence_quotes += rejected
            processed_sources += 1

    else:
        rows = extract_tabular_rows(file_data, filename)

        data_rows = [
            row
            for row in rows
            if not _is_empty_tabular_row(row)
            and not _is_header_row(row)
        ]

        if len(data_rows) > MAX_TABULAR_ROWS_PER_EXTRACTION:
            raise ValueError(
                f"This file contains {len(data_rows)} non-empty data rows. "
                f"The current limit is {MAX_TABULAR_ROWS_PER_EXTRACTION} "
                f"rows per extraction. Split the file into smaller parts."
            )

        for row in data_rows:
            base_locator = row.get("source_locator")
            evidence_text = row.get("evidence_text", "")

            if not base_locator or not evidence_text.strip():
                continue

            accepted, locators, rejected = _extract_from_source_text(
                source_text=evidence_text,
                source_locator_prefix=base_locator,
            )

            extracted_transactions.extend(accepted)
            allowed_source_locators.update(locators)
            rejected_evidence_quotes += rejected
            processed_sources += 1

    return {
        "document_type": normalized_document_type,
        "filename": filename,
        "transactions": extracted_transactions,
        "allowed_source_locators": allowed_source_locators,
        "processed_sources": processed_sources,
        "rejected_evidence_quotes": rejected_evidence_quotes,
    }


def persist_prepared_transaction_candidates(
    session: Session,
    *,
    organization_id: UUID,
    source_document_id: UUID,
    prepared: dict[str, Any],
) -> dict[str, Any]:
    """
    Persist previously prepared candidates in the caller's transaction.

    Does not commit. The caller owns commit and rollback.
    """
    transactions = prepared["transactions"]
    allowed_locators = prepared["allowed_source_locators"]

    persistence_result = save_transaction_candidates(
        session,
        organization_id=organization_id,
        source_document_id=source_document_id,
        transactions=transactions,
        allowed_source_locators=allowed_locators,
    )

    return {
        "document_type": prepared["document_type"],
        "filename": prepared["filename"],
        "processed_sources": prepared["processed_sources"],
        "extracted_transactions": len(transactions),
        "rejected_evidence_quotes": prepared["rejected_evidence_quotes"],
        "persistence": persistence_result,
        "review_status": "pending_review",
    }


def extract_and_save_transaction_candidates(
    session: Session,
    *,
    file_data: bytes,
    filename: str,
    document_type: str,
    organization_id: UUID,
    source_document_id: UUID,
) -> dict[str, Any]:
    """
    Backwards-compatible wrapper.

    Prefer prepare_transaction_candidates() followed by
    persist_prepared_transaction_candidates() when integrating
    with a larger database transaction.
    """
    prepared = prepare_transaction_candidates(
        file_data=file_data,
        filename=filename,
        document_type=document_type,
    )

    return persist_prepared_transaction_candidates(
        session,
        organization_id=organization_id,
        source_document_id=source_document_id,
        prepared=prepared,
    )