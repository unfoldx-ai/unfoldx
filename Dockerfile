FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY cli /app/cli
COPY mcp /app/mcp

RUN pip install --no-cache-dir /app/cli /app/mcp

ENTRYPOINT ["unfoldx-mcp"]
