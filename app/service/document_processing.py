
import logging
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.extracted_document import ExtractedDocument
from app.schemas.document_classification import DocumentClassification

from app.service.document_chunker import chunk_document_text
from app.service.document_classifier import classify_document_text
from app.service.document_extractor import (
    extract_document_text,
    extract_pdf_pages,
)
from app.service.extracted_document import save_extracted_document
from app.service.financial_statement_extraction import (
    extract_financial_statement,
)
from app.service.financial_statement_storage import (
    save_financial_statement_items,
)
from app.service.transaction_extraction_service import (
    persist_prepared_transaction_candidates,
    prepare_transaction_candidates,
)
from app.service.transaction_classification_service import (
    classify_pending_transactions,
)
from app.service.source_document import (
    change_source_document_status,
    get_source_document,
    get_source_document_file,
)
from app.service.vector_store import (
    delete_document_vectors,
    index_document_chunks,
)
from app.service.audit_trail import record_audit_event


logger = logging.getLogger(__name__)


TRANSACTION_DOCUMENT_TYPES = {
    "invoice",
    "receipt",
    "bank_statement",
    "general_ledger",
}

TRANSACTION_SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".csv",
    ".xlsx",
}


class DocumentProcessingError(Exception):
    """Raised when document processing fails."""


@dataclass(frozen=True)
class DocumentProcessingOutcome:
    """Represents the final result of document processing."""

    document_id: UUID
    document_type: str
    status: str
    classification: DocumentClassification


def _run_transaction_classification(
    *,
    organization_id: UUID,
    document_id: UUID,
    session_factory,
) -> dict:
    """
    Run account classification independently of document extraction.

    Classification is optional. Failures must not invalidate
    successfully extracted transaction candidates.
    """

    try:
        result = classify_pending_transactions(
            organization_id=organization_id,
            source_document_id=document_id,
            session_factory=session_factory,
            limit=50,
        )

        logger.info(
            "Transaction classification completed for document %s: %s",
            document_id,
            result,
        )

        return result

    except Exception:
        logger.exception(
            "Transaction classification failed for document %s. "
            "Extracted candidates remain available for human review.",
            document_id,
        )

        return {
            "processed": 0,
            "classified": 0,
            "low_confidence": 0,
            "unclassified": 0,
            "failed": 1,
            "errors": [
                {
                    "document_id": str(document_id),
                    "error": "classification_service_error",
                }
            ],
        }


def process_source_document(
    *,
    organization_id: UUID,
    document_id: UUID,
    session_factory=None,
) -> DocumentProcessingOutcome:
    """
    Extract, classify, persist, and index an uploaded document.

    Processing stages:

    1. Move the document to processing.
    2. Retrieve the original file and extract its contents.
    3. Classify the document type.
    4. Prepare financial extractions when classification is confident.
    5. Persist extracted data in one PostgreSQL transaction.
    6. Suggest Chart of Accounts mappings outside database transactions.
    7. Index document chunks in Qdrant.
    8. Mark the document as processed or needing review.
    9. Record the successful processing audit event.
    10. Clean up vectors belonging to the previous extraction.

    Important safeguards:

    - Gemini calls are not made inside PostgreSQL transactions.
    - Transaction candidates remain pending_review.
    - Classification never approves transactions.
    - Classification never creates or posts journal entries.
    - Missing Chart of Accounts does not fail document extraction.
    - Classification failures do not fail document extraction.
    - Original uploaded files are never modified.
    - Committed PostgreSQL extraction data is retained if Qdrant
      indexing fails, allowing a later retry.
    """

    if not isinstance(organization_id, UUID):
        raise ValueError("organization_id must be a UUID.")

    if not isinstance(document_id, UUID):
        raise ValueError("document_id must be a UUID.")

    if session_factory is None:
        session_factory = SessionLocal

    old_extraction_id = None
    new_extraction_id = None

    financial_extraction = None
    prepared_transactions = None

    # --------------------------------------------------
    # STEP 1: Move the document to processing.
    # --------------------------------------------------

    try:
        with session_factory.begin() as session:
            document = get_source_document(
                session,
                organization_id=organization_id,
                document_id=document_id,
            )

            # Uploaded and failed documents must first move to pending.
            if document.status in {"uploaded", "failed"}:
                change_source_document_status(
                    session,
                    organization_id=organization_id,
                    document_id=document_id,
                    new_status="pending",
                )

            elif document.status != "pending":
                raise DocumentProcessingError(
                    f"Cannot start processing from status "
                    f"'{document.status}'."
                )

            # Pending documents can now move to processing.
            change_source_document_status(
                session,
                organization_id=organization_id,
                document_id=document_id,
                new_status="processing",
            )

        logger.info(
            "Started processing document %s for organization %s",
            document_id,
            organization_id,
        )

    except DocumentProcessingError:
        raise

    except Exception as exc:
        logger.exception(
            "Could not start processing document %s",
            document_id,
        )

        raise DocumentProcessingError(
            "Could not start document processing."
        ) from exc

    try:
        # --------------------------------------------------
        # STEP 2: Retrieve original file and extract contents.
        # --------------------------------------------------

        with session_factory.begin() as session:
            document = get_source_document(
                session,
                organization_id=organization_id,
                document_id=document_id,
            )

            filename = document.original_filename

            file_data = get_source_document_file(
                session,
                organization_id=organization_id,
                document_id=document_id,
            )

        if not file_data:
            raise DocumentProcessingError(
                "The source document file is empty or unavailable."
            )

        document_text = extract_document_text(
            file_data,
            filename,
        )

        pdf_pages = None

        if Path(filename).suffix.lower() == ".pdf":
            pdf_pages = extract_pdf_pages(file_data)

        # --------------------------------------------------
        # STEP 3: Classify the document.
        # --------------------------------------------------

        classification_outcome = classify_document_text(
            document_text
        )

        classification = classification_outcome.classification

        requires_review = classification_outcome.requires_review

        if requires_review:
            logger.warning(
                "Document %s requires human review because its "
                "classification confidence is insufficient. "
                "Financial extraction will be skipped.",
                document_id,
            )

        # --------------------------------------------------
        # STEP 4: Prepare financial extractions.
        # --------------------------------------------------

        # Financial statement extraction.
        if (
            not requires_review
            and classification.document_type == "financial_statement"
            and pdf_pages is not None
        ):
            financial_extraction = extract_financial_statement(
                pdf_pages
            )

        # Transaction extraction.
        if (
            not requires_review
            and classification.document_type in TRANSACTION_DOCUMENT_TYPES
        ):
            file_extension = Path(filename).suffix.lower()

            if file_extension in TRANSACTION_SUPPORTED_EXTENSIONS:
                prepared_transactions = prepare_transaction_candidates(
                    file_data=file_data,
                    filename=filename,
                    document_type=classification.document_type,
                )

                logger.info(
                    "Prepared %s transaction candidates for document %s. "
                    "Rejected evidence quotes: %s. "
                    "Processed source sections: %s",
                    len(prepared_transactions["transactions"]),
                    document_id,
                    prepared_transactions["rejected_evidence_quotes"],
                    prepared_transactions["processed_sources"],
                )

            else:
                logger.warning(
                    "Transaction extraction skipped for document %s. "
                    "Unsupported file extension: %s",
                    document_id,
                    file_extension,
                )

        # --------------------------------------------------
        # STEP 5: Chunk document text.
        # --------------------------------------------------

        chunks = chunk_document_text(
            document_text,
            chunk_size=1200,
            chunk_overlap=150,
        )

        final_status = (
            "needs_review"
            if requires_review
            else "processed"
        )

        # --------------------------------------------------
        # STEP 6: Persist PostgreSQL extraction data.
        # --------------------------------------------------

        with session_factory.begin() as session:
            document = get_source_document(
                session,
                organization_id=organization_id,
                document_id=document_id,
            )

            if document.status != "processing":
                raise DocumentProcessingError(
                    "Document status changed during processing."
                )

            old_extraction_id = session.scalar(
                select(ExtractedDocument.id).where(
                    ExtractedDocument.organization_id == organization_id,
                    ExtractedDocument.source_document_id == document_id,
                )
            )

            document.document_type = classification.document_type

            extracted_document = save_extracted_document(
                session,
                organization_id=organization_id,
                source_document_id=document_id,
                extracted_text=document_text,
                chunks=chunks,
            )

            new_extraction_id = extracted_document.id

            # Save financial statement items.
            if financial_extraction is not None:
                saved_financial_items = save_financial_statement_items(
                    session,
                    organization_id=organization_id,
                    source_document_id=document_id,
                    extraction=financial_extraction,
                )

                logger.info(
                    "Saved %s financial statement items for document %s",
                    saved_financial_items,
                    document_id,
                )

            # Save transaction candidates.
            if prepared_transactions is not None:
                transaction_result = persist_prepared_transaction_candidates(
                    session,
                    organization_id=organization_id,
                    source_document_id=document_id,
                    prepared=prepared_transactions,
                )

                logger.info(
                    "Saved transaction candidates for document %s: "
                    "%s extracted, %s evidence quotes rejected, "
                    "%s source sections processed.",
                    document_id,
                    transaction_result["extracted_transactions"],
                    transaction_result["rejected_evidence_quotes"],
                    transaction_result["processed_sources"],
                )

        # PostgreSQL extraction transaction has committed.
        # Do not move Gemini classification into that transaction.

        # --------------------------------------------------
        # STEP 7: Suggest accounts for extracted candidates.
        # --------------------------------------------------

        if (
            prepared_transactions is not None
            and prepared_transactions["transactions"]
        ):
            _run_transaction_classification(
                organization_id=organization_id,
                document_id=document_id,
                session_factory=session_factory,
            )

        # --------------------------------------------------
        # STEP 8: Index document chunks in Qdrant.
        # --------------------------------------------------

        with session_factory() as indexing_session:
            indexed_count = index_document_chunks(
                indexing_session,
                organization_id=organization_id,
                extracted_document_id=new_extraction_id,
            )

        if indexed_count != len(chunks):
            raise DocumentProcessingError(
                f"Expected to index {len(chunks)} chunks, "
                f"but indexed {indexed_count}."
            )

        logger.info(
            "Indexed %s document chunks in Qdrant for document %s",
            indexed_count,
            document_id,
        )

        # --------------------------------------------------
        # STEP 9: Finalize document status and record audit.
        # --------------------------------------------------

        with session_factory.begin() as session:
            document = get_source_document(
                session,
                organization_id=organization_id,
                document_id=document_id,
            )

            if document.status != "processing":
                raise DocumentProcessingError(
                    "Document status changed before finalization."
                )

            change_source_document_status(
                session,
                organization_id=organization_id,
                document_id=document_id,
                new_status=final_status,
            )

            # Record success in the same transaction as the status update.
            record_audit_event(
                session,
                organization_id=organization_id,
                user_id=document.uploaded_by,
                action="document_processed",
                entity_type="source_document",
                entity_id=str(document_id),
                description="Financial document processing completed.",
                event_metadata={
                    "document_type": classification.document_type,
                    "final_status": final_status,
                },
            )

        logger.info(
            "Document %s successfully completed with status '%s'",
            document_id,
            final_status,
        )

        # --------------------------------------------------
        # STEP 10: Clean up vectors from previous extraction.
        # --------------------------------------------------

        if old_extraction_id is not None:
            try:
                delete_document_vectors(
                    organization_id=organization_id,
                    extracted_document_id=old_extraction_id,
                )

            except Exception:
                logger.exception(
                    "Could not delete old Qdrant vectors for document %s",
                    document_id,
                )

        return DocumentProcessingOutcome(
            document_id=document_id,
            document_type=classification.document_type,
            status=final_status,
            classification=classification,
        )

    except Exception as exc:

        # Already committed PostgreSQL extraction data is retained.
        # A retry can rebuild extraction and indexing.

        try:
            with session_factory.begin() as session:
                document = get_source_document(
                    session,
                    organization_id=organization_id,
                    document_id=document_id,
                )

                # Only record a failure if this run actually transitions
                # the document from processing to failed.
                if document.status == "processing":
                    change_source_document_status(
                        session,
                        organization_id=organization_id,
                        document_id=document_id,
                        new_status="failed",
                    )

                    record_audit_event(
                        session,
                        organization_id=organization_id,
                        user_id=document.uploaded_by,
                        action="document_processing_failed",
                        entity_type="source_document",
                        entity_id=str(document_id),
                        description="Financial document processing failed.",
                        event_metadata={
                            "failed_at_stage": "document_processing",
                        },
                    )

        except Exception as status_exc:
            logger.exception(
                "Could not mark document %s as failed",
                document_id,
            )

            raise DocumentProcessingError(
                "Document processing failed, and its status "
                "could not be updated."
            ) from status_exc

        if isinstance(exc, DocumentProcessingError):
            raise

        logger.exception(
            "Document processing failed for document %s",
            document_id,
        )

        raise DocumentProcessingError(
            "Document processing failed."
        ) from exc
