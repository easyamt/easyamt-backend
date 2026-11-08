FROM python:3.13.9-slim AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
FROM python:3.13.9-slim
COPY --from=builder /install /usr/local
RUN useradd --create-home appuser
WORKDIR /app
COPY app ./app
USER appuser
# Cloud Run injects PORT. Keep a local default and a single MVP worker.
ENV PORT=8080
HEALTHCHECK CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8080')+'/healthz')"
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
