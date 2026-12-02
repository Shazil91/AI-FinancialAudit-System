from uuid import UUID
import logging
from app.models.source_document import SourceDocument
from app.schemas.document_processing import DocumentProcessingResponse
from app.service.document_processing import (
    DocumentProcessingError,
    process_source_document,
)
from app.service.source_document import (
    get_source_document,
    SourceDocumentError,
)
from fastapi.responses import Response
from app.service.source_document import get_source_document_file
logger = logging.getLogger(__name__)
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.auth import OrganizationMembership, User
from app.schemas.source_document import SourceDocumentResponse
from app.service.source_document import (
    MAX_SOURCE_DOCUMENT_SIZE_BYTES,
    SourceDocumentError,
    get_source_document,
    register_source_document,
)
from app.service.audit_trail import record_audit_event

router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)

@router.get("", response_model=list[SourceDocumentResponse])
def list_documents(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Verify that the user belongs to this organization.
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == current_user.id,
        )
    )

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this organization.",
        )

    # Retrieve all documents belonging to this organization.
    documents = db.scalars(
        select(SourceDocument)
        .where(SourceDocument.organization_id == organization_id)
        .order_by(SourceDocument.uploaded_at.desc())
    ).all()

    return documents

@router.post(
    "/upload",
    response_model=SourceDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    organization_id: UUID = Form(...),
    document_type: str = Form(default="other"),
    description: str | None = Form(default=None),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # 1. Verify that the authenticated user belongs to this organization.
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.organization_id == organization_id,
        )
    )

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )

    # 2. Validate the filename.
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A filename is required.",
        )

    # 3. Read at most 25 MB + 1 byte.
    # This prevents accepting a file larger than the configured limit.
    file_data = await file.read(
        MAX_SOURCE_DOCUMENT_SIZE_BYTES + 1
    )

    if len(file_data) > MAX_SOURCE_DOCUMENT_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File size cannot exceed 25 MB.",
        )

    # 4. Use the supplied MIME type as metadata only.
    # Actual file validation happens inside the service.
    content_type = file.content_type or "application/octet-stream"

    # 5. Register the document using the existing service.
    try:
        document = register_source_document(
            db,
            organization_id=organization_id,
            original_filename=file.filename,
            file_data=file_data,
            content_type=content_type,
            document_type=document_type,
            description=description,
            uploaded_by=current_user.id,
        )

                # Record the upload in the same transaction.
        record_audit_event(
            db,
            organization_id=organization_id,
            user_id=current_user.id,
            action="document_uploaded",
            entity_type="source_document",
            entity_id=str(document.id),
            description="Financial document uploaded.",
            event_metadata={
                "filename": document.original_filename,
                "document_type": document.document_type,
            },
        )

        db.commit()

        # Refresh database-generated values such as uploaded_at.
        db.refresh(document)

    except SourceDocumentError as exc:
        db.rollback()

        error_message = str(exc)

        if "already been uploaded" in error_message:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=error_message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_message,
        ) from exc

    # 6. Return document metadata, never the binary file contents.
    return document

@router.post(
    "/{document_id}/process",
    response_model=DocumentProcessingResponse,
    status_code=status.HTTP_200_OK,
)
def process_document(
    document_id: UUID,
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Process an uploaded financial document.

    The document must belong to an organization
    that the authenticated user is a member of.
    """

    # 1. Verify organization membership.
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.organization_id == organization_id,
        )
    )

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )

    # 2. Verify the document belongs to this organization.
    try:
        document = get_source_document(
            db,
            organization_id=organization_id,
            document_id=document_id,
        )

    except SourceDocumentError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        ) from exc

    # 3. Check whether processing is allowed.
    allowed_statuses = {
        "uploaded",
        "pending",
        "failed",
    }

    if document.status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Document cannot be processed while its status "
                f"is '{document.status}'."
            ),
        )
        
    # Close the read transaction before processing in a new session.
    db.rollback()

    # 4. Execute the existing processing pipeline.
    try:
        outcome = process_source_document(
            organization_id=organization_id,
            document_id=document_id,
        )

    except DocumentProcessingError as exc:
        logger.exception(
            "Processing failed for document %s",
            document_id,
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document processing failed.",
        ) from exc

    # 5. Return the processing result.
    return DocumentProcessingResponse(
        document_id=outcome.document_id,
        document_type=outcome.document_type,
        status=outcome.status,
        classification=outcome.classification,
    )

@router.get("/{document_id}/download")
def download_document(
    document_id: UUID,
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # 1. Verify organization membership.
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.organization_id == organization_id,
        )
    )

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    # 2. Retrieve document metadata within this organization.
    try:
        document = get_source_document(
            db,
            organization_id=organization_id,
            document_id=document_id,
        )

        # 3. Retrieve original PDF and verify its integrity.
        file_data = get_source_document_file(
            db,
            organization_id=organization_id,
            document_id=document_id,
        )

    except SourceDocumentError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        ) from exc

    # 4. Return the original file.
    return Response(
        content=file_data,
        media_type=document.content_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{document.original_filename}"'
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )