# Imagem de producao: FastAPI serve a API e o frontend (PWA) na mesma porta (8000).
# python:3.13-slim e multi-arch (amd64 + arm64), roda direto no Ubuntu ARM64 da Oracle Cloud.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # banco SQLite (e espelho dos uploads em /app/data/uploads) ficam na pasta persistente /app/data
    BALANCO_DB=/app/data/banco.db

WORKDIR /app

# 1) dependencias primeiro: camada em cache enquanto requirements.txt nao mudar
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

# 2) codigo (muda com frequencia, por isso vem depois)
COPY backend/app backend/app
COPY frontend frontend

# /app/data e montada como volume pelo docker-compose; o mkdir permite rodar a imagem sem volume
RUN mkdir -p /app/data /app/static/uploads

WORKDIR /app/backend
EXPOSE 8000

# --no-access-log: evita gravar nos logs os comprovantes compartilhados (vao na query string)
# --proxy-headers + --forwarded-allow-ips: usa o IP real do cliente (limite de tentativas de login) atras do Caddy
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--proxy-headers", "--forwarded-allow-ips=*"]
