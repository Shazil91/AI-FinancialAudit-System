
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.service import embedding_service as embedding


@pytest.fixture
def mock_gemini(monkeypatch):
    mock = Mock()
    monkeypatch.setattr(
        embedding.client.models,
        "embed_content",
        mock,
    )
    return mock


def make_response(vectors):
    return SimpleNamespace(
        embeddings=[
            SimpleNamespace(values=vector)
            for vector in vectors
        ]
    )


def make_vector(size=768):
    return [0.1] * size


# -----------------------------------------
# Single document chunk tests
# -----------------------------------------

def test_embed_document_chunk_success(mock_gemini):
    mock_gemini.return_value = make_response([make_vector()])

    result = embedding.embed_document_chunk("Financial revenue data")

    assert len(result) == 768
    assert result == make_vector()
    mock_gemini.assert_called_once()

    kwargs = mock_gemini.call_args.kwargs
    assert kwargs["model"] == embedding.EMBEDDING_MODEL
    assert kwargs["contents"] == (
        "title: none | text: Financial revenue data"
    )
    assert kwargs["config"].output_dimensionality == 768


@pytest.mark.parametrize("text", ["", " ", "\n", "\t"])
def test_embed_document_chunk_empty_text(mock_gemini, text):
    with pytest.raises(ValueError, match="Document chunk cannot be empty"):
        embedding.embed_document_chunk(text)

    mock_gemini.assert_not_called()


def test_embed_document_chunk_no_embeddings(mock_gemini):
    mock_gemini.return_value = make_response([])

    with pytest.raises(RuntimeError, match="no embeddings"):
        embedding.embed_document_chunk("Revenue data")


def test_embed_document_chunk_wrong_dimensions(mock_gemini):
    mock_gemini.return_value = make_response([make_vector(512)])

    with pytest.raises(RuntimeError, match="unexpected vector dimension"):
        embedding.embed_document_chunk("Revenue data")


# -----------------------------------------
# Search query tests
# -----------------------------------------

def test_embed_search_query_success(mock_gemini):
    mock_gemini.return_value = make_response([make_vector()])

    result = embedding.embed_search_query("What is total revenue?")

    assert len(result) == 768
    assert result == make_vector()
    mock_gemini.assert_called_once()

    kwargs = mock_gemini.call_args.kwargs
    assert kwargs["model"] == embedding.EMBEDDING_MODEL
    assert kwargs["contents"] == (
        "task: search result | query: What is total revenue?"
    )
    assert kwargs["config"].output_dimensionality == 768


@pytest.mark.parametrize("query", ["", " ", "\n", "\t"])
def test_embed_search_query_empty_text(mock_gemini, query):
    with pytest.raises(ValueError, match="Search query cannot be empty"):
        embedding.embed_search_query(query)

    mock_gemini.assert_not_called()


def test_embed_search_query_no_embeddings(mock_gemini):
    mock_gemini.return_value = make_response([])

    with pytest.raises(RuntimeError, match="no embeddings"):
        embedding.embed_search_query("Total revenue")


def test_embed_search_query_wrong_dimensions(mock_gemini):
    mock_gemini.return_value = make_response([make_vector(512)])

    with pytest.raises(RuntimeError, match="unexpected vector dimension"):
        embedding.embed_search_query("Total revenue")


# -----------------------------------------
# Batch document embedding tests
# -----------------------------------------

def test_embed_document_chunks_success(mock_gemini):
    vectors = [make_vector(), make_vector()]
    mock_gemini.return_value = make_response(vectors)

    result = embedding.embed_document_chunks(
        ["Revenue data", "Expense data"]
    )

    assert len(result) == 2
    assert all(len(vector) == 768 for vector in result)
    assert result == vectors
    mock_gemini.assert_called_once()

    kwargs = mock_gemini.call_args.kwargs
    assert kwargs["model"] == embedding.EMBEDDING_MODEL
    assert len(kwargs["contents"]) == 2
    assert kwargs["config"].output_dimensionality == 768


def test_embed_document_chunks_empty_list(mock_gemini):
    with pytest.raises(ValueError, match="At least one document chunk"):
        embedding.embed_document_chunks([])

    mock_gemini.assert_not_called()


@pytest.mark.parametrize(
    "texts",
    [
        ["Revenue", ""],
        ["", "Expenses"],
        ["Revenue", " ", "Expenses"],
    ],
)
def test_embed_document_chunks_contains_empty_text(
    mock_gemini, texts
):
    with pytest.raises(ValueError, match="Document chunks cannot be empty"):
        embedding.embed_document_chunks(texts)

    mock_gemini.assert_not_called()


def test_embed_document_chunks_no_embeddings(mock_gemini):
    mock_gemini.return_value = make_response([])

    with pytest.raises(RuntimeError, match="no embeddings"):
        embedding.embed_document_chunks(["Revenue", "Expenses"])


def test_embed_document_chunks_wrong_count(mock_gemini):
    mock_gemini.return_value = make_response([make_vector()])

    with pytest.raises(RuntimeError, match="Expected 2 embeddings"):
        embedding.embed_document_chunks(["Revenue", "Expenses"])


def test_embed_document_chunks_wrong_dimensions(mock_gemini):
    mock_gemini.return_value = make_response(
        [make_vector(), make_vector(512)]
    )

    with pytest.raises(RuntimeError, match="unexpected vector dimension"):
        embedding.embed_document_chunks(["Revenue", "Expenses"])
3