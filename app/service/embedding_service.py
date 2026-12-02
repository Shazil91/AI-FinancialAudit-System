from google.genai import types

from app.core.gemini import client


EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_DIMENSIONS = 768


def embed_document_chunk(text: str) -> list[float]:
    """Generate an embedding for a single financial document chunk."""

    if not text.strip():
        raise ValueError("Document chunk cannot be empty.")

    response = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=f"title: none | text: {text}",
        config=types.EmbedContentConfig(
            output_dimensionality=EMBEDDING_DIMENSIONS
        ),
    )

    if not response.embeddings:
        raise RuntimeError("Gemini returned no embeddings.")

    vector = response.embeddings[0].values

    if len(vector) != EMBEDDING_DIMENSIONS:
        raise RuntimeError("Gemini returned an unexpected vector dimension.")

    return vector


def embed_search_query(query: str) -> list[float]:
    """Generate an embedding for a user's search query."""

    if not query.strip():
        raise ValueError("Search query cannot be empty.")

    response = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=f"task: search result | query: {query}",
        config=types.EmbedContentConfig(
            output_dimensionality=EMBEDDING_DIMENSIONS
        ),
    )

    if not response.embeddings:
        raise RuntimeError("Gemini returned no embeddings.")

    vector = response.embeddings[0].values

    if len(vector) != EMBEDDING_DIMENSIONS:
        raise RuntimeError("Gemini returned an unexpected vector dimension.")

    return vector


def embed_document_chunks(texts: list[str]) -> list[list[float]]:
    """Generate a separate embedding for each document chunk."""

    if not texts:
        raise ValueError("At least one document chunk is required.")

    if any(not text.strip() for text in texts):
        raise ValueError("Document chunks cannot be empty.")

    # Wrap each text in its own Content object.
    # This tells Gemini to generate a separate embedding for each chunk.
    contents = [
        types.Content(
            parts=[
                types.Part.from_text(
                    text=f"title: none | text: {text}"
                )
            ]
        )
        for text in texts
    ]

    response = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=contents,
        config=types.EmbedContentConfig(
            output_dimensionality=EMBEDDING_DIMENSIONS
        ),
    )

    if not response.embeddings:
        raise RuntimeError("Gemini returned no embeddings.")

    vectors = [
        embedding.values
        for embedding in response.embeddings
    ]

    if len(vectors) != len(texts):
        raise RuntimeError(
            f"Expected {len(texts)} embeddings, "
            f"but received {len(vectors)}."
        )

    if any(len(vector) != EMBEDDING_DIMENSIONS for vector in vectors):
        raise RuntimeError("Gemini returned an unexpected vector dimension.")

    return vectors

