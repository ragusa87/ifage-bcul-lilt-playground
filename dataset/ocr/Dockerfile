FROM jbarlow83/ocrmypdf-ubuntu:v17.15.1

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates tesseract-ocr-ita \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /usr/local/bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/ocr/.venv \
    UV_PYTHON=/usr/bin/python3 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1
WORKDIR /opt/ocr
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

ENV PATH=/opt/ocr/.venv/bin:$PATH \
    HOME=/tmp \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /repo/dataset/ocr
ENTRYPOINT ["python", "main.py"]
