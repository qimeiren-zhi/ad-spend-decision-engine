FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

# Run as non-root user
RUN useradd -m -u 1000 user
WORKDIR /app

COPY --chown=user:user pyproject.toml ./
COPY --chown=user:user src ./src
COPY --chown=user:user data ./data

RUN pip install --upgrade pip && pip install -e . && chown -R user:user /app

USER user

EXPOSE 8000

CMD ["sh", "-c", "uvicorn src.api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
