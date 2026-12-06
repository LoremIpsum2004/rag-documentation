import argparse
import json

import psycopg

from index_chunks import MODEL, embed


def main():
    parser = argparse.ArgumentParser(description="Найти фрагменты PromQL по вопросу")
    parser.add_argument("question")
    parser.add_argument("--embed-url", default="http://127.0.0.1:11435/api/embed")
    args = parser.parse_args()

    vector, = embed(args.embed_url, [args.question])

    with psycopg.connect(connect_timeout=5) as conn:
        rows = conn.execute(
            """
            SELECT headings, source_url, embedding <=> %(vector)s::vector AS distance
            FROM public.document_chunks
            WHERE embedding_model = %(model)s
            ORDER BY distance
            LIMIT 6
            """,
            {"vector": json.dumps(vector, allow_nan=False), "model": MODEL},
        ).fetchall()

    for rank, (headings, url, distance) in enumerate(rows, start=1):
        title = " → ".join(headings) or "Вступление"
        print(f"{rank}. {1 - distance:.4f}  {title}")
        print(f"   {url}")


if __name__ == "__main__":
    main()
