from datetime import date
from decimal import Decimal
from itertools import combinations
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.source_document import SourceDocument
from app.models.transaction_candidate import TransactionCandidate


SUPPORTED_COUNTERPARTY_TYPES = {
    "invoice",
    "receipt",
    "general_ledger",
}

DUPLICATE_ISSUE_CODES = {
    "possible_duplicate",
    "possible_duplicate_across_documents",
}


def _normalize(value: str | None) -> str | None:
    if not value:
        return None
    normalized = " ".join(value.casefold().split())
    return normalized or None


def _date_difference(first: date | None, second: date | None) -> int | None:
    if first is None or second is None:
        return None
    return abs((first - second).days)


def _has_issue(candidate: TransactionCandidate, issue_code: str) -> bool:
    issues = candidate.validation_issues or []
    return any(
        isinstance(issue, dict) and issue.get("code") == issue_code
        for issue in issues
    )


def _has_duplicate_warning(candidate: TransactionCandidate) -> bool:
    return any(_has_issue(candidate, code) for code in DUPLICATE_ISSUE_CODES)


def _candidate_summary(candidate: TransactionCandidate, document_type: str) -> dict:
    return {
        "candidate_id": str(candidate.id),
        "source_document_id": str(candidate.source_document_id),
        "document_type": document_type,
        "source_locator": candidate.source_locator,
        "source_page_number": candidate.source_page_number,
        "source_row_number": candidate.source_row_number,
        "transaction_date": (
            candidate.transaction_date.isoformat()
            if candidate.transaction_date else None
        ),
        "description": candidate.description,
        "counterparty": candidate.counterparty,
        "reference": candidate.reference,
        "amount": str(candidate.amount) if candidate.amount is not None else None,
        "currency": candidate.currency,
        "direction": candidate.direction,
        "review_status": candidate.review_status,
        "evidence_text": candidate.evidence_text,
    }


def _compare_candidates(
    bank_candidate: TransactionCandidate,
    other_candidate: TransactionCandidate,
    tolerance_days: int,
) -> dict:
    """Compare a bank transaction with a transaction from another source.

    Debit/credit direction is intentionally not compared because the same
    economic event may have opposite directions in different documents.
    """
    bank_currency = bank_candidate.currency.upper() if bank_candidate.currency else None
    other_currency = other_candidate.currency.upper() if other_candidate.currency else None

    bank_reference = _normalize(bank_candidate.reference)
    other_reference = _normalize(other_candidate.reference)
    bank_counterparty = _normalize(bank_candidate.counterparty)
    other_counterparty = _normalize(other_candidate.counterparty)
    bank_description = _normalize(bank_candidate.description)
    other_description = _normalize(other_candidate.description)

    date_difference = _date_difference(
        bank_candidate.transaction_date,
        other_candidate.transaction_date,
    )

    reference_match = bool(
        bank_reference and other_reference and bank_reference == other_reference
    )
    counterparty_match = bool(
        bank_counterparty and other_counterparty
        and bank_counterparty == other_counterparty
    )
    description_match = bool(
        bank_description and other_description
        and bank_description == other_description
    )
    currency_match = bool(
        bank_currency and other_currency and bank_currency == other_currency
    )

    amount_match = bool(
        bank_candidate.amount is not None
        and other_candidate.amount is not None
        and Decimal(str(bank_candidate.amount))
        == Decimal(str(other_candidate.amount))
    )
    date_match = date_difference is not None and date_difference <= tolerance_days

    evidence = {
        "reference_match": reference_match,
        "counterparty_match": counterparty_match,
        "description_match": description_match,
        "amount_match": amount_match,
        "currency_match": currency_match,
        "date_difference_days": date_difference,
        "date_within_tolerance": date_match,
    }

    if not currency_match:
        if bank_currency and other_currency:
            return {
                "status": "currency_mismatch",
                "score": 0,
                "evidence": evidence,
                "reason": "The transaction currencies differ.",
            }
        return {
            "status": "needs_review",
            "score": 0,
            "evidence": evidence,
            "reason": "Currency information is missing or incomplete.",
        }

    if reference_match and amount_match:
        if date_difference is None:
            return {
                "status": "needs_review",
                "score": 80,
                "evidence": evidence,
                "reason": (
                    "Reference, amount and currency match, but a transaction "
                    "date is missing."
                ),
            }
        if date_match:
            return {
                "status": "matched",
                "score": 100,
                "evidence": evidence,
                "reason": (
                    "Reference, amount and currency match, and dates are "
                    "within the permitted range."
                ),
            }
        return {
            "status": "date_mismatch",
            "score": 80,
            "evidence": evidence,
            "reason": (
                "Reference, amount and currency match, but transaction dates "
                "differ beyond the permitted range."
            ),
        }

    if reference_match and not amount_match and date_difference is None:
        return {
            "status": "needs_review",
            "score": 75,
            "evidence": evidence,
            "reason": (
                "The transaction reference matches, but the amounts differ "
                "and a transaction date is missing."
            ),
        }

    if counterparty_match and amount_match and date_match:
        return {
            "status": "matched",
            "score": 90,
            "evidence": evidence,
            "reason": (
                "Counterparty, amount and currency match, and dates are "
                "within the permitted range."
            ),
        }

    if (reference_match or counterparty_match) and not amount_match and date_match:
        return {
            "status": "amount_mismatch",
            "score": 70,
            "evidence": evidence,
            "reason": (
                "Identifying details and dates suggest a relationship, but "
                "transaction amounts differ."
            ),
        }

    if description_match and amount_match and date_match:
        return {
            "status": "needs_review",
            "score": 60,
            "evidence": evidence,
            "reason": (
                "Description, amount and date match, but a reference or "
                "counterparty match is unavailable."
            ),
        }

    return {
        "status": "unmatched",
        "score": 0,
        "evidence": evidence,
        "reason": "There is insufficient evidence to link these transactions.",
    }


def _find_partial_payment_groups(
    bank_records: list[TransactionCandidate],
    comparison_records: list[tuple[TransactionCandidate, str]],
    tolerance_days: int,
) -> tuple[dict[str, dict], dict[str, list[dict]], set[str]]:
    """Find exact invoice-to-many-bank-payment groups without guessing.

    A group is eligible only when every payment has the same non-empty
    reference, counterparty and currency as the invoice, dates are within
    tolerance, and the exact Decimal sum equals the invoice amount.

    Returns:
      confirmed: bank candidate ID -> group
      ambiguous: bank candidate ID -> possible invoice summaries
      accounted_invoice_ids: invoice IDs involved in a confirmed or
        ambiguous group, preventing false unmatched-invoice reporting.
    """
    candidate_groups: list[dict] = []
    ambiguous_bank_ids: set[str] = set()
    accounted_invoice_ids: set[str] = set()

    for invoice, document_type in comparison_records:
        if document_type != "invoice" or _has_duplicate_warning(invoice):
            continue

        invoice_reference = _normalize(invoice.reference)
        invoice_counterparty = _normalize(invoice.counterparty)
        invoice_currency = invoice.currency.upper() if invoice.currency else None

        if (
            not invoice_reference
            or not invoice_counterparty
            or not invoice_currency
            or invoice.transaction_date is None
            or invoice.amount is None
        ):
            continue

        invoice_amount = Decimal(str(invoice.amount))
        if invoice_amount <= 0:
            continue

        eligible_payments = []
        for bank in bank_records:
            if _has_duplicate_warning(bank):
                continue

            bank_currency = bank.currency.upper() if bank.currency else None
            if (
                _normalize(bank.reference) != invoice_reference
                or _normalize(bank.counterparty) != invoice_counterparty
                or bank_currency != invoice_currency
                or bank.amount is None
                or bank.transaction_date is None
            ):
                continue

            difference = _date_difference(
                bank.transaction_date,
                invoice.transaction_date,
            )
            if difference is None or difference > tolerance_days:
                continue

            amount = Decimal(str(bank.amount))
            if amount <= 0 or amount >= invoice_amount:
                continue

            eligible_payments.append(bank)

        # Explicit bounded search. Do not silently infer a match if the
        # candidate set is too large to examine safely.
        if len(eligible_payments) > 12:
            continue

        invoice_subsets = []
        max_group_size = min(6, len(eligible_payments))
        for size in range(2, max_group_size + 1):
            for payment_subset in combinations(eligible_payments, size):
                total = sum(
                    (Decimal(str(payment.amount)) for payment in payment_subset),
                    Decimal("0"),
                )
                if total == invoice_amount:
                    invoice_subsets.append(tuple(payment_subset))

        if not invoice_subsets:
            continue

        accounted_invoice_ids.add(str(invoice.id))
        if len(invoice_subsets) > 1:
            for subset in invoice_subsets:
                ambiguous_bank_ids.update(str(payment.id) for payment in subset)

        for subset in invoice_subsets:
            candidate_groups.append({
                "invoice": invoice,
                "document_type": document_type,
                "payments": list(subset),
                "invoice_amount": invoice_amount,
                "total_paid": sum(
                    (Decimal(str(payment.amount)) for payment in subset),
                    Decimal("0"),
                ),
            })

    groups_by_bank_id: dict[str, list[dict]] = {}
    for group in candidate_groups:
        for payment in group["payments"]:
            groups_by_bank_id.setdefault(str(payment.id), []).append(group)

    confirmed: dict[str, dict] = {}
    ambiguous: dict[str, list[dict]] = {}

    for bank_id, groups in groups_by_bank_id.items():
        unique_invoices: dict[str, dict] = {}
        for group in groups:
            invoice = group["invoice"]
            invoice_id = str(invoice.id)
            unique_invoices[invoice_id] = {
                "comparison_transaction": _candidate_summary(
                    invoice,
                    group["document_type"],
                ),
                "invoice_amount": str(group["invoice_amount"]),
                "payment_group_amount": str(group["total_paid"]),
                "payment_count": len(group["payments"]),
            }

        # Any overlapping subset or multiple invoice possibility is
        # ambiguous. Never choose one combination greedily.
        if bank_id in ambiguous_bank_ids or len(groups) != 1:
            ambiguous[bank_id] = list(unique_invoices.values())
        else:
            confirmed[bank_id] = groups[0]

    # If one member of a candidate group is ambiguous, the entire group
    # must be treated as ambiguous; no other member may be auto-matched.
    changed = True
    while changed:
        changed = False
        for bank_id, group in list(confirmed.items()):
            payment_ids = [str(p.id) for p in group["payments"]]
            if any(payment_id in ambiguous for payment_id in payment_ids):
                possible = [{
                    "comparison_transaction": _candidate_summary(
                        group["invoice"],
                        group["document_type"],
                    ),
                    "invoice_amount": str(group["invoice_amount"]),
                    "payment_group_amount": str(group["total_paid"]),
                    "payment_count": len(group["payments"]),
                }]
                for payment_id in payment_ids:
                    if payment_id not in ambiguous:
                        ambiguous[payment_id] = possible
                        changed = True
                    confirmed.pop(payment_id, None)

    return confirmed, ambiguous, accounted_invoice_ids


def reconcile_transaction_candidates(
    db: Session,
    organization_id: UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    tolerance_days: int = 3,
    limit: int = 5000,
) -> dict:
    """Read-only reconciliation of bank candidates against source records.

    This function does not modify candidates, approve/reject transactions,
    create journal entries, flush or commit database changes.
    """
    if tolerance_days < 0:
        raise ValueError("tolerance_days cannot be negative.")
    if limit < 1:
        raise ValueError("limit must be at least 1.")
    if start_date and end_date and start_date > end_date:
        raise ValueError("start_date cannot be after end_date.")

    statement = (
        select(TransactionCandidate, SourceDocument.document_type)
        .join(
            SourceDocument,
            and_(
                TransactionCandidate.source_document_id == SourceDocument.id,
                TransactionCandidate.organization_id == SourceDocument.organization_id,
            ),
        )
        .where(
            TransactionCandidate.organization_id == organization_id,
            TransactionCandidate.review_status != "rejected",
        )
        .order_by(
            TransactionCandidate.transaction_date,
            TransactionCandidate.created_at,
        )
        .limit(limit)
    )

    if start_date:
        statement = statement.where(
            or_(
                TransactionCandidate.transaction_date >= start_date,
                TransactionCandidate.transaction_date.is_(None),
            )
        )
    if end_date:
        statement = statement.where(
            or_(
                TransactionCandidate.transaction_date <= end_date,
                TransactionCandidate.transaction_date.is_(None),
            )
        )

    rows = db.execute(statement).all()

    bank_records = []
    comparison_records = []
    for candidate, document_type in rows:
        if document_type == "bank_statement":
            bank_records.append(candidate)
        elif document_type in SUPPORTED_COUNTERPARTY_TYPES:
            comparison_records.append((candidate, document_type))

    partial_groups, ambiguous_partial_groups, partial_invoice_ids = (
        _find_partial_payment_groups(
            bank_records,
            comparison_records,
            tolerance_days,
        )
    )

    results = []
    used_comparison_ids: set[str] = set(partial_invoice_ids)
    counts = {
        "matched": 0,
        "unmatched": 0,
        "amount_mismatch": 0,
        "date_mismatch": 0,
        "currency_mismatch": 0,
        "possible_duplicate": 0,
        "needs_review": 0,
    }

    for bank_candidate in bank_records:
        bank_summary = _candidate_summary(bank_candidate, "bank_statement")
        bank_id = str(bank_candidate.id)

        if _has_duplicate_warning(bank_candidate):
            results.append({
                "status": "possible_duplicate",
                "bank_transaction": bank_summary,
                "comparison_transaction": None,
                "evidence": {},
                "reason": (
                    "The source candidate already contains a possible "
                    "duplicate warning and requires review."
                ),
            })
            counts["possible_duplicate"] += 1
            continue

        if bank_id in ambiguous_partial_groups:
            possible_matches = ambiguous_partial_groups[bank_id]
            for possible in possible_matches:
                used_comparison_ids.add(
                    possible["comparison_transaction"]["candidate_id"]
                )
            results.append({
                "status": "needs_review",
                "bank_transaction": bank_summary,
                "comparison_transaction": None,
                "possible_matches": possible_matches,
                "evidence": {
                    "ambiguous_partial_payment": True,
                    "possible_match_count": len(possible_matches),
                },
                "reason": (
                    "This payment may belong to multiple possible "
                    "partial-payment groups. Manual review is required."
                ),
            })
            counts["needs_review"] += 1
            continue

        if bank_id in partial_groups:
            group = partial_groups[bank_id]
            invoice = group["invoice"]
            payment_ids = [str(payment.id) for payment in group["payments"]]
            used_comparison_ids.add(str(invoice.id))

            results.append({
                "status": "matched",
                "match_type": "partial_payment",
                "bank_transaction": bank_summary,
                "comparison_transaction": _candidate_summary(
                    invoice,
                    group["document_type"],
                ),
                "partial_payment_group": {
                    "group_id": str(invoice.id),
                    "invoice_amount": str(group["invoice_amount"]),
                    "total_paid": str(group["total_paid"]),
                    "payment_count": len(group["payments"]),
                    "bank_payment_ids": payment_ids,
                    "fully_paid": group["total_paid"] == group["invoice_amount"],
                },
                "evidence": {
                    "reference_match": True,
                    "counterparty_match": True,
                    "currency_match": True,
                    "combined_amount_match": True,
                    "dates_within_tolerance": True,
                },
                "reason": (
                    "Multiple bank payments exactly equal the invoice amount "
                    "and share its reference, counterparty and currency. "
                    "This is a suggested reconciliation match, not approval."
                ),
            })
            counts["matched"] += 1
            continue

        comparisons = []
        for other_candidate, document_type in comparison_records:
            other_id = str(other_candidate.id)
            if other_id in used_comparison_ids or _has_duplicate_warning(other_candidate):
                continue

            comparison = _compare_candidates(
                bank_candidate,
                other_candidate,
                tolerance_days,
            )
            if comparison["status"] != "unmatched":
                comparisons.append({
                    "candidate": other_candidate,
                    "document_type": document_type,
                    **comparison,
                })

        comparisons.sort(key=lambda item: item["score"], reverse=True)

        if comparisons:
            highest_score = comparisons[0]["score"]
            top_matches = [
                item for item in comparisons
                if item["score"] == highest_score
            ]
            if highest_score > 0 and len(top_matches) > 1:
                possible_matches = []
                for item in top_matches:
                    other_candidate = item["candidate"]
                    used_comparison_ids.add(str(other_candidate.id))
                    possible_matches.append({
                        "comparison_transaction": _candidate_summary(
                            other_candidate,
                            item["document_type"],
                        ),
                        "matching_score": item["score"],
                        "original_status": item["status"],
                        "evidence": item["evidence"],
                        "reason": item["reason"],
                    })

                results.append({
                    "status": "needs_review",
                    "bank_transaction": bank_summary,
                    "comparison_transaction": None,
                    "possible_matches": possible_matches,
                    "evidence": {
                        "ambiguous_match": True,
                        "matching_score": highest_score,
                        "possible_match_count": len(top_matches),
                    },
                    "reason": (
                        "Multiple comparison transactions have equally "
                        "strong matching evidence. Manual review is required."
                    ),
                })
                counts["needs_review"] += 1
                continue

        selected = comparisons[0] if comparisons else None
        if selected is None:
            results.append({
                "status": "unmatched",
                "bank_transaction": bank_summary,
                "comparison_transaction": None,
                "evidence": {},
                "reason": "No sufficiently supported comparison transaction was identified.",
            })
            counts["unmatched"] += 1
            continue

        other_candidate = selected["candidate"]
        used_comparison_ids.add(str(other_candidate.id))
        status = selected["status"]

        results.append({
            "status": status,
            "bank_transaction": bank_summary,
            "comparison_transaction": _candidate_summary(
                other_candidate,
                selected["document_type"],
            ),
            "evidence": selected["evidence"],
            "reason": selected["reason"],
        })
        counts[status] += 1

    unmatched_comparison_records = []
    for candidate, document_type in comparison_records:
        if str(candidate.id) in used_comparison_ids:
            continue
        unmatched_comparison_records.append(
            _candidate_summary(candidate, document_type)
        )

    return {
        "organization_id": str(organization_id),
        "date_range": {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
        },
        "tolerance_days": tolerance_days,
        "records_examined": len(rows),
        "bank_transactions_examined": len(bank_records),
        "comparison_transactions_examined": len(comparison_records),
        "summary": counts,
        "results": results,
        "unmatched_comparison_transactions": unmatched_comparison_records,
        "limitations": [
            "A match is a suggested reconciliation result, not an approval.",
            "Partial-payment matching requires an exact total and strong shared identifiers.",
            "Partial-payment search supports groups of two to six payments and at most twelve eligible bank candidates per invoice.",
            "Currency conversion is not performed.",
            "Debit and credit directions are not compared across document types.",
            "Unmatched records may have supporting documents that were not uploaded.",
            "Transactions with missing dates are included even when a date range is specified.",
            "The query limit applies to the total number of retrieved candidates.",
            "Equally strong matching candidates are returned for manual review instead of selecting one arbitrarily.",
            "Overpayments, bank fees, and one-to-many matches without a shared reference require manual review.",
        ],
    }
