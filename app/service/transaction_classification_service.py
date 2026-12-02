
import logging
import math
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.accounting import Account
from app.models.transaction_candidate import TransactionCandidate
from app.core.gemini import classify_transaction_account_with_gemini


logger = logging.getLogger(__name__)

MIN_CLASSIFICATION_CONFIDENCE = 0.85


def classify_pending_transactions(
    *,
    organization_id: UUID,
    session_factory=None,
    source_document_id: UUID | None = None,
    limit: int = 50,
) -> dict:
    """
    Suggest accounts for pending transactions.

    Database reads and writes use short sessions. Gemini calls happen
    outside database transactions.

    This function never approves candidates, creates journal entries,
    posts entries, or commits a caller-owned session.
    """

    if limit < 1:
        raise ValueError("Limit must be at least 1.")

    if session_factory is None:
        session_factory = SessionLocal

    result = {
        "processed": 0,
        "classified": 0,
        "low_confidence": 0,
        "unclassified": 0,
        "failed": 0,
        "skipped": 0,
        "errors": [],
    }

    # --------------------------------------------------
    # STEP 1: Read accounts and candidate data.
    # Close the session before making Gemini calls.
    # --------------------------------------------------

    with session_factory() as db:
        accounts = db.scalars(
            select(Account)
            .where(
                Account.organization_id == organization_id,
                Account.is_active.is_(True),
            )
            .order_by(Account.code)
        ).all()

        if not accounts:
            result["skipped"] = 1
            result["skipped_reason"] = "no_active_chart_of_accounts"
            return result

        account_options = [
            {
                "code": account.code,
                "name": account.name,
                "type": account.account_type,
                "description": account.description,
            }
            for account in accounts
        ]

        filters = [
            TransactionCandidate.organization_id == organization_id,
            TransactionCandidate.review_status == "pending_review",
            TransactionCandidate.suggested_account_code.is_(None),
            TransactionCandidate.classification_confidence.is_(None),
        ]

        if source_document_id is not None:
            filters.append(
                TransactionCandidate.source_document_id == source_document_id
            )

        candidates = db.scalars(
            select(TransactionCandidate)
            .where(*filters)
            .order_by(TransactionCandidate.created_at)
            .limit(limit)
        ).all()

        # Copy the data we need. Do not use detached ORM objects
        # during Gemini calls.
        candidate_snapshots = [
            {
                "id": candidate.id,
                "transaction": {
                    "date": (
                        str(candidate.transaction_date)
                        if candidate.transaction_date
                        else None
                    ),
                    "description": candidate.description,
                    "counterparty": candidate.counterparty,
                    "reference": candidate.reference,
                    "amount": str(candidate.amount),
                    "currency": candidate.currency,
                    "direction": candidate.direction,
                },
            }
            for candidate in candidates
        ]

    if not candidate_snapshots:
        return result

    # --------------------------------------------------
    # STEP 2: Call Gemini outside database transactions.
    # --------------------------------------------------

    suggestions = []

    for snapshot in candidate_snapshots:
        candidate_id = snapshot["id"]
        result["processed"] += 1

        try:
            suggestion = classify_transaction_account_with_gemini(
                transaction=snapshot["transaction"],
                accounts=account_options,
            )

            confidence = float(suggestion.confidence)

            if not math.isfinite(confidence) or not 0 <= confidence <= 1:
                raise ValueError("Invalid classification confidence.")

            account_code = (
                suggestion.account_code.strip()
                if suggestion.account_code
                else None
            )

            suggestions.append({
                "candidate_id": candidate_id,
                "account_code": account_code,
                "confidence": confidence,
                "explanation": suggestion.explanation,
                "error": None,
            })

        except Exception as exc:
            logger.exception(
                "Account classification failed for candidate %s",
                candidate_id,
            )

            suggestions.append({
                "candidate_id": candidate_id,
                "error": type(exc).__name__,
            })

            result["failed"] += 1
            result["errors"].append({
                "candidate_id": str(candidate_id),
                "error": type(exc).__name__,
            })

    # --------------------------------------------------
    # STEP 3: Save suggestions in a short transaction.
    # Recheck candidate status to avoid overwriting reviews.
    # --------------------------------------------------

    with session_factory.begin() as db:
        active_accounts = db.scalars(
            select(Account).where(
                Account.organization_id == organization_id,
                Account.is_active.is_(True),
            )
        ).all()

        account_lookup = {
            account.code: account
            for account in active_accounts
        }

        for item in suggestions:
            if item.get("error"):
                continue

            candidate = db.scalar(
                select(TransactionCandidate)
                .where(
                    TransactionCandidate.id == item["candidate_id"],
                    TransactionCandidate.organization_id == organization_id,
                    TransactionCandidate.review_status == "pending_review",
                    TransactionCandidate.suggested_account_code.is_(None),
                    TransactionCandidate.classification_confidence.is_(None),
                )
                .with_for_update()
            )

            # Someone may have reviewed or changed this candidate
            # while Gemini was processing it.
            if candidate is None:
                result.setdefault("skipped_changed", 0)
                result["skipped_changed"] += 1
                continue

            confidence = item["confidence"]
            account_code = item["account_code"]
            account = account_lookup.get(account_code)

            raw_data = dict(candidate.raw_extraction or {})
            raw_data["account_classification"] = {
                "account_code": account_code,
                "confidence": confidence,
                "explanation": item["explanation"],
                "threshold": MIN_CLASSIFICATION_CONFIDENCE,
            }
            candidate.raw_extraction = raw_data
            candidate.classification_confidence = confidence

            if account is None:
                candidate.suggested_account_code = None
                candidate.suggested_account_name = None
                result["unclassified"] += 1

            elif confidence < MIN_CLASSIFICATION_CONFIDENCE:
                candidate.suggested_account_code = None
                candidate.suggested_account_name = None
                result["low_confidence"] += 1

            else:
                candidate.suggested_account_code = account.code
                candidate.suggested_account_name = account.name
                result["classified"] += 1

            # review_status deliberately remains pending_review.

    return result
