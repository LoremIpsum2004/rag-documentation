import hashlib
import json
import logging
import os
from contextlib import asynccontextmanager
from urllib.error import URLError

import psycopg
from pydantic import BaseModel
from redis import Redis
from redis.exceptions import RedisError

from scripts.index_chunks import MODEL
from scripts.search_chunks import generate_answer, search, select_sources

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from app.auth import require_access_token

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11435").rstrip("/")
REDIS_URL = os.environ.get("REDIS_URL")
ANSWER_MODEL = "qwen2.5:7b"
CACHE_TTL_SECONDS = 300
CACHE_PREFIX = f"rag:answer:v1:prometheus-v3.13.6:{MODEL}:{ANSWER_MODEL}"

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    with psycopg.connect(connect_timeout=5, autocommit=True) as conn:
        app.state.db = conn
        cache = None
        if REDIS_URL:
            cache = Redis.from_url(
                REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=1,
                socket_timeout=1,
            )
        app.state.cache = cache
        try:
            yield
        finally:
            if cache is not None:
                cache.close()


app = FastAPI(title="Prometheus Documentation Assistant", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/ask", dependencies=[Depends(require_access_token)])
def ask(body: AskRequest, request: Request, response: Response):
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be empty.")

    cache = request.app.state.cache
    digest = hashlib.sha256(question.encode("utf-8")).hexdigest()
    key = f"{CACHE_PREFIX}:{digest}"
    response.headers["X-RAG-Cache"] = "BYPASS"

    if cache is not None:
        try:
            cached = cache.get(key)
            if cached is not None:
                result = json.loads(cached)
                response.headers["X-RAG-Cache"] = "HIT"
                return result
        except (RedisError, json.JSONDecodeError):
            logger.warning("Could not read the answer cache.")

    try:
        rows = search(request.app.state.db, question, f"{OLLAMA_URL}/api/embed")
        if not rows:
            raise HTTPException(status_code=404, detail="No fragments found.")

        sources = select_sources(question, rows)
        answer = generate_answer(
            f"{OLLAMA_URL}/api/generate", question, sources, ANSWER_MODEL
        )
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail="PostgreSQL is unavailable.") from exc
    except (URLError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail="Ollama request failed.") from exc

    result = {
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

    if cache is not None:
        try:
            cache.set(key, json.dumps(result, ensure_ascii=False), ex=CACHE_TTL_SECONDS)
            response.headers["X-RAG-Cache"] = "MISS"
        except RedisError:
            logger.warning("Could not write the answer cache.")

    return result
