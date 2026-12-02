
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user
from app.models.auth import User, OrganizationMembership
from app.schemas.document_qa import (
    DocumentQuestionRequest,
    DocumentQuestionResponse,
    DocumentSourceResponse,
)
from app.service.document_qa import answer_document_question


router = APIRouter(
    prefix="/documents",
    tags=["Document Q&A"],
)


@router.post(
    "/ask",
    response_model=DocumentQuestionResponse,
    status_code=status.HTTP_200_OK,
)
def ask_document_question(
    request: DocumentQuestionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Step 1: Verify that the authenticated user belongs to the organization.
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.organization_id == request.organization_id,
        )
    )

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )

    # Step 2: Generate an answer using the document Q&A service.
    try:
        result = answer_document_question(
            db,
            organization_id=request.organization_id,
            question=request.question,
            limit=request.limit,
            include_needs_review=False,
        )

    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The document question-answering service failed.",
        ) from exc

    # Step 3: Convert retrieved sources into API response objects.
    sources = [
        DocumentSourceResponse(
            filename=source.original_filename,
            page_number=source.page_number,
            chunk_index=source.chunk_index,
            similarity_score=source.score,
        )
        for source in result.sources
    ]

    # Step 4: Return the final response.
    return DocumentQuestionResponse(
        answer=result.answer,
        sources=sources,
    )
