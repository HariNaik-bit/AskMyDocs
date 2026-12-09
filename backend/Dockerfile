FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/model-cache OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
    TOKENIZERS_PARALLELISM=false PORT=8000
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates libgomp1 tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 askmydocs && useradd -u 10001 -g 10001 -m askmydocs \
    && mkdir -p /data/pdf /data/faiss /opt/model-cache \
    && chown -R 10001:10001 /data /opt/model-cache
COPY requirements.txt .
COPY requirements-bootstrap.txt .
RUN python -m pip install --upgrade -r requirements-bootstrap.txt \
    && python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.15.0+cpu' \
    && pip install -r requirements.txt && pip check
USER 10001:10001
ARG MODEL_REVISION=1110a243fdf4706b3f48f1d95db1a4f5529b4d41
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2', revision='${MODEL_REVISION}', device='cpu')"
ENV HF_HUB_OFFLINE=1 EMBEDDING_REVISION=${MODEL_REVISION} PDF_STORAGE_PATH=/data/pdf FAISS_STORAGE_PATH=/data/faiss
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .
COPY --chmod=755 docker-entrypoint.sh .
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=8s --start-period=45s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+os.getenv('CONTAINER_HEALTH_PATH','/ready'), timeout=6)"
ENTRYPOINT ["./docker-entrypoint.sh"]
