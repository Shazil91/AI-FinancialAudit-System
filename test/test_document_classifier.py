
import pytest

from app.schemas.document_classification import DocumentClassification
from app.service.document_classifier import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    DocumentClassificationOutcome,
    DocumentClassificationServiceError,
    classify_document_text,
)


def create_classification(
    document_type="invoice",
    confidence=0.95,
    reason="The document contains an invoice.",
):
    """Create a sample validated classification."""

    return DocumentClassification(
        document_type=document_type,
        confidence=confidence,
        reason=reason,
    )


def test_high_confidence_classification_does_not_require_review(
    monkeypatch,
):
    classification = create_classification(
        document_type="invoice",
        confidence=0.95,
    )

    monkeypatch.setattr(
        "app.service.document_classifier.classify_document_with_gemini",
        lambda text: classification,
    )

    result = classify_document_text("Sample invoice text")

    assert isinstance(result, DocumentClassificationOutcome)
    assert result.classification == classification
    assert result.requires_review is False


def test_low_confidence_classification_requires_review(
    monkeypatch,
):
    classification = create_classification(
        document_type="invoice",
        confidence=0.60,
    )

    monkeypatch.setattr(
        "app.service.document_classifier.classify_document_with_gemini",
        lambda text: classification,
    )

    result = classify_document_text("Sample invoice text")

    assert result.classification == classification
    assert result.requires_review is True


def test_other_category_always_requires_review(
    monkeypatch,
):
    classification = create_classification(
        document_type="other",
        confidence=0.99,
        reason="The document does not match a supported category.",
    )

    monkeypatch.setattr(
        "app.service.document_classifier.classify_document_with_gemini",
        lambda text: classification,
    )

    result = classify_document_text("Unknown document")

    assert result.classification.document_type == "other"
    assert result.requires_review is True


def test_confidence_equal_to_threshold_does_not_require_review(
    monkeypatch,
):
    classification = create_classification(
        document_type="receipt",
        confidence=DEFAULT_CONFIDENCE_THRESHOLD,
    )

    monkeypatch.setattr(
        "app.service.document_classifier.classify_document_with_gemini",
        lambda text: classification,
    )

    result = classify_document_text("Sample receipt text")

    assert result.requires_review is False


@pytest.mark.parametrize(
    "document_text",
    [
        "",
        "   ",
        None,
        123,
    ],
)
def test_invalid_document_text_raises_value_error(document_text):
    with pytest.raises(ValueError):
        classify_document_text(document_text)


@pytest.mark.parametrize(
    "threshold",
    [
        -0.1,
        1.1,
        True,
        "0.80",
        None,
    ],
)
def test_invalid_confidence_threshold_raises_value_error(threshold):
    with pytest.raises(ValueError):
        classify_document_text(
            "Sample invoice text",
            confidence_threshold=threshold,
        )


def test_gemini_failure_raises_service_error(monkeypatch):
    def mock_gemini_failure(document_text):
        raise RuntimeError("Simulated Gemini API failure")

    monkeypatch.setattr(
        "app.service.document_classifier.classify_document_with_gemini",
        mock_gemini_failure,
    )

    with pytest.raises(DocumentClassificationServiceError) as exc_info:
        classify_document_text("Sample invoice text")

    assert isinstance(exc_info.value.__cause__, RuntimeError)
