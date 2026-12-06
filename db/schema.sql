CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS document_chunks (
    source_url      text NOT NULL,
    source_file     text NOT NULL,
    source_version  text NOT NULL,
    headings        text[] NOT NULL,
    content         text NOT NULL,
    embedding_model text NOT NULL,
    embedding       vector(1024) NOT NULL,
    PRIMARY KEY (source_url, embedding_model)
);
