FROM debian:trixie-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        python3-fastapi \
        python3-uvicorn \
        python3-psycopg \
        python3-jwt \
        python3-cryptography \
	python3-redis   \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/rag
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY app/main.py app/auth.py app/
COPY scripts/search_chunks.py scripts/index_chunks.py scripts/

EXPOSE 8000
CMD ["python3", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
