
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4
import pytest
from app.service import vector_store


def run_mock_search(organization_id, monkeypatch):
    """Run a search without connecting to Qdrant or PostgreSQL."""

    chunk_id = uuid4()

    # Mock the embedding function.
    monkeypatch.setattr(
        vector_store,
        "embed_search_query",
        lambda question: [0.1] * vector_store.VECTOR_SIZE,
    )

    # Mock Qdrant.
    client = MagicMock()
    client.collection_exists.return_value = True
    client.query_points.return_value = SimpleNamespace(
        points=[
            SimpleNamespace(
                id=str(chunk_id),
                score=0.95,
            )
        ]
    )

    # Mock PostgreSQL.
    session = MagicMock()
    session.execute.return_value.all.return_value = []

    results = vector_store.search_document_chunks(
        session,
        organization_id=organization_id,
        question="What was the net profit?",
        limit=5,
        client=client,
    )

    return results, client, session, chunk_id


def test_qdrant_search_is_filtered_by_organization(monkeypatch):
    organization_id = uuid4()

    _, client, _, _ = run_mock_search(
        organization_id,
        monkeypatch,
    )

    # Confirm Qdrant received an organization filter.
    client.query_points.assert_called_once()

    query_filter = client.query_points.call_args.kwargs[
        "query_filter"
    ]

    assert len(query_filter.must) == 1

    condition = query_filter.must[0]

    assert condition.key == "organization_id"
    assert condition.match.value == str(organization_id)


def test_postgres_lookup_also_filters_by_organization(
    monkeypatch,
):
    organization_id = uuid4()

    results, _, session, _ = run_mock_search(
        organization_id,
        monkeypatch,
    )

    # No PostgreSQL records were returned by our mock.
    assert results == []

    # Inspect the actual SQLAlchemy statement.
    statement = session.execute.call_args.args[0]

    compiled = statement.compile()

    # The SQL must contain an organization_id condition.
    assert "organization_id" in str(compiled)

    # The requested organization UUID must be a bound SQL parameter.
    assert organization_id in compiled.params.values()


def test_unmatched_qdrant_chunk_is_not_returned(
    monkeypatch,
):
    organization_id = uuid4()

    results, client, session, _ = run_mock_search(
        organization_id,
        monkeypatch,
    )

    # Qdrant returned a candidate, but PostgreSQL returned
    # no matching organization-owned chunk.
    assert results == []

    # Both retrieval layers were called.
    client.query_points.assert_called_once()
    session.execute.assert_called_once()

def make_indexing_setup(chunk_count=2):
    """Create mocked PostgreSQL chunks and a Qdrant client."""

    organization_id = uuid4()
    extracted_document_id = uuid4()

    chunks = [
        SimpleNamespace(
            id=uuid4(),
            organization_id=organization_id,
            extracted_document_id=extracted_document_id,
            chunk_index=i,
            page_number=i + 1,
            content=f"Financial document chunk {i}",
        )
        for i in range(chunk_count)
    ]

    session = MagicMock()
    session.scalars.return_value.all.return_value = chunks

    client = MagicMock()
    client.collection_exists.return_value = True

    return organization_id, extracted_document_id, chunks, session, client


def test_indexing_fails_when_embedding_api_fails(monkeypatch):
    organization_id, extracted_id, _, session, client = (
        make_indexing_setup()
    )

    def failed_embedding(texts):
        raise RuntimeError("Embedding API unavailable")

    monkeypatch.setattr(
        vector_store,
        "embed_document_chunks",
        failed_embedding,
    )

    with pytest.raises(RuntimeError, match="Embedding API unavailable"):
        vector_store.index_document_chunks(
            session,
            organization_id=organization_id,
            extracted_document_id=extracted_id,
            client=client,
        )

    session.rollback.assert_called_once()
    client.upsert.assert_not_called()


def test_indexing_fails_when_qdrant_upsert_fails(monkeypatch):
    organization_id, extracted_id, _, session, client = (
        make_indexing_setup(chunk_count=2)
    )

    monkeypatch.setattr(
        vector_store,
        "embed_document_chunks",
        lambda texts: [
            [0.1] * vector_store.VECTOR_SIZE
            for _ in texts
        ],
    )

    # First batch succeeds; second batch fails.
    client.upsert.side_effect = [
        None,
        RuntimeError("Qdrant unavailable"),
    ]

    with pytest.raises(RuntimeError, match="Qdrant unavailable"):
        vector_store.index_document_chunks(
            session,
            organization_id=organization_id,
            extracted_document_id=extracted_id,
            client=client,
            batch_size=1,
        )

    assert client.upsert.call_count == 2


def test_indexing_rejects_incorrect_embedding_dimensions(monkeypatch):
    organization_id, extracted_id, _, session, client = (
        make_indexing_setup(chunk_count=1)
    )

    monkeypatch.setattr(
        vector_store,
        "embed_document_chunks",
        lambda texts: [[0.1] * 100],
    )

    with pytest.raises(ValueError, match="Invalid embedding dimension"):
        vector_store.index_document_chunks(
            session,
            organization_id=organization_id,
            extracted_document_id=extracted_id,
            client=client,
        )

    client.upsert.assert_not_called()


def test_indexing_rejects_incorrect_embedding_count(monkeypatch):
    organization_id, extracted_id, _, session, client = (
        make_indexing_setup(chunk_count=2)
    )

    # Two chunks, but only one embedding returned.
    monkeypatch.setattr(
        vector_store,
        "embed_document_chunks",
        lambda texts: [[0.1] * vector_store.VECTOR_SIZE],
    )

    with pytest.raises(
        ValueError,
        match="Embedding count does not match",
    ):
        vector_store.index_document_chunks(
            session,
            organization_id=organization_id,
            extracted_document_id=extracted_id,
            client=client,
        )

    client.upsert.assert_not_called()


def test_indexing_rejects_nan_and_infinite_embeddings(monkeypatch):
    organization_id, extracted_id, _, session, client = (
        make_indexing_setup(chunk_count=1)
    )

    invalid_vector = [0.1] * vector_store.VECTOR_SIZE
    invalid_vector[0] = float("nan")

    monkeypatch.setattr(
        vector_store,
        "embed_document_chunks",
        lambda texts: [invalid_vector],
    )

    with pytest.raises(
        ValueError,
        match="NaN or infinite",
    ):
        vector_store.index_document_chunks(
            session,
            organization_id=organization_id,
            extracted_document_id=extracted_id,
            client=client,
        )

    client.upsert.assert_not_called()


def test_successful_retry_after_qdrant_failure(monkeypatch):
    organization_id, extracted_id, chunks, session, client = (
        make_indexing_setup(chunk_count=1)
    )

    monkeypatch.setattr(
        vector_store,
        "embed_document_chunks",
        lambda texts: [
            [0.1] * vector_store.VECTOR_SIZE
            for _ in texts
        ],
    )

    # First indexing attempt fails.
    client.upsert.side_effect = RuntimeError("Temporary Qdrant failure")

    with pytest.raises(RuntimeError):
        vector_store.index_document_chunks(
            session,
            organization_id=organization_id,
            extracted_document_id=extracted_id,
            client=client,
        )

    first_attempt_id = client.upsert.call_args.kwargs["points"][0].id

    # Second attempt succeeds.
    client.upsert.side_effect = None

    result = vector_store.index_document_chunks(
        session,
        organization_id=organization_id,
        extracted_document_id=extracted_id,
        client=client,
    )

    second_attempt_id = client.upsert.call_args.kwargs["points"][0].id

    assert result == 1

    # Same PostgreSQL chunk ID means retry is idempotent.
    assert first_attempt_id == second_attempt_id
    assert str(chunks[0].id) == first_attempt_id