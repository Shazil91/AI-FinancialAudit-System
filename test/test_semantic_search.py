
from uuid import UUID

from app.db.session import SessionLocal
from app.service.vector_store import search_document_chunks


ORGANIZATION_ID = UUID(
    "4fefa7b1-af79-4649-848f-ce086ee493da"
)


def main():
    question = "What was the company's net profit after tax in 2025?"

    with SessionLocal() as session:
        results = search_document_chunks(
            session,
            organization_id=ORGANIZATION_ID,
            question=question,
            limit=5,
            include_needs_review=True,
        )

    print("\nQuestion:", question)
    print("\nSearch results:", len(results))

    for result in results:
        print("\n" + "=" * 60)
        print("Similarity score:", result.score)
        print("Chunk index:", result.chunk_index)
        print("Document status:", result.document_status)
        print("Page number:", result.page_number)
        print("\nRetrieved text:\n")
        print(result.content)


if __name__ == "__main__":
    main()
