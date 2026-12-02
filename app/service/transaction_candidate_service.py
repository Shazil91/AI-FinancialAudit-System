import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.transaction_candidate import TransactionCandidate
from app.schemas.transaction_extraction import ExtractedTransaction
from app.service.transaction_validator import (
    flag_possible_duplicates,
    validate_transaction,
)


def _parse_source_locator(locator: str) -> dict | None:
    """Extract page or row metadata from an application-assigned locator."""

    if not isinstance(locator, str):
        return None

    pdf_match = re.fullmatch(
        r"pdf:page:(\d+):transaction:(\d+)",
        locator,
    )

    if pdf_match:
        page_number = int(pdf_match.group(1))
        transaction_number = int(pdf_match.group(2))

        if page_number < 1 or transaction_number < 1:
            return None

        return {
            "source_page_number": page_number,
            "source_row_number": None,
        }

    csv_match = re.fullmatch(
        r"csv:row:(\d+):transaction:(\d+)",
        locator,
    )

    if csv_match:
        row_number = int(csv_match.group(1))
        transaction_number = int(csv_match.group(2))

        if row_number < 1 or transaction_number < 1:
            return None

        return {
            "source_page_number": None,
            "source_row_number": row_number,
        }

    excel_match = re.fullmatch(
        r"xlsx:sheet:(.+):row:(\d+):transaction:(\d+)",
        locator,
    )

    if excel_match:
        sheet_name = excel_match.group(1)
        row_number = int(excel_match.group(2))
        transaction_number = int(excel_match.group(3))

        if (
            not sheet_name.strip()
            or row_number < 1
            or transaction_number < 1
        ):
            return None

        return {
            "source_page_number": None,
            "source_row_number": row_number,
        }

    return None


def _normalize_identifier(value: str | None) -> str:
    """Normalize an optional identifying value for comparison."""

    if not value:
        return ""

    return " ".join(value.casefold().split())


def _has_matching_identifier(
    candidate: dict,
    existing: TransactionCandidate,
) -> bool:
    """
    Require at least one matching non-empty identifier.

    A description match alone is accepted only when the other
    required transaction fields also match.
    """

    candidate_identifiers = {
        "reference": _normalize_identifier(candidate.get("reference")),
        "counterparty": _normalize_identifier(candidate.get("counterparty")),
        "description": _normalize_identifier(candidate.get("description")),
    }

    existing_identifiers = {
        "reference": _normalize_identifier(existing.reference),
        "counterparty": _normalize_identifier(existing.counterparty),
        "description": _normalize_identifier(existing.description),
    }

    for field in ("reference", "counterparty", "description"):
        new_value = candidate_identifiers[field]
        old_value = existing_identifiers[field]

        if new_value and old_value and new_value == old_value:
            return True

    return False


def _find_cross_document_duplicate(
    session: Session,
    *,
    organization_id: UUID,
    source_document_id: UUID,
    candidate: dict,
) -> TransactionCandidate | None:
    """
    Find a possible matching transaction in another document
    belonging to the same organization.

    Rejected candidates are excluded. Existing records are only read;
    this function never changes their review status or contents.
    """

    if (
        candidate.get("transaction_date") is None
        or candidate.get("amount") is None
        or candidate.get("currency") is None
        or candidate.get("direction") == "unknown"
    ):
        return None

    statement = select(TransactionCandidate).where(
        TransactionCandidate.organization_id == organization_id,
        TransactionCandidate.source_document_id != source_document_id,
        TransactionCandidate.transaction_date == candidate["transaction_date"],
        TransactionCandidate.amount == candidate["amount"],
        TransactionCandidate.currency == candidate["currency"],
        TransactionCandidate.direction == candidate["direction"],
        TransactionCandidate.review_status != "rejected",
    )

    possible_matches = session.scalars(statement).all()

    for existing in possible_matches:
        if _has_matching_identifier(candidate, existing):
            return existing

    return None


def _add_cross_document_duplicate_issue(
    candidate: dict,
    existing: TransactionCandidate,
) -> None:
    """Add an evidence-based warning without changing review status."""

    issue_code = "possible_duplicate_across_documents"

    if any(
        issue.get("code") == issue_code
        for issue in candidate["validation_issues"]
    ):
        return

    candidate["validation_issues"].append(
        {
            "code": issue_code,
            "message": (
                "A transaction with the same date, amount, currency, "
                "direction, and at least one matching identifying detail "
                "was found in another uploaded document. "
                f"Existing candidate ID: {existing.id}. "
                "Human review is required to determine whether this "
                "is a genuine duplicate."
            ),
            "severity": "warning",
        }
    )


def _empty_result() -> dict:
    """Return consistent counters when no transactions were extracted."""

    return {
        "extracted": 0,
        "created": 0,
        "updated": 0,
        "skipped_reviewed": 0,
        "invalid_amount": 0,
        "rejected_source_locators": [],
        "possible_duplicates": 0,
    }


def save_transaction_candidates(
    session: Session,
    *,
    organization_id: UUID,
    source_document_id: UUID,
    transactions: list[tuple[ExtractedTransaction, str]],
    allowed_source_locators: set[str],
) -> dict:
    """
    Validate and persist extracted transaction candidates.

    Each input contains:
        (ExtractedTransaction, application-assigned source locator)

    The caller owns the database transaction.

    This function never commits and never creates journal entries.
    """

    if not isinstance(organization_id, UUID):
        raise ValueError("organization_id must be a UUID.")

    if not isinstance(source_document_id, UUID):
        raise ValueError("source_document_id must be a UUID.")

    if not isinstance(transactions, list):
        raise ValueError("transactions must be a list.")

    if not isinstance(allowed_source_locators, set):
        raise ValueError("allowed_source_locators must be a set.")

    if not transactions:
        return _empty_result()

    validated_candidates = []
    rejected_locators = []

    # STEP 1: Verify source locations and validate extracted data.

    for transaction, locator in transactions:

        if not isinstance(transaction, ExtractedTransaction):
            raise ValueError(
                "Each transaction must be an ExtractedTransaction."
            )

        if (
            not isinstance(locator, str)
            or locator not in allowed_source_locators
        ):
            rejected_locators.append(locator)
            continue

        location_metadata = _parse_source_locator(locator)

        if location_metadata is None:
            rejected_locators.append(locator)
            continue

        candidate = validate_transaction(transaction)

        candidate["source_locator"] = locator
        candidate.update(location_metadata)

        candidate["raw_extraction"] = transaction.model_dump(
            mode="json"
        )

        validated_candidates.append(candidate)

    # STEP 2: Detect duplicates within this extraction batch.

    flag_possible_duplicates(validated_candidates)

    created = 0
    updated = 0
    skipped_reviewed = 0
    invalid_amount = 0

    # STEP 3: Persist candidates and check other documents.

    for candidate in validated_candidates:

        if candidate["amount"] is None:
            invalid_amount += 1
            continue


        existing = session.scalar(
            select(TransactionCandidate).where(
                TransactionCandidate.organization_id == organization_id,
                TransactionCandidate.source_document_id == source_document_id,
                TransactionCandidate.source_locator == candidate["source_locator"],
            )
        )

        if existing is not None:
            # Never overwrite an approved, rejected, or otherwise
            # reviewed candidate during document reprocessing.
            if existing.review_status != "pending_review":
                skipped_reviewed += 1
                continue

        # IMPORTANT: Perform the cross-document lookup BEFORE
        # adding a new, incomplete candidate to the session.
        cross_document_match = _find_cross_document_duplicate(
            session,
            organization_id=organization_id,
            source_document_id=source_document_id,
            candidate=candidate,
        )

        if cross_document_match is not None:
            _add_cross_document_duplicate_issue(
                candidate,
                cross_document_match,
            )

        if existing is not None:
            target = existing
            updated += 1
        else:
            target = TransactionCandidate(
                organization_id=organization_id,
                source_document_id=source_document_id,
                source_locator=candidate["source_locator"],
            )
            session.add(target)
            created += 1

        target.source_page_number = candidate["source_page_number"]
        target.source_row_number = candidate["source_row_number"]
        target.evidence_text = candidate["evidence_text"]
        target.transaction_date = candidate["transaction_date"]
        target.description = candidate["description"]
        target.counterparty = candidate["counterparty"]
        target.reference = candidate["reference"]
        target.amount = candidate["amount"]
        target.currency = candidate["currency"]
        target.direction = candidate["direction"]

        target.extraction_confidence = candidate["extraction_confidence"]

        target.classification_confidence = None
        target.suggested_account_code = None
        target.suggested_account_name = None

        target.validation_issues = candidate["validation_issues"]
        target.raw_extraction = candidate["raw_extraction"]
        target.review_status = "pending_review"


    possible_duplicates = sum(
        any(
            issue["code"] in {
                "possible_duplicate",
                "possible_duplicate_across_documents",
            }
            for issue in candidate["validation_issues"]
        )
        for candidate in validated_candidates
    )

    return {
        "extracted": len(transactions),
        "created": created,
        "updated": updated,
        "skipped_reviewed": skipped_reviewed,
        "invalid_amount": invalid_amount,
        "rejected_source_locators": rejected_locators,
        "possible_duplicates": possible_duplicates,
    }