"""Ponto de entrada: `uvicorn app.main:app` (dentro da pasta backend)."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from . import models  # noqa: F401  (registra as tabelas no metadata)
from .auth import auth_router
from .categorizacao import semear
from .config import carregar_settings
from .credit_card import credit_card_router
from .database import Base, SessionLocal, engine, migrar_esquema
from .recorrencias import processar_recorrencias
from .routes import router
from .stats import stats_router

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI):
    carregar_settings()  # aborta a subida se faltar senha/segredo
    Base.metadata.create_all(engine)
    migrar_esquema()
    with SessionLocal() as db:
        semear(db)
        processar_recorrencias(db)
    yield


# /docs e /openapi.json só com BALANCO_DOCS=1 (desligados por padrão)
_docs = os.getenv("BALANCO_DOCS", "0") == "1"
app = FastAPI(
    title="Balanço Pessoal", lifespan=lifespan,
    docs_url="/docs" if _docs else None, redoc_url=None, openapi_url="/openapi.json" if _docs else None,
)


@app.middleware("http")
async def _desativar_cache_estatico(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".html", ".js", ".json")):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@app.get("/healthz", include_in_schema=False)
def healthz():
    """Health check público (Fly.io). Não expõe dados."""
    return {"ok": True}


app.include_router(auth_router)
app.include_router(stats_router)
app.include_router(credit_card_router)
app.include_router(router)
# Frontend (PWA) servido na raiz — precisa vir depois das rotas /api
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
