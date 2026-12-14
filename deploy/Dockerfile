FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY knowledge/ ./knowledge/

RUN useradd --create-home --shell /bin/bash botuser \
    && mkdir -p /app/storage /app/knowledge \
    && chown -R botuser:botuser /app

USER botuser

CMD ["python", "-m", "src.main"]
