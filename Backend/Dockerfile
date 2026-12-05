# GANShield IDS backend: FastAPI + XGBoost inference.
FROM python:3.11-slim

# libpcap lets Scapy capture when the container is given NET_RAW + host
# networking (see docker-compose.capture.yml); harmless otherwise.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpcap0.8 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN useradd --system --uid 10001 app \
    && mkdir -p /data \
    && chown -R app /app /data
USER app

ENV DATABASE_URL=sqlite:////data/ganshield.db \
    DEBUG=false \
    PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
