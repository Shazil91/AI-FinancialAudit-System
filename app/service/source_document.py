import hashlib
import uuid

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.accounting import Organization
from app.models.source_document import SourceDocument
from app.models.source_document_file import SourceDocumentFile
from app.service.document_extractor import (
    DocumentExtractionError,
    validate_document_format,
)
class SourceDocumentError(Exception):
    """Raised when source-document operations fail."""


VALID_DOCUMENT_TYPES = {
    "invoice",
    "receipt",
    "bank_statement",
    "general_ledger",
    "financial_statement",
    "trial_balance",
    "contract",
    "other",
}

MAX_SOURCE_DOCUMENT_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_SOURCE_DOCUMENT_DESCRIPTION_LENGTH = 1000
DOCUMENT_STATUS_TRANSITIONS = {
    "uploaded": {"pending"},
    "pending": {"processing"},
    "processing": {"processed", "needs_review", "failed"},
    "processed": {"needs_review"},
    "needs_review": set(),
    "failed": {"pending"},
}

VALID_DOCUMENT_STATUSES = {
    "uploaded",
    "pending",
    "processing",
    "processed",
    "needs_review",
    "failed",
}


def _validate_required_text(
    value: str,
    field_name: str,
    max_length: int,
) -> str:
    """Validate a required text field and return its trimmed value."""

    if not isinstance(value, str):
        raise SourceDocumentError(f"{field_name} must be text.")

    value = value.strip()

    if not value:
        raise SourceDocumentError(f"{field_name} cannot be empty.")

    if len(value) > max_length:
        raise SourceDocumentError(
            f"{field_name} cannot exceed {max_length} characters."
        )

    return value

def register_source_document(
    session: Session,
    *,
    organization_id: uuid.UUID,
    original_filename: str,
    file_data: bytes,
    content_type: str,
    document_type: str = "other",
    description: str | None = None,
    uploaded_by: uuid.UUID | None = None,
) -> SourceDocument:
    """
    Validate and register a source document.

    Stores metadata and original binary content in PostgreSQL.
    Flushes changes but does not commit the transaction.
    """

    # 1. Validate filename.
    original_filename = _validate_required_text(
        original_filename, "Original filename", 255
    )

    # 2. Validate file data.
    if not isinstance(file_data, bytes):
        raise SourceDocumentError("File data must be bytes.")

    if not file_data:
        raise SourceDocumentError("File cannot be empty.")

    file_size_bytes = len(file_data)

    if file_size_bytes > MAX_SOURCE_DOCUMENT_SIZE_BYTES:
        raise SourceDocumentError("File size cannot exceed 25 MB.")

    # 3. Validate actual file contents against its extension.
    # Never trust the filename or MIME type alone.
    try:
        validate_document_format(file_data, original_filename)
    except DocumentExtractionError as exc:
        raise SourceDocumentError(
            f"Invalid document file: {exc}"
        ) from exc

    # 4. Validate content type.
    content_type = _validate_required_text(
        content_type, "Content type", 100
    )

    # 5. Validate document type.
    if (
        not isinstance(document_type, str)
        or document_type not in VALID_DOCUMENT_TYPES
    ):
        raise SourceDocumentError(
            f"Invalid document type: {document_type}."
        )

    # 6. Validate optional description.
    if description is not None:
        if not isinstance(description, str):
            raise SourceDocumentError(
                "Description must be text or None."
            )

        description = description.strip() or None

        if (
            description is not None
            and len(description) > MAX_SOURCE_DOCUMENT_DESCRIPTION_LENGTH
        ):
            raise SourceDocumentError(
                "Description cannot exceed 1000 characters."
            )

    # 7. Verify organization exists.
    organization = session.get(Organization, organization_id)

    if organization is None:
        raise SourceDocumentError("Organization does not exist.")

    # 8. Calculate SHA-256.
    sha256_hash = hashlib.sha256(file_data).hexdigest()

    # 9. Check for duplicate uploads within this organization.
    existing_document = session.scalar(
        select(SourceDocument.id).where(
            SourceDocument.organization_id == organization_id,
            SourceDocument.sha256_hash == sha256_hash,
        )
    )

    if existing_document is not None:
        raise SourceDocumentError(
            "This file has already been uploaded by this organization."
        )

    # 10. Create document metadata.
    document = SourceDocument(
        organization_id=organization_id,
        original_filename=original_filename,
        content_type=content_type,
        file_size_bytes=file_size_bytes,
        sha256_hash=sha256_hash,
        document_type=document_type,
        status="uploaded",
        description=description,
        uploaded_by=uploaded_by,
    )

    # 11. Create binary file record.
    file_record = SourceDocumentFile(
        organization_id=organization_id,
        file_data=file_data,
    )

    document.file = file_record

    # 12. Save both records within a savepoint.
    try:
        with session.begin_nested():
            session.add(document)
            session.flush()

    except IntegrityError as exc:
        constraint_name = getattr(
            getattr(exc.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint_name == "uq_source_documents_organization_sha256":
            raise SourceDocumentError(
                "This file has already been uploaded by this organization."
            ) from exc

        raise SourceDocumentError(
            "Source document could not be registered."
        ) from exc

    return document


def get_source_document(
    session: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
) -> SourceDocument:
    """Retrieve a source document belonging to a specific organization."""

    statement = select(SourceDocument).where(
        SourceDocument.id == document_id,
        SourceDocument.organization_id == organization_id,
    )

    document = session.scalar(statement)

    if document is None:
        raise SourceDocumentError(
            "Source document was not found for this organization."
        )

    return document

def get_source_document_file(
    session: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
) -> bytes:
    """
    Retrieve the original file and verify its SHA-256 integrity.
    """

    statement = (
      select(
        SourceDocument.sha256_hash,
        SourceDocumentFile.file_data,
    )
      .join(
        SourceDocumentFile,
        and_(
            SourceDocumentFile.source_document_id == SourceDocument.id,
            SourceDocumentFile.organization_id == SourceDocument.organization_id,
        ),
    )
      .where(
        SourceDocument.id == document_id,
        SourceDocument.organization_id == organization_id,
    )
    )

    result = session.execute(statement).one_or_none()

    if result is None:
        raise SourceDocumentError("Source document file not found.")

    stored_hash, file_data = result

    # Recalculate the file's SHA-256 fingerprint.
    actual_hash = hashlib.sha256(file_data).hexdigest()

    # Compare it with the original fingerprint.
    if actual_hash != stored_hash:
        raise SourceDocumentError(
            "File integrity check failed. The stored file may have been altered."
        )

    return file_data


def list_source_documents(
    session: Session,
    *,
    organization_id: uuid.UUID,
    document_type: str | None = None,
    status: str | None = None,
) -> list[SourceDocument]:
    """List source documents belonging to one organization."""

    statement = select(SourceDocument).where(
        SourceDocument.organization_id == organization_id,
    )

    if document_type is not None:
        if document_type not in VALID_DOCUMENT_TYPES:
            raise SourceDocumentError(
                f"Invalid document type: {document_type}."
            )

        statement = statement.where(
            SourceDocument.document_type == document_type,
        )

    if status is not None:
        if status not in VALID_DOCUMENT_STATUSES:
            raise SourceDocumentError(
                f"Invalid document status: {status}."
            )

        statement = statement.where(
            SourceDocument.status == status,
        )

    statement = statement.order_by(
        SourceDocument.uploaded_at.desc(),
    )

    return list(session.scalars(statement).all())


def change_source_document_status(
    session: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
    new_status: str,
) -> SourceDocument:
    """
    Change a source document's status using permitted transitions.

    The document must belong to the specified organization.
    The function flushes changes but does not commit the transaction.
    """

    # 1. Validate the requested status.
    if not isinstance(new_status, str):
        raise SourceDocumentError("Document status must be text.")

    if new_status not in VALID_DOCUMENT_STATUSES:
        raise SourceDocumentError(
            f"Invalid document status: {new_status}."
        )

    # 2. Retrieve and lock the document.
    # The lock helps prevent concurrent transactions from changing
    # the same document based on an outdated status.
    statement = (
        select(SourceDocument)
        .where(
            SourceDocument.id == document_id,
            SourceDocument.organization_id == organization_id,
        )
        .with_for_update()
    )

    document = session.scalar(statement)

    if document is None:
        raise SourceDocumentError(
            "Source document was not found for this organization."
        )

    # 3. Find the statuses allowed from the current status.
    allowed_statuses = DOCUMENT_STATUS_TRANSITIONS.get(
        document.status,
        set(),
    )

    # 4. Reject transitions that are not permitted.
    if new_status not in allowed_statuses:
        raise SourceDocumentError(
            f"Cannot change document status from "
            f"'{document.status}' to '{new_status}'."
        )

    # 5. Update the status.
    document.status = new_status

    # 6. Send the update to the database without committing.
    session.flush()

    return document

def approve_document_for_reprocessing(
    session: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
) -> SourceDocument:
    """
    Explicitly approve a needs_review document for reprocessing.

    The function flushes changes but does not commit.
    """

    statement = (
        select(SourceDocument)
        .where(
            SourceDocument.id == document_id,
            SourceDocument.organization_id == organization_id,
        )
        .with_for_update()
    )

    document = session.scalar(statement)

    if document is None:
        raise SourceDocumentError(
            "Source document was not found for this organization."
        )

    if document.status != "needs_review":
        raise SourceDocumentError(
            "Only documents awaiting review can be approved for reprocessing."
        )

    # This is an explicit exception to the normal status transitions.
    document.status = "pending"

    session.flush()

    return document

def reset_processed_document_for_reprocessing(
    session: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
) -> SourceDocument:
    """
    Explicitly authorize reprocessing of an already-processed document.

    Only processed documents can use this function.
    The function flushes changes but does not commit.
    """

    statement = (
        select(SourceDocument)
        .where(
            SourceDocument.id == document_id,
            SourceDocument.organization_id == organization_id,
        )
        .with_for_update()
    )

    document = session.scalar(statement)

    if document is None:
        raise SourceDocumentError(
            "Source document was not found for this organization."
        )

    if document.status != "processed":
        raise SourceDocumentError(
            "Only processed documents can be reset for reprocessing."
        )

    # Explicit administrative exception to normal status transitions.
    document.status = "pending"

    session.flush()

    return document