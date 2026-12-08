# Build context is the repository root so both ./shared and ./simulator can be installed.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY shared ./shared
COPY simulator ./simulator

RUN pip install ./shared ./simulator \
    && useradd --create-home --uid 10001 app

USER app

CMD ["simulator"]
