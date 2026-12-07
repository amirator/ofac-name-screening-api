# OFAC SDN name-screening API. Build:  docker build -t ofac-screening .
# Run:   docker run -p 8000:8000 -e SCREEN_API_KEYS=change-me ofac-screening
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src \
    SCREEN_DATA_DIR=/app/data/raw \
    SCREEN_THRESHOLDS_PATH=/app/reports/thresholds.json \
    SCREEN_AUDIT_LOG=/app/logs/audit.jsonl

WORKDIR /app
COPY requirements-service.txt .
RUN pip install --no-cache-dir -r requirements-service.txt

COPY src/ src/
COPY data/raw/ data/raw/
COPY reports/thresholds.json reports/thresholds.json

RUN useradd --create-home --uid 10001 app && mkdir -p /app/logs && chown -R app /app/logs
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if b'\"ok\"' in urllib.request.urlopen('http://127.0.0.1:8000/health').read() else 1)"

CMD ["uvicorn", "screening.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
