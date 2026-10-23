# Imagem de produção: FastAPI serve a API e o frontend (PWA) na mesma porta.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080 \
    # o banco vive no volume persistente montado em /data (ver fly.toml)
    BALANCO_DB=/data/banco.db

WORKDIR /app

# 1) dependências primeiro: camada em cache enquanto requirements.txt não mudar
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

# 2) código (muda com frequência, por isso vem depois)
COPY backend/app backend/app
COPY frontend frontend

# /data só existe no volume em produção; o mkdir permite rodar a imagem localmente sem volume
RUN mkdir -p /data /app/static/uploads

WORKDIR /app/backend
EXPOSE 8080

# --no-access-log: evita gravar nos logs os comprovantes compartilhados (vão na query string)
# --proxy-headers: usa o IP real do cliente (limite de tentativas de login) atrás do proxy do Fly
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --no-access-log --proxy-headers --forwarded-allow-ips='*'"]
