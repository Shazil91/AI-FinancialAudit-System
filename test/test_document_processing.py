
import pytest

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.extracted_document import (
    ExtractedDocument,
    DocumentChunk,
)
from app.schemas.document_classification import DocumentClassification
from app.service.document_classifier import (
    DocumentClassificationOutcome,
    DocumentClassificationServiceError,
)
from app.service.document_extractor import DocumentExtractionError
from app.service.document_processing import (
    process_source_document,
    DocumentProcessingError,
)
from app.service.source_document import (
    register_source_document,
    get_source_document,
)
from app.service.source_document import get_source_document_file
import app.service.document_processing as document_processing


# --------------------------------------------------
# FIXTURES
# --------------------------------------------------

@pytest.fixture(autouse=True)
def mock_qdrant_indexing(monkeypatch):
    """Mock Qdrant while keeping database chunk tests real."""

    def fake_index_document_chunks(
        session,
        *,
        organization_id,
        extracted_document_id,
    ):
        chunks = session.scalars(
            select(DocumentChunk).where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.extracted_document_id
                == extracted_document_id,
            )
        ).all()

        return len(chunks)

    monkeypatch.setattr(
        document_processing,
        "index_document_chunks",
        fake_index_document_chunks,
    )


@pytest.fixture(autouse=True)
def mock_transaction_extraction(monkeypatch):
    """
    Prevent live Gemini calls during document-processing tests.
    """

    def fake_prepare_transaction_candidates(**kwargs):
      return {
        "document_type": kwargs["document_type"],
        "filename": kwargs["filename"],
        "transactions": [],
        "allowed_source_locators": set(),
        "rejected_evidence_quotes": 0,
        "processed_sources": 1,
    }

    monkeypatch.setattr(
        document_processing,
        "prepare_transaction_candidates",
        fake_prepare_transaction_candidates,
    )


@pytest.fixture
def processing_session_factory(session):
    """
    Create sessions using SAVEPOINTs inside the test transaction.

    Individual processing transactions can roll back without
    destroying the outer test transaction.
    """

    return sessionmaker(
        bind=session.connection(),
        class_=Session,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )


@pytest.fixture
def uploaded_document(session, accounting_setup):
    """Create a sample uploaded CSV document."""

    document = register_source_document(
        session,
        organization_id=accounting_setup["organization"].id,
        original_filename="sample_invoice.csv",
        file_data=(
            b"Date,Description,Amount\n"
            b"2026-01-01,Office supplies,500"
        ),
        content_type="text/csv",
    )

    session.flush()

    return document


# --------------------------------------------------
# SUCCESSFUL PROCESSING
# --------------------------------------------------

def test_process_source_document_success(
    session,
    accounting_setup,
    uploaded_document,
    processing_session_factory,
    monkeypatch,
):
    """Test successful processing of an invoice."""

    fake_classification = DocumentClassification(
        document_type="invoice",
        confidence=0.98,
        reason="The document contains invoice information.",
    )

    fake_outcome = DocumentClassificationOutcome(
        classification=fake_classification,
        requires_review=False,
    )

    monkeypatch.setattr(
        document_processing,
        "classify_document_text",
        lambda document_text: fake_outcome,
    )

    result = process_source_document(
        organization_id=accounting_setup["organization"].id,
        document_id=uploaded_document.id,
        session_factory=processing_session_factory,
    )

    assert result.document_type == "invoice"
    assert result.status == "processed"
    assert result.classification.confidence == 0.98

    session.refresh(uploaded_document)

    assert uploaded_document.document_type == "invoice"
    assert uploaded_document.status == "processed"

    extracted_document = session.scalar(
        select(ExtractedDocument).where(
            ExtractedDocument.organization_id
            == accounting_setup["organization"].id,
            ExtractedDocument.source_document_id
            == uploaded_document.id,
        )
    )

    assert extracted_document is not None
    assert "Office supplies" in extracted_document.extracted_text

    chunks = session.scalars(
        select(DocumentChunk)
        .where(
            DocumentChunk.organization_id
            == accounting_setup["organization"].id,
            DocumentChunk.extracted_document_id
            == extracted_document.id,
        )
        .order_by(DocumentChunk.chunk_index)
    ).all()

    assert len(chunks) > 0
    assert chunks[0].chunk_index == 0

    for chunk in chunks:
        assert (
            extracted_document.extracted_text[
                chunk.char_start:chunk.char_end
            ]
            == chunk.content
        )


# --------------------------------------------------
# LOW-CONFIDENCE CLASSIFICATION
# --------------------------------------------------

def test_process_source_document_low_confidence(
    session,
    accounting_setup,
    uploaded_document,
    processing_session_factory,
    monkeypatch,
):
    """Low-confidence classification must require human review."""

    fake_classification = DocumentClassification(
        document_type="invoice",
        confidence=0.55,
        reason="The document contains some invoice information.",
    )

    fake_outcome = DocumentClassificationOutcome(
        classification=fake_classification,
        requires_review=True,
    )

    monkeypatch.setattr(
        document_processing,
        "classify_document_text",
        lambda document_text: fake_outcome,
    )

    def unexpected_transaction_extraction(**kwargs):
        raise AssertionError(
            "Transaction extraction must not run when review is required."
        )

    monkeypatch.setattr(
        document_processing,
        "prepare_transaction_candidates",
        unexpected_transaction_extraction,
    )

    result = process_source_document(
        organization_id=accounting_setup["organization"].id,
        document_id=uploaded_document.id,
        session_factory=processing_session_factory,
    )

    assert result.document_type == "invoice"
    assert result.status == "needs_review"
    assert result.classification.confidence == 0.55

    session.refresh(uploaded_document)

    assert uploaded_document.document_type == "invoice"
    assert uploaded_document.status == "needs_review"


# --------------------------------------------------
# UNKNOWN DOCUMENT TYPE
# --------------------------------------------------

def test_process_source_document_other_requires_review(
    session,
    accounting_setup,
    uploaded_document,
    processing_session_factory,
    monkeypatch,
):
    """Unknown document types must require human review."""

    fake_classification = DocumentClassification(
        document_type="other",
        confidence=0.99,
        reason="The document type is not recognized.",
    )

    fake_outcome = DocumentClassificationOutcome(
        classification=fake_classification,
        requires_review=True,
    )

    monkeypatch.setattr(
        document_processing,
        "classify_document_text",
        lambda text: fake_outcome,
    )

    result = process_source_document(
        organization_id=accounting_setup["organization"].id,
        document_id=uploaded_document.id,
        session_factory=processing_session_factory,
    )

    assert result.document_type == "other"
    assert result.status == "needs_review"

    session.refresh(uploaded_document)

    assert uploaded_document.status == "needs_review"


# --------------------------------------------------
# CLASSIFICATION FAILURE
# --------------------------------------------------

def test_process_source_document_classification_failure(
    session,
    accounting_setup,
    uploaded_document,
    processing_session_factory,
    monkeypatch,
):
    """Classification failures must mark the document as failed."""

    def fake_classification_failure(text):
        raise DocumentClassificationServiceError(
            "Gemini API failed."
        )

    monkeypatch.setattr(
        document_processing,
        "classify_document_text",
        fake_classification_failure,
    )

    with pytest.raises(DocumentProcessingError):
        process_source_document(
            organization_id=accounting_setup["organization"].id,
            document_id=uploaded_document.id,
            session_factory=processing_session_factory,
        )

    session.refresh(uploaded_document)

    assert uploaded_document.status == "failed"


# --------------------------------------------------
# DOCUMENT STATUS VALIDATION
# --------------------------------------------------

def test_process_source_document_already_processed(
    session,
    accounting_setup,
    uploaded_document,
    processing_session_factory,
):
    """Already processed documents must not be processed again."""

    from app.service.source_document import change_source_document_status

    uploaded_document.status = "pending"

    change_source_document_status(
        session,
        organization_id=accounting_setup["organization"].id,
        document_id=uploaded_document.id,
        new_status="processing",
    )

    change_source_document_status(
        session,
        organization_id=accounting_setup["organization"].id,
        document_id=uploaded_document.id,
        new_status="processed",
    )

    session.flush()

    with pytest.raises(DocumentProcessingError):
        process_source_document(
            organization_id=accounting_setup["organization"].id,
            document_id=uploaded_document.id,
            session_factory=processing_session_factory,
        )


def test_process_source_document_wrong_organization(
    accounting_setup,
    uploaded_document,
    processing_session_factory,
):
    """A document cannot be processed under another organization."""

    from uuid import uuid4

    with pytest.raises(DocumentProcessingError):
        process_source_document(
            organization_id=uuid4(),
            document_id=uploaded_document.id,
            session_factory=processing_session_factory,
        )


# --------------------------------------------------
# DOCUMENT EXTRACTION FAILURE
# --------------------------------------------------

def test_process_source_document_extraction_failure(
    session,
    accounting_setup,
    uploaded_document,
    processing_session_factory,
    monkeypatch,
):
    """Extraction failures must mark the document as failed."""

    def fake_extraction_failure(file_data, filename):
        raise DocumentExtractionError("Invalid document.")

    monkeypatch.setattr(
        document_processing,
        "extract_document_text",
        fake_extraction_failure,
    )

    with pytest.raises(DocumentProcessingError):
        process_source_document(
            organization_id=accounting_setup["organization"].id,
            document_id=uploaded_document.id,
            session_factory=processing_session_factory,
        )

    session.refresh(uploaded_document)

    assert uploaded_document.status == "failed"


# --------------------------------------------------
# ORIGINAL FILE PRESERVATION
# --------------------------------------------------

def test_process_source_document_preserves_original_file(
    session,
    accounting_setup,
    uploaded_document,
    processing_session_factory,
    monkeypatch,
):
    """Processing must never modify the original uploaded file."""

    original_bytes = get_source_document_file(
        session,
        organization_id=accounting_setup["organization"].id,
        document_id=uploaded_document.id,
    )

    fake_classification = DocumentClassification(
        document_type="invoice",
        confidence=0.98,
        reason="Invoice detected.",
    )

    fake_outcome = DocumentClassificationOutcome(
        classification=fake_classification,
        requires_review=False,
    )

    monkeypatch.setattr(
        document_processing,
        "classify_document_text",
        lambda text: fake_outcome,
    )

    process_source_document(
        organization_id=accounting_setup["organization"].id,
        document_id=uploaded_document.id,
        session_factory=processing_session_factory,
    )

    stored_bytes = get_source_document_file(
        session,
        organization_id=accounting_setup["organization"].id,
        document_id=uploaded_document.id,
    )

    assert stored_bytes == original_bytes


# --------------------------------------------------
# DATABASE ROLLBACK
# --------------------------------------------------

def test_processing_rolls_back_extraction_if_saving_fails(
    session,
    accounting_setup,
    uploaded_document,
    processing_session_factory,
    monkeypatch,
):
    """Extraction data must roll back if persistence fails."""

    fake_classification = DocumentClassification(
        document_type="invoice",
        confidence=0.98,
        reason="Invoice detected.",
    )

    fake_outcome = DocumentClassificationOutcome(
        classification=fake_classification,
        requires_review=False,
    )

    monkeypatch.setattr(
        document_processing,
        "classify_document_text",
        lambda text: fake_outcome,
    )

    original_save = document_processing.save_extracted_document

    def save_then_fail(*args, **kwargs):
        original_save(*args, **kwargs)
        raise RuntimeError(
            "Simulated database processing failure."
        )

    monkeypatch.setattr(
        document_processing,
        "save_extracted_document",
        save_then_fail,
    )

    with pytest.raises(DocumentProcessingError):
        process_source_document(
            organization_id=accounting_setup["organization"].id,
            document_id=uploaded_document.id,
            session_factory=processing_session_factory,
        )

    session.refresh(uploaded_document)

    assert uploaded_document.status == "failed"

    extracted_document = session.scalar(
        select(ExtractedDocument).where(
            ExtractedDocument.organization_id
            == accounting_setup["organization"].id,
            ExtractedDocument.source_document_id
            == uploaded_document.id,
        )
    )

    assert extracted_document is None
