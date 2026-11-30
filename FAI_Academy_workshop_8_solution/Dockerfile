# Latentia Civic Assistant for linux/arm64 (the DGX Spark).
# Build: docker buildx build --platform linux/arm64 -t latentia-assistant --load .
#
# The image holds the app, its locked dependencies, the verified OCR models
# and the tokenizer file: no PDF, no index, no .env, no key or token.
# Generation and embeddings are external (vLLM), set at run time; documents,
# index and event log live in DATA_DIR, a folder mounted at /data.
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.12.21 /uv /bin/uv

# OpenCV (used by RapidOCR and the scanned-table reader) needs these libraries.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

# Dependencies first, exactly as in the lockfile, so code changes reuse this layer.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:$PATH" \
    DATA_DIR=/data \
    QDRANT_PATH=/data/qdrant \
    TIKTOKEN_CACHE_DIR=/app/tiktoken

# OCR models checked against their SHA-256 (workshop 5 method) and the
# cl100k_base tokenizer saved now, so nothing is downloaded at run time.
RUN python -c "from municipal_assistant.documents.ocr import verify_models; verify_models()" \
    && python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

EXPOSE 8000
CMD ["municipal-assistant", "--host", "0.0.0.0", "--port", "8000"]
