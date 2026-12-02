
import pymupdf
import pytest

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.accounting import Organization
from app.models.extracted_document import (
    DocumentChunk,
    ExtractedDocument,
)
from app.service.document_chunker import chunk_document_text
from app.service.extracted_document import save_extracted_document
from app.service.source_document import register_source_document


def make_pdf(text="Mock financial report for testing."):
    """Create a valid PDF document for tests."""
    pdf = pymupdf.open()

    page = pdf.new_page()
    page.insert_text((72, 72), text)

    pdf_bytes = pdf.tobytes()
    pdf.close()

    return pdf_bytes


@pytest.fixture
def uploaded_source_document(session, accounting_setup):
    """Create a valid uploaded PDF source document."""
    organization = accounting_setup["organization"]

    return register_source_document(
        session,
        organization_id=organization.id,
        original_filename="financial_report.pdf",
        file_data=make_pdf(),
        content_type="application/pdf",
        document_type="other",
    )


def test_save_extracted_document(session, uploaded_source_document):
    source_document = uploaded_source_document

    extracted_text = (
        "This is a financial report containing accounting information. "
        * 10
    )

    chunks = chunk_document_text(
        extracted_text,
        chunk_size=100,
        chunk_overlap=20,
    )

    result = save_extracted_document(
        session,
        organization_id=source_document.organization_id,
        source_document_id=source_document.id,
        extracted_text=extracted_text,
        chunks=chunks,
    )

    assert result.id is not None
    assert result.organization_id == source_document.organization_id
    assert result.source_document_id == source_document.id
    assert result.extracted_text == extracted_text
    assert result.extraction_version == "1"

    saved_chunks = session.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.extracted_document_id == result.id)
        .order_by(DocumentChunk.chunk_index)
    ).all()

    assert len(saved_chunks) == len(chunks)

    for saved, original in zip(saved_chunks, chunks):
        assert saved.chunk_index == original.chunk_index
        assert saved.content == original.content
        assert saved.page_number == original.page_number
        assert saved.char_start == original.char_start
        assert saved.char_end == original.char_end


def test_save_extracted_document_preserves_pdf_pages(
    session,
    uploaded_source_document,
):
    source_document = uploaded_source_document

    extracted_text = (
        "--- Page 1 ---\n"
        "First page contains financial information.\n"
        "--- Page 2 ---\n"
        "Second page contains accounting information.\n"
    )

    chunks = chunk_document_text(extracted_text)

    result = save_extracted_document(
        session,
        organization_id=source_document.organization_id,
        source_document_id=source_document.id,
        extracted_text=extracted_text,
        chunks=chunks,
    )

    saved_chunks = session.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.extracted_document_id == result.id)
        .order_by(DocumentChunk.chunk_index)
    ).all()

    assert [chunk.page_number for chunk in saved_chunks] == [1, 2]


def test_save_extracted_document_replaces_existing_extraction(
    session,
    uploaded_source_document,
):
    source_document = uploaded_source_document

    first_text = "Original extracted financial report."
    first_chunks = chunk_document_text(first_text)

    first_result = save_extracted_document(
        session,
        organization_id=source_document.organization_id,
        source_document_id=source_document.id,
        extracted_text=first_text,
        chunks=first_chunks,
    )

    first_id = first_result.id

    second_text = "Updated extracted financial report."
    second_chunks = chunk_document_text(second_text)

    second_result = save_extracted_document(
        session,
        organization_id=source_document.organization_id,
        source_document_id=source_document.id,
        extracted_text=second_text,
        chunks=second_chunks,
    )

    assert second_result.id != first_id
    assert second_result.extracted_text == second_text

    extractions = session.scalars(
        select(ExtractedDocument).where(
            ExtractedDocument.organization_id
            == source_document.organization_id,
            ExtractedDocument.source_document_id
            == source_document.id,
        )
    ).all()

    assert len(extractions) == 1

    saved_chunks = session.scalars(
        select(DocumentChunk).where(
            DocumentChunk.extracted_document_id == second_result.id
        )
    ).all()

    assert len(saved_chunks) == len(second_chunks)
    assert [chunk.content for chunk in saved_chunks] == [
        chunk.content for chunk in second_chunks
    ]


def test_empty_extracted_text_is_rejected(
    session,
    uploaded_source_document,
):
    source_document = uploaded_source_document

    with pytest.raises(ValueError, match="cannot be empty"):
        save_extracted_document(
            session,
            organization_id=source_document.organization_id,
            source_document_id=source_document.id,
            extracted_text="   ",
            chunks=chunk_document_text("Some valid text"),
        )


def test_empty_chunks_are_rejected(
    session,
    uploaded_source_document,
):
    source_document = uploaded_source_document

    with pytest.raises(ValueError, match="At least one"):
        save_extracted_document(
            session,
            organization_id=source_document.organization_id,
            source_document_id=source_document.id,
            extracted_text="Some valid extracted text.",
            chunks=[],
        )


def test_organizations_have_separate_extractions(
    session,
    uploaded_source_document,
):
    first_source = uploaded_source_document

    second_organization = Organization(
        id=uuid4(),
        name="Second Test Company",
        functional_currency="USD",
    )

    session.add(second_organization)
    session.flush()

    # Use a real PDF, not a PDF-looking byte string.
    second_source = register_source_document(
        session,
        organization_id=second_organization.id,
        original_filename="financial_report.pdf",
        file_data=make_pdf("Another financial report for testing."),
        content_type="application/pdf",
        document_type="other",
    )

    first_text = "First organization's financial report."
    second_text = "Second organization's financial report."

    first_result = save_extracted_document(
        session,
        organization_id=first_source.organization_id,
        source_document_id=first_source.id,
        extracted_text=first_text,
        chunks=chunk_document_text(first_text),
    )

    second_result = save_extracted_document(
        session,
        organization_id=second_source.organization_id,
        source_document_id=second_source.id,
        extracted_text=second_text,
        chunks=chunk_document_text(second_text),
    )

    assert first_result.id != second_result.id
    assert first_result.organization_id != second_result.organization_id

    first_chunks = session.scalars(
        select(DocumentChunk).where(
            DocumentChunk.organization_id == first_source.organization_id
        )
    ).all()

    second_chunks = session.scalars(
        select(DocumentChunk).where(
            DocumentChunk.organization_id == second_source.organization_id
        )
    ).all()

    assert len(first_chunks) == 1
    assert len(second_chunks) == 1
    assert first_chunks[0].content == first_text
    assert second_chunks[0].content == second_text


def test_database_rejects_cross_organization_source_document(
    session,
    uploaded_source_document,
):
    source_document = uploaded_source_document

    another_organization = Organization(
        id=uuid4(),
        name="Unauthorized Test Company",
        functional_currency="USD",
    )

    session.add(another_organization)
    session.flush()

    text = "Financial information belonging to another organization."

    with pytest.raises(IntegrityError):
        with session.begin_nested():
            save_extracted_document(
                session,
                organization_id=another_organization.id,
                source_document_id=source_document.id,
                extracted_text=text,
                chunks=chunk_document_text(text),
            )


def test_transaction_rollback_removes_extraction_and_chunks(
    session,
    uploaded_source_document,
):
    source_document = uploaded_source_document

    extracted_text = "Financial report that should be rolled back."
    chunks = chunk_document_text(extracted_text)

    with pytest.raises(RuntimeError):
        with session.begin_nested():
            save_extracted_document(
                session,
                organization_id=source_document.organization_id,
                source_document_id=source_document.id,
                extracted_text=extracted_text,
                chunks=chunks,
            )

            raise RuntimeError("Simulated failure")

    extraction = session.scalar(
        select(ExtractedDocument).where(
            ExtractedDocument.source_document_id == source_document.id
        )
    )

    assert extraction is None
