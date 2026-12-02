import math

from dataclasses import dataclass
from uuid import UUID

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointIdsList,
    PointStruct,
    VectorParams,
)
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.qdrant import get_qdrant_client
from app.models.extracted_document import (
    DocumentChunk,
    ExtractedDocument,
)
from app.models.source_document import SourceDocument
from app.service.embedding_service import (
    embed_document_chunks,
    embed_search_query,
)


COLLECTION_NAME = "financial_audit_documents"
VECTOR_SIZE = 768
EMBEDDING_BATCH_SIZE = 32


@dataclass
class DocumentSearchResult:
    chunk_id: UUID
    extracted_document_id: UUID
    source_document_id: UUID
    original_filename: str
    content: str
    score: float
    chunk_index: int
    page_number: int | None
    document_status: str

def create_document_collection(
    client: QdrantClient | None = None,
) -> None:
    """Create the collection if it doesn't exist."""

    if client is None:
        client = get_qdrant_client()

    if client.collection_exists(COLLECTION_NAME):
        return

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(
            size=VECTOR_SIZE,
            distance=Distance.COSINE,
        ),
    )



def index_document_chunks(
    session: Session,
    *,
    organization_id: UUID,
    extracted_document_id: UUID,
    client: QdrantClient | None = None,
    batch_size: int = EMBEDDING_BATCH_SIZE,
) -> int:
    """
    Embed PostgreSQL document chunks and upsert them into Qdrant.

    The chunks are first copied into plain Python data.
    The PostgreSQL read transaction is then closed before
    embedding API calls and Qdrant network requests begin.

    Returns the number of successfully indexed chunks.
    """

    if batch_size < 1:
        raise ValueError("Batch size must be at least 1.")

    # --------------------------------------------------
    # STEP 1: Read chunks from PostgreSQL.
    # --------------------------------------------------

    chunks = session.scalars(
        select(DocumentChunk)
        .where(
            DocumentChunk.organization_id == organization_id,
            DocumentChunk.extracted_document_id == extracted_document_id,
        )
        .order_by(DocumentChunk.chunk_index)
    ).all()

    if not chunks:
        raise ValueError(
            "No document chunks found for this organization and document."
        )

    # Copy all required values before ending the transaction.
    chunk_data = [
        {
            "id": str(chunk.id),
            "organization_id": str(chunk.organization_id),
            "extracted_document_id": str(
                chunk.extracted_document_id
            ),
            "chunk_index": chunk.chunk_index,
            "page_number": chunk.page_number,
            "content": chunk.content,
        }
        for chunk in chunks
    ]

    # IMPORTANT:
    # End the PostgreSQL read transaction before external API calls.
    # This function must receive a session with no pending writes.
    session.rollback()

    # --------------------------------------------------
    # STEP 2: Connect to Qdrant.
    # --------------------------------------------------

    if client is None:
        client = get_qdrant_client()

    create_document_collection(client)

    # --------------------------------------------------
    # STEP 3: Embed and index batches.
    # --------------------------------------------------

    indexed_count = 0

    for start in range(0, len(chunk_data), batch_size):
        batch = chunk_data[start:start + batch_size]

        vectors = embed_document_chunks(
            [chunk["content"] for chunk in batch]
        )

        if len(vectors) != len(batch):
            raise ValueError(
                "Embedding count does not match the number of chunks."
            )

        points = []

        for chunk, vector in zip(batch, vectors):
            if len(vector) != VECTOR_SIZE:
                raise ValueError(
                    f"Invalid embedding dimension: expected "
                    f"{VECTOR_SIZE}, received {len(vector)}."
                )

            try:
                vector = [float(value) for value in vector]
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "Embedding contains a non-numeric value."
                ) from exc

            if not all(math.isfinite(value) for value in vector):
                raise ValueError(
                    "Embedding contains NaN or infinite values."
                )

            points.append(
                PointStruct(
                    id=chunk["id"],
                    vector=vector,
                    payload={
                        "organization_id": chunk["organization_id"],
                        "extracted_document_id": (
                            chunk["extracted_document_id"]
                        ),
                        "chunk_id": chunk["id"],
                        "chunk_index": chunk["chunk_index"],
                        "page_number": chunk["page_number"],
                    },
                )
            )

        # Upsert is idempotent because each point uses its
        # stable PostgreSQL chunk UUID as its Qdrant ID.
        client.upsert(
            collection_name=COLLECTION_NAME,
            points=points,
            wait=True,
        )

        indexed_count += len(points)

    return indexed_count


def delete_document_vectors(
     *,
    organization_id: UUID,
    extracted_document_id: UUID,
    client: QdrantClient | None = None,
) -> None:
       """
       Delete all Qdrant vectors belonging to one document extraction.
       """

       if client is None:
          client = get_qdrant_client()

       if not client.collection_exists(COLLECTION_NAME):
          return

       client.delete(
         collection_name=COLLECTION_NAME,
         points_selector=Filter(
            must=[
                FieldCondition(
                    key="organization_id",
                    match=MatchValue(value=str(organization_id)),
                ),
                FieldCondition(
                    key="extracted_document_id",
                    match=MatchValue(value=str(extracted_document_id)),
                ),
            ]
        ),
         wait=True,
    )
    
def search_document_chunks(
    session: Session,
    *,
    organization_id: UUID,
    question: str,
    limit: int = 5,
    include_needs_review: bool = False,
    client: QdrantClient | None = None,
) -> list[DocumentSearchResult]:
    """
    Search Qdrant for relevant document chunks.

    Qdrant performs similarity search.
    PostgreSQL provides the original text and document status.

    By default, only processed documents are returned.
    """

    if not question.strip():
        raise ValueError("Search question cannot be empty.")

    if limit < 1:
        raise ValueError("Search limit must be at least 1.")

    if client is None:
        client = get_qdrant_client()

    if not client.collection_exists(COLLECTION_NAME):
        return []

    # 1. Convert the user's question into an embedding.
    query_vector = embed_search_query(question)

    # 2. Search only within this organization's vectors.
    # Fetch extra candidates because some may be excluded by
    # PostgreSQL document-status checks.
    candidate_limit = min(limit * 5, 100)

    search_response = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        query_filter=Filter(
            must=[
                FieldCondition(
                    key="organization_id",
                    match=MatchValue(value=str(organization_id)),
                )
            ]
        ),
        limit=candidate_limit,
        with_payload=True,
        with_vectors=False,
    )

    points = search_response.points

    if not points:
        return []

    # 3. Collect the matching chunk IDs.
    chunk_ids = [UUID(str(point.id)) for point in points]

    # 4. Retrieve original text and status from PostgreSQL.
    statement = (
        select(
            DocumentChunk,
            ExtractedDocument.source_document_id,
            SourceDocument.status,
            SourceDocument.original_filename,
        )
        .join(
            ExtractedDocument,
            and_(
                DocumentChunk.organization_id
                == ExtractedDocument.organization_id,
                DocumentChunk.extracted_document_id
                == ExtractedDocument.id,
            ),
        )
        .join(
            SourceDocument,
            and_(
                ExtractedDocument.organization_id
                == SourceDocument.organization_id,
                ExtractedDocument.source_document_id
                == SourceDocument.id,
            ),
        )
        .where(
            DocumentChunk.id.in_(chunk_ids),
            DocumentChunk.organization_id == organization_id,
        )
    )

    rows = session.execute(statement).all()

    # Map PostgreSQL records by chunk ID.
    database_chunks = {
    chunk.id: (
        chunk,
        source_document_id,
        status,
        original_filename,
    )
    for chunk, source_document_id, status, original_filename in rows
    }

    # 5. Preserve Qdrant's similarity ranking.
    results = []

    for point in points:
        chunk_id = UUID(str(point.id))

        record = database_chunks.get(chunk_id)

        if record is None:
            continue

        chunk, source_document_id, status, original_filename = record

        allowed_statuses = (
            {"processed", "needs_review"}
            if include_needs_review
            else {"processed"}
        )

        if status not in allowed_statuses:
            continue

        results.append(
            DocumentSearchResult(
                chunk_id=chunk.id,
                extracted_document_id=chunk.extracted_document_id,
                source_document_id=source_document_id,
                original_filename=original_filename,
                content=chunk.content,
                score=float(point.score),
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                document_status=status,
            )
        )

        if len(results) >= limit:
            break

    return results
