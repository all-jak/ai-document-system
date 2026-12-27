# syntax=docker/dockerfile:1

# One image for the API, the workers, the scheduler and the command line tool.

FROM python:3.15-slim-trixie AS builder
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1 \
    UV_PYTHON_DOWNLOADS=0 \
    DOCINTEL_MODEL_DIR=/models
WORKDIR /app

# Packages change less often than the code, so they have a layer of their own.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project --extra s3

COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable --extra s3

# With the models inside, a new worker is ready at once and needs nothing from the internet.
RUN .venv/bin/docintel fetch-models


FROM python:3.15-slim-trixie
RUN useradd --uid 10001 --create-home docintel \
    && install --directory --owner docintel --group docintel /data/files
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /models /models
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 \
    OPENBLAS_NUM_THREADS=1 \
    DOCINTEL_LOG_JSON=true \
    DOCINTEL_MODEL_DIR=/models \
    DOCINTEL_STORAGE_DIR=/data/files
USER 10001
WORKDIR /home/docintel
EXPOSE 8000

# Unused connections are kept longer than any proxy in front does. If the API were the first
# to hang up, a request could arrive at that very moment and fail.
CMD ["uvicorn", "--factory", "docintel.api.app:serve", "--host", "0.0.0.0", "--port", "8000", \
     "--no-access-log", "--proxy-headers", "--timeout-keep-alive", "620", \
     "--timeout-graceful-shutdown", "20"]
