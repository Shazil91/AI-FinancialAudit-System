import re
from dataclasses import dataclass


PAGE_MARKER = re.compile(
    r"(?m)^--- Page (?P<page>\d+) ---[ \t]*(?:\r?\n|$)"
)


@dataclass(frozen=True)
class DocumentTextChunk:
    chunk_index: int
    content: str
    page_number: int | None
    char_start: int
    char_end: int


def _get_text_segments(text: str):
    """
    Split PDF text into page segments.

    Other document formats are returned as one segment
    with no page number.
    """

    matches = list(PAGE_MARKER.finditer(text))

    if not matches:
        return [(None, 0, len(text))]

    segments = []

    for index, match in enumerate(matches):
        segment_start = match.end()

        if index + 1 < len(matches):
            segment_end = matches[index + 1].start()
        else:
            segment_end = len(text)

        segments.append(
            (
                int(match.group("page")),
                segment_start,
                segment_end,
            )
        )

    return segments


def chunk_document_text(
    text: str,
    *,
    chunk_size: int = 1200,
    chunk_overlap: int = 150,
) -> list[DocumentTextChunk]:
    """
    Split extracted document text into overlapping chunks.

    Character positions refer to the original extracted text.
    Page numbers are preserved when PDF page markers exist.
    """

    if not isinstance(text, str) or not text.strip():
        raise ValueError("Document text cannot be empty.")

    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")

    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError(
            "chunk_overlap must be non-negative "
            "and smaller than chunk_size."
        )

    chunks = []

    segments = _get_text_segments(text)

    for page_number, segment_start, segment_end in segments:

        segment = text[segment_start:segment_end]

        # Remove surrounding whitespace while keeping
        # character positions accurate.
        leading_whitespace = len(segment) - len(segment.lstrip())
        trailing_length = len(segment.rstrip())

        content_start = leading_whitespace
        content_end = trailing_length

        if content_end <= content_start:
            continue

        segment = segment[content_start:content_end]
        absolute_segment_start = segment_start + content_start

        local_start = 0

        while local_start < len(segment):

            local_end = min(
                local_start + chunk_size,
                len(segment),
            )

            # Prefer breaking at a newline or space rather
            # than splitting in the middle of a word.
            if local_end < len(segment):

                minimum_break = (
                    local_start + int(chunk_size * 0.70)
                )

                newline_position = segment.rfind(
                    "\n",
                    minimum_break,
                    local_end,
                )

                space_position = segment.rfind(
                    " ",
                    minimum_break,
                    local_end,
                )

                break_position = max(
                    newline_position,
                    space_position,
                )

                if break_position > local_start:
                    local_end = break_position + 1

            raw_content = segment[local_start:local_end]
            
            left_trim = len(raw_content) - len(raw_content.lstrip())
            right_trim = len(raw_content.rstrip())

            actual_start = local_start + left_trim
            actual_end = local_start + right_trim

            if actual_end > actual_start:

             chunks.append(
               DocumentTextChunk(
                chunk_index=len(chunks),
                content=segment[actual_start:actual_end],
                page_number=page_number,
                char_start=(
                absolute_segment_start + actual_start
                ),
               char_end=(
                  absolute_segment_start + actual_end
                ),
             )
            )

            if local_end >= len(segment):
                break

            # Move backwards to create overlapping context.
            local_start = max(
                local_start + 1,
                local_end - chunk_overlap,
            )

    if not chunks:
        raise ValueError(
            "No usable text chunks could be created."
        )

    return chunks
