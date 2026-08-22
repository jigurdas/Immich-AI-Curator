FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY pyproject.toml requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app

RUN addgroup --system --gid 10001 curator \
    && adduser --system --uid 10001 --ingroup curator curator \
    && mkdir -p /app/data \
    && chown -R curator:curator /app

USER curator

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "immich_ai_curator.main:app", "--host", "0.0.0.0", "--port", "8000"]
