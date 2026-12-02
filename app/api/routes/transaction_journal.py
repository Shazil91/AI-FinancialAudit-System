
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.accounting import JournalEntry
from app.models.auth import OrganizationMembership, User
from app.models.transaction_candidate import TransactionCandidate
from app.schemas.transaction_journal import (
    CreateDraftJournalRequest,
    DraftJournalResponse,
)
from app.service.ledger import LedgerError, post_entry
from app.service.transaction_journal_service import (
    DuplicateJournalEntryError,
    TransactionJournalError,
    create_draft_from_candidate,
)
from app.service.audit_trail import record_audit_event

router = APIRouter(
    prefix="/transaction-journal",
    tags=["Transaction Journal"],
)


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


def _require_owner_or_admin(
    membership: OrganizationMembership,
    action: str,
) -> None:
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Only organization owners and admins can {action}.",
        )


@router.post(
    "/{candidate_id}/create-draft",
    response_model=DraftJournalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft journal entry from an approved transaction",
)
def create_transaction_journal_draft(
    candidate_id: UUID,
    request: CreateDraftJournalRequest,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _get_membership(
        db,
        current_user,
        organization_id,
    )

    _require_owner_or_admin(membership, "create journal entries")

    if request.organization_id != organization_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Organization ID in the request does not match "
                "the query parameter."
            ),
        )

    try:
        entry = create_draft_from_candidate(
            db,
            candidate_id=candidate_id,
            organization_id=organization_id,
            period_id=request.period_id,
            debit_account_id=request.debit_account_id,
            credit_account_id=request.credit_account_id,
            is_simulated=request.is_simulated,
        )
        
        record_audit_event(
            db,
            organization_id=organization_id,
            user_id=current_user.id,
            action="journal_draft_created",
            entity_type="journal_entry",
            entity_id=str(entry.id),
            description="Draft journal entry created.",
            event_metadata={
                "transaction_candidate_id": str(candidate_id),
                "period_id": str(entry.period_id),
                "is_simulated": getattr(entry, "is_simulated", False),
            },
        )

        db.commit()
        db.refresh(entry)
        
        db.commit()
        db.refresh(entry)

        return DraftJournalResponse(
            journal_entry_id=entry.id,
            transaction_candidate_id=entry.source_transaction_candidate_id,
            organization_id=entry.organization_id,
            period_id=entry.period_id,
            reference=entry.reference,
            entry_date=entry.entry_date,
            description=entry.description,
            status=entry.status,
            is_simulated=getattr(entry, "is_simulated", False),
            debit_total=sum(
                (line.debit for line in entry.lines),
                start=0,
            ),
            credit_total=sum(
                (line.credit for line in entry.lines),
                start=0,
            ),
            message=(
                "Balanced draft journal entry created successfully. "
                "It has not been posted."
            ),
        )

    except DuplicateJournalEntryError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except (TransactionJournalError, LedgerError) as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "A conflicting journal entry already exists. "
                "Refresh the transaction and check its journal status."
            ),
        ) from exc

    except Exception:
        db.rollback()
        raise


@router.post(
    "/{entry_id}/post",
    response_model=DraftJournalResponse,
    summary="Post an approved draft journal entry",
)
def post_transaction_journal(
    entry_id: UUID,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _get_membership(
        db,
        current_user,
        organization_id,
    )

    _require_owner_or_admin(membership, "post journal entries")

    try:
        # Lock the journal entry and verify organization ownership.
        entry = db.scalar(
            select(JournalEntry)
            .where(
                JournalEntry.id == entry_id,
                JournalEntry.organization_id == organization_id,
            )
            .with_for_update()
        )

        if entry is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Journal entry not found in this organization.",
            )

        if entry.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only draft journal entries can be posted.",
            )

        # A journal linked to an extracted transaction must still have
        # an approved source candidate at the time of posting.
        if entry.source_transaction_candidate_id is not None:
            candidate = db.scalar(
                select(TransactionCandidate)
                .where(
                    TransactionCandidate.id
                    == entry.source_transaction_candidate_id,
                    TransactionCandidate.organization_id
                    == organization_id,
                )
                .with_for_update()
            )

            if candidate is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "The source transaction candidate could not "
                        "be found in this organization."
                    ),
                )

            if candidate.review_status != "approved":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Cannot post this journal entry because its "
                        "source transaction is no longer approved."
                    ),
                )

        # Existing ledger service rechecks period, accounts and balances.
        posted_entry = post_entry(
            db,
            entry_id=entry_id,
        )

        record_audit_event(
            db,
            organization_id=organization_id,
            user_id=current_user.id,
            action="journal_entry_posted",
            entity_type="journal_entry",
            entity_id=str(posted_entry.id),
            description="Journal entry successfully posted.",
            event_metadata={
                "period_id": str(posted_entry.period_id),
                "is_simulated": getattr(
                    posted_entry, "is_simulated", False
                ),
            },
        )

        db.commit()
        db.refresh(posted_entry)

        return DraftJournalResponse(
            journal_entry_id=posted_entry.id,
            transaction_candidate_id=(
                posted_entry.source_transaction_candidate_id
            ),
            organization_id=posted_entry.organization_id,
            period_id=posted_entry.period_id,
            reference=posted_entry.reference,
            entry_date=posted_entry.entry_date,
            description=posted_entry.description,
            status=posted_entry.status,
            is_simulated=getattr(posted_entry, "is_simulated", False),
            debit_total=sum(
                (line.debit for line in posted_entry.lines),
                start=0,
            ),
            credit_total=sum(
                (line.credit for line in posted_entry.lines),
                start=0,
            ),
            message="Journal entry successfully posted.",
        )

    except HTTPException:
        db.rollback()
        raise

    except LedgerError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    except Exception:
        db.rollback()
        raise
