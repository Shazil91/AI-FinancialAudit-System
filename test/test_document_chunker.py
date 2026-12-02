
import pytest

from app.service.document_chunker import chunk_document_text

def test_empty_text_raises_error():
    with pytest.raises(ValueError, match="cannot be empty"):
        chunk_document_text("")

def test_whitespace_only_text_raises_error():
    with pytest.raises(ValueError, match="cannot be empty"):
        chunk_document_text("   \n  ")

def test_invalid_chunk_size_raises_error():
    with pytest.raises(ValueError, match="chunk_size"):
        chunk_document_text("Some text", chunk_size=0)

def test_invalid_overlap_raises_error():
    with pytest.raises(ValueError, match="chunk_overlap"):
        chunk_document_text(
            "Some text",
            chunk_size=100,
            chunk_overlap=100,
        )

def test_short_text_creates_one_chunk():
    text = "This is a short financial document."

    chunks = chunk_document_text(text)

    assert len(chunks) == 1
    assert chunks[0].content == text
    assert chunks[0].chunk_index == 0
    assert chunks[0].page_number is None
    assert chunks[0].char_start == 0
    assert chunks[0].char_end == len(text)

def test_long_text_creates_multiple_chunks():
    text = "Financial audit evidence. " * 150

    chunks = chunk_document_text(
        text,
        chunk_size=200,
        chunk_overlap=30,
    )

    assert len(chunks) > 1

    for chunk in chunks:
        assert len(chunk.content) <= 200

def test_chunks_have_sequential_indexes():
    text = "Financial audit evidence. " * 150

    chunks = chunk_document_text(
        text,
        chunk_size=200,
        chunk_overlap=30,
    )

    assert [chunk.chunk_index for chunk in chunks] == list(
        range(len(chunks))
    )

def test_chunks_preserve_overlap():
    text = "word " * 100

    chunks = chunk_document_text(
        text,
        chunk_size=100,
        chunk_overlap=20,
    )

    assert len(chunks) > 1

    first = chunks[0]
    second = chunks[1]

    assert second.char_start < first.char_end

def test_character_positions_match_original_text():
    text = "Financial audit evidence. " * 100

    chunks = chunk_document_text(
        text,
        chunk_size=150,
        chunk_overlap=20,
    )

    for chunk in chunks:
        assert text[chunk.char_start:chunk.char_end] == chunk.content

def test_pdf_page_numbers_are_preserved():
    text = (
        "--- Page 1 ---\n"
        "First page contains financial information.\n"
        "--- Page 2 ---\n"
        "Second page contains accounting information.\n"
    )

    chunks = chunk_document_text(text)

    assert len(chunks) == 2
    assert chunks[0].page_number == 1
    assert chunks[1].page_number == 2

def test_pdf_character_positions_match_original_text():
    text = (
        "--- Page 1 ---\n"
        "First page contains financial information.\n"
        "--- Page 2 ---\n"
        "Second page contains accounting information.\n"
    )

    chunks = chunk_document_text(text)

    for chunk in chunks:
        assert text[chunk.char_start:chunk.char_end] == chunk.content

def test_pdf_page_markers_are_not_in_chunk_content():
    text = (
        "--- Page 1 ---\n"
        "First page financial information.\n"
        "--- Page 2 ---\n"
        "Second page accounting information.\n"
    )

    chunks = chunk_document_text(text)

    for chunk in chunks:
        assert "--- Page" not in chunk.content

def test_multiple_chunks_on_same_pdf_page_keep_same_page_number():
    text = (
        "--- Page 1 ---\n"
        + ("Financial information and accounting evidence. " * 30)
    )

    chunks = chunk_document_text(
        text,
        chunk_size=100,
        chunk_overlap=20,
    )

    assert len(chunks) > 1
    assert all(chunk.page_number == 1 for chunk in chunks)