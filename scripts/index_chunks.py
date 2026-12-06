import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen

import psycopg

MODEL = "bge-m3:latest"
BATCH_SIZE = 16

UPSERT = """
INSERT INTO public.document_chunks (
    source_url, source_file, source_version, headings,
    content, embedding_model, embedding
)
VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
ON CONFLICT (source_url, embedding_model) DO UPDATE SET
    source_file = EXCLUDED.source_file,
    source_version = EXCLUDED.source_version,
    headings = EXCLUDED.headings,
    content = EXCLUDED.content,
    embedding = EXCLUDED.embedding
"""


def embed(url, texts):
    request = Request(
        url,
        data=json.dumps({"model": MODEL, "input": texts}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=120) as response:
        vectors = json.load(response)["embeddings"]

    if len(vectors) != len(texts) or any(len(vector) != 1024 for vector in vectors):
        raise RuntimeError("Ollama вернула неожиданное число или размерность векторов")
    return vectors


def main():
    parser = argparse.ArgumentParser(description="Загрузить фрагменты JSONL в PostgreSQL")
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--embed-url", default="http://127.0.0.1:11435/api/embed")
    args = parser.parse_args()

    chunks = []
    for path in args.files:
        with path.open(encoding="utf-8") as file:
            chunks.extend(json.loads(line) for line in file if line.strip())
    if not chunks:
        parser.error("Во входных файлах нет фрагментов")

    rows = []
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start:start + BATCH_SIZE]
        texts = [
            "\n".join(filter(None, (" → ".join(chunk["headings"]), chunk["text"])))
            for chunk in batch
        ]
        for chunk, vector in zip(batch, embed(args.embed_url, texts), strict=True):
            rows.append((
                chunk["url"], chunk["file"], chunk["version"], chunk["headings"],
                chunk["text"], MODEL, json.dumps(vector, allow_nan=False),
            ))

    with psycopg.connect(connect_timeout=5) as conn:
        with conn.cursor() as cursor:
            cursor.executemany(UPSERT, rows)

    print(f"Сохранено фрагментов: {len(rows)}")


if __name__ == "__main__":
    main()
