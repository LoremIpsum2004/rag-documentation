from contextlib import asynccontextmanager
from urllib.error import URLError

import os

import psycopg
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

from scripts.search_chunks import generate_answer, search, select_sources

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11435").rstrip("/")


@asynccontextmanager
async def lifespan(app: FastAPI):
    with psycopg.connect(connect_timeout=5, autocommit=True) as conn:
        app.state.db = conn
        yield


app = FastAPI(title="Prometheus Documentation Assistant", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/ask")
def ask(body: AskRequest, request: Request):
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be empty.")

    try:
        rows = search(request.app.state.db, question, f"{OLLAMA_URL}/api/embed")
        if not rows:
            raise HTTPException(status_code=404, detail="No fragments found.")

        sources = select_sources(question, rows)
        answer = generate_answer(
            f"{OLLAMA_URL}/api/generate", question, sources, "qwen2.5:7b"
        )
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail="PostgreSQL is unavailable.") from exc
    except (URLError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail="Ollama request failed.") from exc

    return {
        "answer": answer,
        "sources": [
            {
                "number": number,
                "headings": headings,
                "url": url,
                "similarity": 1 - distance,
            }
            for number, (headings, url, _, distance) in enumerate(sources, start=1)
        ],
    }