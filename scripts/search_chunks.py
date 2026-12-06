import argparse
import json
import re
from urllib.request import Request, urlopen

import psycopg

if __package__:
    from .index_chunks import MODEL, embed
else:
    from index_chunks import MODEL, embed


def search(conn, question, embed_url):
    vector, = embed(embed_url, [question])
    return conn.execute(
        """
        SELECT headings, source_url, content,
               embedding <=> %(vector)s::vector AS distance
        FROM public.document_chunks
        WHERE embedding_model = %(model)s
        ORDER BY distance
        LIMIT 6
        """,
        {"vector": json.dumps(vector, allow_nan=False), "model": MODEL},
    ).fetchall()


def select_sources(question, rows):
    names = {
        name.casefold() + "()"
        for name in re.findall(r"\b([a-zA-Z_][a-zA-Z_0-9]*)\s*\(\s*\)", question)
    }
    if not names:
        return rows

    matches = [
        row
        for row in rows
        if row[0] and row[0][-1].strip("`").casefold() in names
    ]
    found = {row[0][-1].strip("`").casefold() for row in matches}
    return matches if names <= found else rows


def generate_answer(url, question, sources, model):
    context = "\n\n".join(
        f"[{number}] {' → '.join(headings) or 'Вступление'}\n{content}"
        for number, (headings, _, content, _) in enumerate(sources, start=1)
    )
    request = Request(
        url,
        data=json.dumps({
            "model": model,
            "system": (
                "Ответь по-русски в 2–4 коротких пунктах. "
                "Используй только факты, прямо указанные в предоставленных фрагментах. "
                "Если вопрос сравнивает две функции, опиши принцип расчёта каждой "
                "и когда её следует применять, если это указано в источниках. "
                "В конце каждого пункта поставь номер подтверждающего фрагмента: [1], [2] и т. д. "
                "Если фрагменты не подтверждают утверждение, опусти его. "
                "Если материала недостаточно для ответа, скажи об этом."
            ),
            "prompt": f"Вопрос: {question}\n\nФрагменты документации:\n{context}",
            "stream": False,
            "options": {"temperature": 0.1},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=120) as response:
        return json.load(response)["response"].strip()


def main():
    parser = argparse.ArgumentParser(description="Поиск и ответы по документации PromQL")
    parser.add_argument("question")
    parser.add_argument("--answer", action="store_true")
    parser.add_argument("--answer-model", default="qwen2.5:7b")
    parser.add_argument("--embed-url", default="http://127.0.0.1:11435/api/embed")
    parser.add_argument("--generate-url", default="http://127.0.0.1:11435/api/generate")
    args = parser.parse_args()

    with psycopg.connect(connect_timeout=5) as conn:
        rows = search(conn, args.question, args.embed_url)

    if not rows:
        raise SystemExit("В базе нет фрагментов для этой модели эмбеддингов.")

    if args.answer:
        rows = select_sources(args.question, rows)
        print(generate_answer(args.generate_url, args.question, rows, args.answer_model))
        print("\nНайденные источники:")

    for number, (headings, url, _, distance) in enumerate(rows, start=1):
        title = " → ".join(headings) or "Вступление"
        print(f"[{number}] {1 - distance:.4f}  {title}")
        print(f"    {url}")


if __name__ == "__main__":
    main()
