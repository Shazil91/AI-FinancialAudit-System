
import hashlib
from uuid import uuid4

import pymupdf
import pytest
from sqlalchemy import func, select

from app.models.accounting import Organization
from app.models.source_document import SourceDocument
from app.models.source_document_file import SourceDocumentFile
from app.service.source_document import (
    MAX_SOURCE_DOCUMENT_SIZE_BYTES,
    MAX_SOURCE_DOCUMENT_DESCRIPTION_LENGTH,
    SourceDocumentError,
    change_source_document_status,
    get_source_document,
    get_source_document_file,
    list_source_documents,
    register_source_document,
)


# ---------------------------------------------------------
# PDF TEST HELPER
# ---------------------------------------------------------

def make_pdf(text: str = "Financial document for testing") -> bytes:
    """Generate a genuine PDF file for document upload tests."""

    pdf = pymupdf.open()

    try:
        page = pdf.new_page()
        page.insert_text((72, 72), text)
        return pdf.tobytes()
    finally:
        pdf.close()


# Reusable valid PDF.
PDF_DATA = make_pdf()


# ---------------------------------------------------------
# REGISTRATION TESTS
# ---------------------------------------------------------

def test_register_source_document(session, accounting_setup):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice_001.pdf",
        file_data=PDF_DATA,
        content_type="application/pdf",
        document_type="invoice",
        description="Office equipment purchase",
    )

    assert document.id is not None
    assert document.organization_id == organization.id
    assert document.original_filename == "invoice_001.pdf"
    assert document.content_type == "application/pdf"
    assert document.file_size_bytes == len(PDF_DATA)
    assert document.sha256_hash == hashlib.sha256(PDF_DATA).hexdigest()
    assert document.document_type == "invoice"
    assert document.status == "uploaded"
    assert document.description == "Office equipment purchase"

    assert document.file is not None
    assert document.file.file_data == PDF_DATA
    assert document.file.organization_id == organization.id


def test_get_source_document(session, accounting_setup):
    organization = accounting_setup["organization"]

    created_document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="receipt.pdf",
        file_data=make_pdf("Receipt document"),
        content_type="application/pdf",
        document_type="receipt",
    )

    retrieved_document = get_source_document(
        session,
        organization_id=organization.id,
        document_id=created_document.id,
    )

    assert retrieved_document.id == created_document.id
    assert retrieved_document.original_filename == "receipt.pdf"


def test_list_source_documents(session, accounting_setup):
    organization = accounting_setup["organization"]

    register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=make_pdf("Invoice document"),
        content_type="application/pdf",
        document_type="invoice",
    )

    register_source_document(
        session,
        organization_id=organization.id,
        original_filename="receipt.pdf",
        file_data=make_pdf("Receipt document"),
        content_type="application/pdf",
        document_type="receipt",
    )

    documents = list_source_documents(
        session,
        organization_id=organization.id,
    )

    assert len(documents) == 2


def test_filter_source_documents_by_type(session, accounting_setup):
    organization = accounting_setup["organization"]

    register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=make_pdf("Invoice document"),
        content_type="application/pdf",
        document_type="invoice",
    )

    register_source_document(
        session,
        organization_id=organization.id,
        original_filename="receipt.pdf",
        file_data=make_pdf("Receipt document"),
        content_type="application/pdf",
        document_type="receipt",
    )

    invoices = list_source_documents(
        session,
        organization_id=organization.id,
        document_type="invoice",
    )

    assert len(invoices) == 1
    assert invoices[0].document_type == "invoice"


# ---------------------------------------------------------
# FILE VALIDATION TESTS
# ---------------------------------------------------------

def test_empty_file_is_rejected(session, accounting_setup):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invoice.pdf",
            file_data=b"",
            content_type="application/pdf",
        )


def test_non_bytes_file_data_is_rejected(session, accounting_setup):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError, match="must be bytes"):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invoice.pdf",
            file_data="This is not bytes",
            content_type="application/pdf",
        )


def test_file_exceeding_maximum_size_is_rejected(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    oversized_file = b"x" * (MAX_SOURCE_DOCUMENT_SIZE_BYTES + 1)

    with pytest.raises(SourceDocumentError, match="25 MB"):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="large_invoice.pdf",
            file_data=oversized_file,
            content_type="application/pdf",
        )


def test_invalid_pdf_content_is_rejected(session, accounting_setup):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError, match="Invalid document file"):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="fake.pdf",
            file_data=b"This is not a real PDF file",
            content_type="application/pdf",
        )


def test_mismatched_file_extension_is_rejected(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError, match="Invalid document file"):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invoice.docx",
            file_data=PDF_DATA,
            content_type="application/pdf",
        )


def test_invalid_file_is_rejected_before_database_insert(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invalid.pdf",
            file_data=b"Not a valid PDF",
            content_type="application/pdf",
        )

    document_count = session.scalar(
        select(func.count())
        .select_from(SourceDocument)
        .where(SourceDocument.organization_id == organization.id)
    )

    file_count = session.scalar(
        select(func.count())
        .select_from(SourceDocumentFile)
        .where(SourceDocumentFile.organization_id == organization.id)
    )

    assert document_count == 0
    assert file_count == 0


# ---------------------------------------------------------
# FILE METADATA TESTS
# ---------------------------------------------------------

def test_sha256_hash_is_calculated_correctly(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]
    file_data = make_pdf("Unique financial report")

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="report.pdf",
        file_data=file_data,
        content_type="application/pdf",
    )

    expected_hash = hashlib.sha256(file_data).hexdigest()

    assert document.sha256_hash == expected_hash


def test_file_size_is_calculated_correctly(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]
    file_data = make_pdf("Financial report content")

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="report.pdf",
        file_data=file_data,
        content_type="application/pdf",
    )

    assert document.file_size_bytes == len(file_data)


# ---------------------------------------------------------
# DOCUMENT TYPE VALIDATION TESTS
# ---------------------------------------------------------

def test_invalid_document_type_is_rejected(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError, match="Invalid document type"):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invoice.pdf",
            file_data=make_pdf("Invalid document type"),
            content_type="application/pdf",
            document_type="unknown_type",
        )


@pytest.mark.parametrize(
    "document_type",
    [None, [], {}, 123, True],
)
def test_invalid_document_type_data_is_rejected(
    session,
    accounting_setup,
    document_type,
):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError, match="Invalid document type"):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invoice.pdf",
            file_data=make_pdf("Invalid type data"),
            content_type="application/pdf",
            document_type=document_type,
        )


# ---------------------------------------------------------
# DESCRIPTION VALIDATION TESTS
# ---------------------------------------------------------

def test_description_is_trimmed(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=make_pdf("Description trimming"),
        content_type="application/pdf",
        description="  Office equipment purchase  ",
    )

    assert document.description == "Office equipment purchase"


def test_empty_description_becomes_none(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=make_pdf("Empty description"),
        content_type="application/pdf",
        description="   ",
    )

    assert document.description is None


def test_non_string_description_is_rejected(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError, match="Description must be text"):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invoice.pdf",
            file_data=make_pdf("Invalid description"),
            content_type="application/pdf",
            description=123,
        )


def test_description_exceeding_limit_is_rejected(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    oversized_description = (
        "A" * (MAX_SOURCE_DOCUMENT_DESCRIPTION_LENGTH + 1)
    )

    with pytest.raises(SourceDocumentError, match="1000 characters"):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invoice.pdf",
            file_data=make_pdf("Long description"),
            content_type="application/pdf",
            description=oversized_description,
        )


def test_description_at_maximum_length_is_accepted(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    description = "A" * MAX_SOURCE_DOCUMENT_DESCRIPTION_LENGTH

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=make_pdf("Maximum description"),
        content_type="application/pdf",
        description=description,
    )

    assert document.description == description


# ---------------------------------------------------------
# ORGANIZATION ISOLATION TESTS
# ---------------------------------------------------------

def test_nonexistent_organization_is_rejected(session):
    with pytest.raises(SourceDocumentError, match="Organization does not exist"):
        register_source_document(
            session,
            organization_id=uuid4(),
            original_filename="invoice.pdf",
            file_data=PDF_DATA,
            content_type="application/pdf",
        )


def test_document_cannot_be_retrieved_by_another_organization(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=PDF_DATA,
        content_type="application/pdf",
    )

    another_organization = Organization(
        id=uuid4(),
        name="Another Test Company",
        functional_currency="PKR",
    )

    session.add(another_organization)
    session.flush()

    with pytest.raises(SourceDocumentError):
        get_source_document(
            session,
            organization_id=another_organization.id,
            document_id=document.id,
        )


# ---------------------------------------------------------
# DOCUMENT STATUS TESTS
# ---------------------------------------------------------

def test_change_source_document_status_allows_valid_transition(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=PDF_DATA,
        content_type="application/pdf",
        document_type="invoice",
    )

    updated_document = change_source_document_status(
        session,
        organization_id=organization.id,
        document_id=document.id,
        new_status="pending",
    )

    assert updated_document.status == "pending"


def test_change_source_document_status_rejects_invalid_transition(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=PDF_DATA,
        content_type="application/pdf",
    )

    with pytest.raises(SourceDocumentError):
        change_source_document_status(
            session,
            organization_id=organization.id,
            document_id=document.id,
            new_status="processed",
        )


def test_change_source_document_status_rejects_unknown_status(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=PDF_DATA,
        content_type="application/pdf",
    )

    with pytest.raises(SourceDocumentError):
        change_source_document_status(
            session,
            organization_id=organization.id,
            document_id=document.id,
            new_status="approved",
        )


def test_change_source_document_status_rejects_other_organization(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=PDF_DATA,
        content_type="application/pdf",
    )

    another_organization = Organization(
        name="Another Organization",
        functional_currency="USD",
    )

    session.add(another_organization)
    session.flush()

    with pytest.raises(SourceDocumentError):
        change_source_document_status(
            session,
            organization_id=another_organization.id,
            document_id=document.id,
            new_status="pending",
        )


# ---------------------------------------------------------
# ORIGINAL FILE RETRIEVAL TESTS
# ---------------------------------------------------------

def test_get_source_document_file(session, accounting_setup):
    organization = accounting_setup["organization"]
    original_data = make_pdf("Original financial document content")

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=original_data,
        content_type="application/pdf",
        document_type="invoice",
    )

    retrieved_data = get_source_document_file(
        session,
        organization_id=organization.id,
        document_id=document.id,
    )

    assert retrieved_data == original_data
    assert isinstance(retrieved_data, bytes)


def test_get_source_document_file_rejects_another_organization(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=PDF_DATA,
        content_type="application/pdf",
    )

    with pytest.raises(SourceDocumentError):
        get_source_document_file(
            session,
            organization_id=uuid4(),
            document_id=document.id,
        )


def test_get_source_document_file_rejects_nonexistent_document(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    with pytest.raises(SourceDocumentError):
        get_source_document_file(
            session,
            organization_id=organization.id,
            document_id=uuid4(),
        )


def test_get_source_document_file_detects_tampering(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]
    original_data = make_pdf("Original financial document")

    document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=original_data,
        content_type="application/pdf",
    )

    # Simulate corruption or unauthorized modification.
    document.file.file_data = make_pdf("Modified financial document")
    session.flush()

    with pytest.raises(SourceDocumentError, match="integrity check failed"):
        get_source_document_file(
            session,
            organization_id=organization.id,
            document_id=document.id,
        )


# ---------------------------------------------------------
# DUPLICATE UPLOAD TESTS
# ---------------------------------------------------------

def test_duplicate_file_upload_is_rejected(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]
    file_data = make_pdf("Same financial document")

    register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=file_data,
        content_type="application/pdf",
    )

    with pytest.raises(
        SourceDocumentError,
        match="already been uploaded",
    ):
        register_source_document(
            session,
            organization_id=organization.id,
            original_filename="invoice_copy.pdf",
            file_data=file_data,
            content_type="application/pdf",
        )


def test_same_file_can_be_uploaded_by_different_organizations(
    session,
    accounting_setup,
):
    organization = accounting_setup["organization"]

    another_organization = Organization(
        name="Another Company",
        functional_currency="PKR",
    )

    session.add(another_organization)
    session.flush()

    file_data = make_pdf("Shared financial document")

    first_document = register_source_document(
        session,
        organization_id=organization.id,
        original_filename="invoice.pdf",
        file_data=file_data,
        content_type="application/pdf",
    )

    second_document = register_source_document(
        session,
        organization_id=another_organization.id,
        original_filename="invoice.pdf",
        file_data=file_data,
        content_type="application/pdf",
    )

    assert first_document.id != second_document.id
    assert first_document.sha256_hash == second_document.sha256_hash
    assert first_document.organization_id != second_document.organization_id
