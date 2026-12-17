"""Ponto de entrada: `uvicorn app.main:app` (dentro da pasta backend)."""
import html
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import models  # noqa: F401  (registra as tabelas no metadata)
from .auth import auth_router
from .categorizacao import semear
from .config import carregar_settings
from .credit_card import credit_card_router
from .database import Base, SessionLocal, engine, migrar_esquema
from .recorrencias import processar_recorrencias
from .routes import router
from .settings import (
    STATIC_DIR,
    obter_ou_criar_settings,
    public_settings_router,
    settings_router,
    sincronizar_uploads_persistentes,
)
from .stats import stats_router
from .xp import (
    garantir_gatilhos,
    resumo_para_cabecalho,
    sincronizar_xp,
    verificar_integridade,
    xp_router,
)

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"
STATIC_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    carregar_settings()  # aborta a subida se faltar senha/segredo
    Base.metadata.create_all(engine)
    migrar_esquema()
    garantir_gatilhos()  # histórico de XP imutável (UPDATE/DELETE abortam)
    sincronizar_uploads_persistentes()
    with SessionLocal() as db:
        semear(db)
        processar_recorrencias(db)
        sincronizar_xp(db)          # concede XP retroativo na 1ª vez; idempotente depois
        verificar_integridade(db)   # confere a cadeia de hash e reconstrói perfil/níveis se preciso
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


def _xp_apos_escrita() -> str | None:
    with SessionLocal() as db:
        resumo = resumo_para_cabecalho(db, sincronizar_xp(db))
    # ensure_ascii: o valor do header precisa ser ASCII/latin-1
    return json.dumps(resumo, separators=(",", ":"), ensure_ascii=True) if resumo else None


@app.middleware("http")
async def _conceder_xp(request: Request, call_next):
    """Após qualquer escrita bem-sucedida na API, concede o XP pendente e avisa o frontend (header X-XP)."""
    response = await call_next(request)
    caminho = request.url.path
    if (
        request.method in ("POST", "PUT", "PATCH", "DELETE")
        and caminho.startswith("/api/")
        and not caminho.startswith(("/api/v1/xp", "/api/auth"))
        and 200 <= response.status_code < 300
    ):
        try:
            cabecalho = await run_in_threadpool(_xp_apos_escrita)
            if cabecalho:
                response.headers["X-XP"] = cabecalho
        except Exception:  # noqa: BLE001  (XP nunca pode derrubar uma requisição)
            logging.getLogger("balanco.xp").exception("Falha ao conceder XP após a requisição")
    return response


@app.get("/healthz", include_in_schema=False)
def healthz():
    """Health check público (Fly.io). Não expõe dados."""
    return {"ok": True}


def _render_pagina_com_settings(nome_arquivo: str) -> HTMLResponse:
    """Injeta as variáveis do Singleton UserSettings nas páginas HTML (Estética Steam)."""
    caminho = FRONTEND_DIR / nome_arquivo
    conteudo = caminho.read_text(encoding="utf-8")
    with SessionLocal() as db:
        cfg, cartao = obter_ou_criar_settings(db)
        mapa = {
            "{{ settings.avatar_url }}": html.escape(cfg.avatar_url or "/icon.svg", quote=True),
            "{{ settings.background_gif_url }}": html.escape(cfg.background_gif_url or "", quote=True),
            "{{ settings.button_color }}": html.escape(cfg.button_color or "#10b981", quote=True),
            "{{ settings.nome_exibicao }}": html.escape(cfg.nome_exibicao or "Erick", quote=True),
            "{{ settings.titulo_perfil }}": html.escape(
                cfg.titulo_perfil or "Nível 42 · Controle Financeiro", quote=True
            ),
            "{{ settings.cartao_dia_fechamento }}": str(cfg.cartao_dia_fechamento or cartao.dia_fechamento),
            "{{ settings.cartao_dia_vencimento }}": str(cfg.cartao_dia_vencimento or cartao.dia_vencimento),
            "{{ settings.cartao_limite_total }}": f"{cartao.limite_total:.2f}",
            "{{ settings.cartao_fatura_fechada_manualmente }}": (
                "true" if cfg.cartao_fatura_fechada_manualmente else "false"
            ),
        }
    for chave, valor in mapa.items():
        conteudo = conteudo.replace(chave, valor)
    return HTMLResponse(content=conteudo)


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def pagina_inicial():
    return _render_pagina_com_settings("index.html")


@app.get("/settings.html", include_in_schema=False)
def pagina_settings():
    return _render_pagina_com_settings("settings.html")


@app.get("/credit_card.html", include_in_schema=False)
def pagina_cartao():
    return _render_pagina_com_settings("credit_card.html")


@app.get("/stats.html", include_in_schema=False)
def pagina_stats():
    return _render_pagina_com_settings("stats.html")


app.include_router(auth_router)
app.include_router(public_settings_router)
app.include_router(settings_router)
app.include_router(stats_router)
app.include_router(xp_router)
app.include_router(credit_card_router)
app.include_router(router)

# Rota /static apontando para a pasta local static (uploads de avatar e GIF de fundo)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
# Frontend (PWA) servido na raiz — precisa vir depois das rotas /api e /static
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
