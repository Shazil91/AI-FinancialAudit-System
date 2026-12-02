
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.accounting import Account
from app.models.auth import OrganizationMembership, User
from app.models.source_document import SourceDocument
from app.models.transaction_candidate import TransactionCandidate
from app.schemas.transaction_review import (
    ReviewActionRequest,
    TransactionCorrectionRequest,
    TransactionReviewActionResponse,
    TransactionReviewItem,
    TransactionReviewList,
    SourceDocumentSummary,
)
from app.service.audit_trail import record_audit_event


router = APIRouter(
    prefix="/transaction-review",
    tags=["Transaction Review"],
)

_ALLOWED_STATUSES = {
    "pending_review",
    "approved",
    "rejected",
    "needs_information",
}


def _get_membership(
    db: Session,
    user: User,
    organization_id: UUID,
) -> OrganizationMembership:
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.organization_id == organization_id,
        )
    )

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this organization.",
        )

    return membership


def _require_reviewer_role(
    membership: OrganizationMembership,
) -> None:
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only organization owners and admins can review transactions.",
        )


def _to_item(
    candidate: TransactionCandidate,
    document: SourceDocument,
) -> TransactionReviewItem:
    return TransactionReviewItem(
        id=candidate.id,
        organization_id=candidate.organization_id,
        source_document_id=candidate.source_document_id,
        source_locator=candidate.source_locator,
        source_page_number=candidate.source_page_number,
        source_row_number=candidate.source_row_number,
        evidence_text=candidate.evidence_text,
        transaction_date=candidate.transaction_date,
        description=candidate.description,
        counterparty=candidate.counterparty,
        reference=candidate.reference,
        amount=candidate.amount,
        currency=candidate.currency,
        direction=candidate.direction,
        suggested_account_code=candidate.suggested_account_code,
        suggested_account_name=candidate.suggested_account_name,
        extraction_confidence=candidate.extraction_confidence,
        classification_confidence=candidate.classification_confidence,
        validation_issues=candidate.validation_issues or [],
        review_status=candidate.review_status,
        reviewed_by=candidate.reviewed_by,
        reviewed_at=candidate.reviewed_at,
        review_note=candidate.review_note,
        created_at=candidate.created_at,
        updated_at=candidate.updated_at,
        source_document=SourceDocumentSummary(
            id=document.id,
            original_filename=document.original_filename,
            document_type=document.document_type,
            status=document.status,
            uploaded_at=document.uploaded_at,
        ),
    )


def _load_candidate(
    db: Session,
    organization_id: UUID,
    candidate_id: UUID,
    *,
    lock: bool = False,
):
    statement = (
        select(TransactionCandidate, SourceDocument)
        .join(
            SourceDocument,
            (SourceDocument.id == TransactionCandidate.source_document_id)
            & (
                SourceDocument.organization_id
                == TransactionCandidate.organization_id
            ),
        )
        .where(
            TransactionCandidate.id == candidate_id,
            TransactionCandidate.organization_id == organization_id,
        )
    )

    if lock:
        statement = statement.with_for_update()

    row = db.execute(statement).first()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transaction candidate not found.",
        )

    return row


@router.get(
    "",
    response_model=TransactionReviewList,
    summary="List transaction candidates for human review",
)
def list_transaction_reviews(
    organization_id: UUID = Query(...),
    review_status: Literal[
        "pending_review", "approved", "rejected", "needs_information"
    ] | None = Query(default="pending_review"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _get_membership(db, current_user, organization_id)

    filters = [
        TransactionCandidate.organization_id == organization_id
    ]

    if review_status is not None:
        filters.append(
            TransactionCandidate.review_status == review_status
        )

    total = db.scalar(
        select(func.count())
        .select_from(TransactionCandidate)
        .where(*filters)
    ) or 0

    rows = db.execute(
        select(TransactionCandidate, SourceDocument)
        .join(
            SourceDocument,
            (SourceDocument.id == TransactionCandidate.source_document_id)
            & (
                SourceDocument.organization_id
                == TransactionCandidate.organization_id
            ),
        )
        .where(*filters)
        .order_by(
            TransactionCandidate.created_at.asc(),
            TransactionCandidate.id.asc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    return TransactionReviewList(
        items=[
            _to_item(candidate, document)
            for candidate, document in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{candidate_id}",
    response_model=TransactionReviewItem,
    summary="Get transaction candidate and its source evidence",
)
def get_transaction_review(
    candidate_id: UUID,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _get_membership(db, current_user, organization_id)

    candidate, document = _load_candidate(
        db,
        organization_id,
        candidate_id,
    )

    return _to_item(candidate, document)


@router.put(
    "/{candidate_id}/correction",
    response_model=TransactionReviewItem,
    summary="Correct transaction direction and account assignment",
)
def correct_transaction_review(
    candidate_id: UUID,
    request: TransactionCorrectionRequest,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _get_membership(
        db,
        current_user,
        organization_id,
    )
    _require_reviewer_role(membership)

    candidate, document = _load_candidate(
        db,
        organization_id,
        candidate_id,
        lock=True,
    )

    if candidate.review_status not in {
        "pending_review",
        "needs_information",
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending or information-requested transactions can be corrected.",
        )

    selected_account = None

    if request.suggested_account_code:
        selected_account = db.scalar(
            select(Account).where(
                Account.organization_id == organization_id,
                Account.code == request.suggested_account_code,
                Account.is_active.is_(True),
            )
        )

        if selected_account is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The selected account does not exist, is inactive, or does not belong to this organization.",
            )

    old_direction = candidate.direction
    old_account_code = candidate.suggested_account_code

    candidate.direction = request.direction

    if selected_account is not None:
        candidate.suggested_account_code = selected_account.code
        candidate.suggested_account_name = selected_account.name
    else:
        candidate.suggested_account_code = None
        candidate.suggested_account_name = None

    # Remove only the validation issue resolved by this correction.
    existing_issues = candidate.validation_issues or []

    candidate.validation_issues = [
        issue
        for issue in existing_issues
        if not (
            isinstance(issue, dict)
            and issue.get("code") == "unknown_direction"
        )
    ]

    # Preserve extraction data and record the human correction.
    raw_extraction = dict(candidate.raw_extraction or {})

    overrides = dict(
        raw_extraction.get("human_review_overrides") or {}
    )

    overrides.update({
        "direction": request.direction,
        "suggested_account_code": (
            selected_account.code if selected_account else None
        ),
        "correction_note": request.note,
        "corrected_by": str(current_user.id),
        "corrected_at": datetime.now(timezone.utc).isoformat(),
    })

    raw_extraction["human_review_overrides"] = overrides
    candidate.raw_extraction = raw_extraction

    record_audit_event(
        db,
        organization_id=organization_id,
        user_id=current_user.id,
        action="transaction_corrected",
        entity_type="transaction_candidate",
        entity_id=str(candidate.id),
        description="Transaction direction and account assignment corrected.",
        event_metadata={
            "old_direction": old_direction,
            "new_direction": request.direction,
            "old_account_code": old_account_code,
            "new_account_code": (
                selected_account.code if selected_account else None
            ),
            "correction_note": request.note,
        },
    )

    try:
        db.commit()
        db.refresh(candidate)
        db.refresh(document)
    except Exception:
        db.rollback()
        raise

    return _to_item(candidate, document)


def _apply_review_action(
    *,
    candidate_id: UUID,
    organization_id: UUID,
    request: ReviewActionRequest,
    target_status: Literal[
        "approved", "rejected", "needs_information"
    ],
    db: Session,
    current_user: User,
) -> TransactionReviewActionResponse:
    membership = _get_membership(
        db,
        current_user,
        organization_id,
    )
    _require_reviewer_role(membership)

    candidate, document = _load_candidate(
        db,
        organization_id,
        candidate_id,
        lock=True,
    )

    if candidate.review_status not in {
        "pending_review",
        "needs_information",
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot change a transaction with review status "
                f"'{candidate.review_status}'."
            ),
        )

    # Never approve a transaction whose direction is still unknown.
    if target_status == "approved":
        if candidate.direction not in {"debit", "credit"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Correct the transaction direction before approval.",
            )

    note = request.note.strip() if request.note else None

    if target_status in {"rejected", "needs_information"} and not note:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "A review note is required for rejection or an information request."
            ),
        )

    candidate.review_status = target_status
    candidate.reviewed_by = current_user.id
    candidate.reviewed_at = datetime.now(timezone.utc)
    candidate.review_note = note

    action_details = {
        "approved": (
            "Transaction approved for the next accounting validation step."
        ),
        "rejected": "Transaction rejected.",
        "needs_information": "Additional information requested.",
    }

    record_audit_event(
        db,
        organization_id=organization_id,
        user_id=current_user.id,
        action=f"transaction_{target_status}",
        entity_type="transaction_candidate",
        entity_id=str(candidate.id),
        description=action_details[target_status],
        event_metadata={
            "new_status": target_status,
        },
    )

    try:
        db.commit()
        db.refresh(candidate)
        db.refresh(document)
    except Exception:
        db.rollback()
        raise

    return TransactionReviewActionResponse(
        candidate=_to_item(candidate, document),
        message=action_details[target_status],
    )


@router.post(
    "/{candidate_id}/approve",
    response_model=TransactionReviewActionResponse,
    summary="Approve a transaction candidate",
)
def approve_transaction_review(
    candidate_id: UUID,
    request: ReviewActionRequest,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _apply_review_action(
        candidate_id=candidate_id,
        organization_id=organization_id,
        request=request,
        target_status="approved",
        db=db,
        current_user=current_user,
    )


@router.post(
    "/{candidate_id}/reject",
    response_model=TransactionReviewActionResponse,
    summary="Reject a transaction candidate",
)
def reject_transaction_review(
    candidate_id: UUID,
    request: ReviewActionRequest,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _apply_review_action(
        candidate_id=candidate_id,
        organization_id=organization_id,
        request=request,
        target_status="rejected",
        db=db,
        current_user=current_user,
    )


@router.post(
    "/{candidate_id}/request-information",
    response_model=TransactionReviewActionResponse,
    summary="Request more information about a transaction candidate",
)
def request_transaction_information(
    candidate_id: UUID,
    request: ReviewActionRequest,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _apply_review_action(
        candidate_id=candidate_id,
        organization_id=organization_id,
        request=request,
        target_status="needs_information",
        db=db,
        current_user=current_user,
    )
