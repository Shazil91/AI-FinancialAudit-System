from app.db.session import SessionLocal
from app.service.document_qa import answer_document_question


ORGANIZATION_ID = "4fefa7b1-af79-4649-848f-ce086ee493da"


def main():
    question = (
        "What was the company's net profit after tax in 2025?"
    )

    with SessionLocal() as session:
        result = answer_document_question(
            session,
            organization_id=ORGANIZATION_ID,
            question=question,
            limit=5,
            include_needs_review=True,
        )

    print("\nQUESTION:")
    print(question)

    print("\nGEMINI ANSWER:")
    print(result.answer)

    print("\nSOURCES:")

    for source in result.sources:
        print(f"Filename: {source.original_filename}")
        print(f"Page: {source.page_number}")
        print(f"Chunk: {source.chunk_index}")
        print(f"Similarity: {source.score:.4f}")
        print("-" * 50)


if __name__ == "__main__":
    main()