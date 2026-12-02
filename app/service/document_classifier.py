
from dataclasses import dataclass

from app.core.gemini import classify_document_with_gemini
from app.schemas.document_classification import DocumentClassification


DEFAULT_CONFIDENCE_THRESHOLD = 0.80


class DocumentClassificationServiceError(Exception):
    """Raised when document classification fails."""


@dataclass(frozen=True)
class DocumentClassificationOutcome:
    """
    Contains the AI classification and human-review decision.
    """

    classification: DocumentClassification
    requires_review: bool


def classify_document_text(
    document_text: str,
    *,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> DocumentClassificationOutcome:
    """
    Classify extracted document text and determine
    whether human review is required.

    This function does not modify the database.
    """

    # 1. Validate document text.
    if not isinstance(document_text, str):
        raise ValueError("Document text must be a string.")

    if not document_text.strip():
        raise ValueError("Document text cannot be empty.")

    # 2. Validate confidence threshold.
    if (
        isinstance(confidence_threshold, bool)
        or not isinstance(confidence_threshold, (int, float))
        or not 0.0 <= confidence_threshold <= 1.0
    ):
        raise ValueError(
            "Confidence threshold must be between 0 and 1."
        )

    # 3. Ask Gemini to classify the document.
    try:
        classification = classify_document_with_gemini(
            document_text
        )

    except Exception as exc:
        raise DocumentClassificationServiceError(
            "Document classification failed."
        ) from exc

    # 4. Determine whether human review is required.
    requires_review = (
        classification.confidence < confidence_threshold
        or classification.document_type == "other"
    )

    # 5. Return the classification outcome.
    return DocumentClassificationOutcome(
        classification=classification,
        requires_review=requires_review,
    )
