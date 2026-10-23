"""Configurações do usuário (Singleton UserSettings): Estética Steam, Upload de Avatar/GIF e Regras do Cartão."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

from . import schemas
from .auth import exigir_login
from .credit_card import obter_ou_criar_cartao_padrao
from .database import DB_PATH, get_db
from .models import CreditCard, UserSettings
from .schemas import reais_para_centavos

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
STATIC_DIR = PROJECT_ROOT / "static"
UPLOADS_DIR = STATIC_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Se o banco estiver em um volume persistente (ex: /data no Fly.io), mantém espelho em /data/uploads
PERSISTENT_UPLOADS_DIR = DB_PATH.parent / "uploads"
PERSISTENT_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB para suportar GIFs animados
EXTENSOES_PERMITIDAS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif"}
_RE_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

settings_router = APIRouter(
    prefix="/api/v1/settings",
    tags=["Configurações (Steam UI & Finanças)"],
    dependencies=[Depends(exigir_login)],
)

public_settings_router = APIRouter(
    prefix="/api/v1/settings",
    tags=["Tema Público"],
)


def sincronizar_uploads_persistentes() -> None:
    """Restaura uploads salvos no volume persistente (/data/uploads) para static/uploads ao iniciar."""
    if PERSISTENT_UPLOADS_DIR.resolve() == UPLOADS_DIR.resolve():
        return
    for arq in PERSISTENT_UPLOADS_DIR.glob("*"):
        if arq.is_file():
            destino = UPLOADS_DIR / arq.name
            if not destino.exists():
                shutil.copy2(arq, destino)


def obter_ou_criar_settings(db: Session) -> tuple[UserSettings, CreditCard]:
    """Garante o registro Singleton (id=1) em user_settings e sincroniza com o cartão principal."""
    cartao = obter_ou_criar_cartao_padrao(db)
    cfg = db.get(UserSettings, 1)
    if cfg is None:
        cfg = UserSettings(
            id=1,
            nome_exibicao="Erick",
            titulo_perfil="Nível 42 · Mestre das Finanças",
            avatar_url="/icon.svg",
            background_gif_url="",
            button_color="#10b981",
            cartao_dia_fechamento=cartao.dia_fechamento,
            cartao_dia_vencimento=cartao.dia_vencimento,
            cartao_fatura_fechada_manualmente=False,
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg, cartao


def _settings_out(cfg: UserSettings, cartao: CreditCard) -> schemas.UserSettingsOut:
    return schemas.UserSettingsOut(
        id=1,
        nome_exibicao=cfg.nome_exibicao or "Erick",
        titulo_perfil=cfg.titulo_perfil or "Nível 42 · Controle Financeiro",
        avatar_url=cfg.avatar_url or "/icon.svg",
        background_gif_url=cfg.background_gif_url or "",
        button_color=cfg.button_color or "#10b981",
        cartao_dia_fechamento=cfg.cartao_dia_fechamento or cartao.dia_fechamento,
        cartao_dia_vencimento=cfg.cartao_dia_vencimento or cartao.dia_vencimento,
        cartao_limite_total=cartao.limite_total,
        cartao_fatura_fechada_manualmente=bool(cfg.cartao_fatura_fechada_manualmente),
    )


async def _salvar_upload_fisico(upload: UploadFile, prefixo: str) -> str:
    nome_orig = (upload.filename or "").strip()
    ext = Path(nome_orig).suffix.lower()
    if ext not in EXTENSOES_PERMITIDAS:
        raise HTTPException(
            422,
            f"Formato '{ext or 'desconhecido'}' não suportado. Use PNG, JPG, GIF, WEBP ou SVG.",
        )
    conteudo = await upload.read(MAX_UPLOAD_BYTES + 1)
    if not conteudo:
        raise HTTPException(422, "O arquivo enviado está vazio.")
    if len(conteudo) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Arquivo muito grande (máximo 10 MB).")

    digest = hashlib.sha1(conteudo).hexdigest()[:12]
    nome_final = f"{prefixo}_{int(time.time())}_{digest}{ext}"
    caminho_static = UPLOADS_DIR / nome_final
    caminho_static.write_bytes(conteudo)

    if PERSISTENT_UPLOADS_DIR.resolve() != UPLOADS_DIR.resolve():
        (PERSISTENT_UPLOADS_DIR / nome_final).write_bytes(conteudo)

    return f"/static/uploads/{nome_final}"


@public_settings_router.get("/theme")
def get_public_theme(db: Session = Depends(get_db)):
    """Retorna as variáveis visuais do tema (avatar, fundo GIF e cor dos botões) para o layout."""
    cfg, _ = obter_ou_criar_settings(db)
    return {
        "nome_exibicao": cfg.nome_exibicao or "Erick",
        "titulo_perfil": cfg.titulo_perfil or "Nível 42 · Controle Financeiro",
        "avatar_url": cfg.avatar_url or "/icon.svg",
        "background_gif_url": cfg.background_gif_url or "",
        "button_color": cfg.button_color or "#10b981",
    }


@settings_router.get("", response_model=schemas.UserSettingsOut)
def get_settings(db: Session = Depends(get_db)):
    """Retorna todas as configurações visuais e financeiras do Singleton UserSettings."""
    cfg, cartao = obter_ou_criar_settings(db)
    return _settings_out(cfg, cartao)


@settings_router.post("/upload")
async def upload_settings_media(
    request: Request,
    tipo: str = Form("avatar"),
    button_color: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    arquivo: Optional[UploadFile] = File(None),
    avatar: Optional[UploadFile] = File(None),
    avatar_file: Optional[UploadFile] = File(None),
    background_gif: Optional[UploadFile] = File(None),
    background_file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    """Recebe UploadFile (foto de perfil e/ou GIF de fundo), salva em static/uploads e atualiza o banco."""
    cfg, cartao = obter_ou_criar_settings(db)
    atualizados: list[str] = []

    arq_avatar = avatar or avatar_file
    arq_bg = background_gif or background_file

    # Caso 1: campos específicos `avatar`/`avatar_file` e/ou `background_gif`/`background_file` enviados pelo formulário
    if arq_avatar is not None and (arq_avatar.filename or "").strip():
        cfg.avatar_url = await _salvar_upload_fisico(arq_avatar, "avatar")
        atualizados.append("Foto de perfil")

    if arq_bg is not None and (arq_bg.filename or "").strip():
        cfg.background_gif_url = await _salvar_upload_fisico(arq_bg, "bg")
        atualizados.append("GIF de fundo")

    if button_color is not None and button_color.strip():
        cor = button_color.strip()
        if _RE_HEX_COLOR.match(cor):
            cfg.button_color = cor
            atualizados.append("Cor dos botões")

    # Caso 2: campo genérico `file` ou `arquivo` + parâmetro `tipo`
    generico = file or arquivo
    if generico is not None and (generico.filename or "").strip() and not atualizados:
        tipo_norm = tipo.strip().lower()
        if tipo_norm in ("background", "background_gif", "gif", "fundo", "bg"):
            cfg.background_gif_url = await _salvar_upload_fisico(generico, "bg")
            atualizados.append("GIF de fundo")
        else:
            cfg.avatar_url = await _salvar_upload_fisico(generico, "avatar")
            atualizados.append("Foto de perfil")

    if not atualizados:
        raise HTTPException(422, "Selecione uma imagem ou GIF antes de enviar.")

    db.commit()
    db.refresh(cfg)
    saida = _settings_out(cfg, cartao)

    if "HX-Request" in request.headers:
        triggers = {
            "showToast": {
                "message": f"{' e '.join(atualizados)} atualizado(s) com sucesso!",
                "type": "success",
            },
            "settingsUpdated": saida.model_dump(),
        }
        html_preview = f"""
        <div id="settings-upload-feedback" class="text-xs text-emerald-400 font-semibold mt-2">
          ✓ {' e '.join(atualizados)} aplicado(s) ao perfil!
        </div>
        """
        return HTMLResponse(
            content=html_preview,
            status_code=200,
            headers={"HX-Trigger": json.dumps(triggers)},
        )

    return saida


def _parse_bool(val: object) -> bool:
    if isinstance(val, bool):
        return val
    s = str(val or "").strip().lower()
    return s in ("1", "true", "on", "yes", "sim")


@settings_router.post("/update")
async def update_settings(
    request: Request,
    db: Session = Depends(get_db),
):
    """Atualiza textos, cores e regras financeiras do Cartão (via Form HTMX ou JSON)."""
    cfg, cartao = obter_ou_criar_settings(db)
    content_type = request.headers.get("content-type", "")

    if "application/json" in content_type:
        dados = await request.json()
        tem_campo_manual_fechada = "cartao_fatura_fechada_manualmente" in dados
    else:
        form = await request.form()
        dados = dict(form)
        # Se veio da aba de cartão (`aba == 'cartao'`), o checkbox desmarcado não vem no form
        tem_campo_manual_fechada = (
            "cartao_fatura_fechada_manualmente" in dados
            or dados.get("aba") == "cartao"
        )

    if "nome_exibicao" in dados and dados["nome_exibicao"] is not None:
        nome = str(dados["nome_exibicao"]).strip()
        if nome:
            cfg.nome_exibicao = nome[:60]

    if "titulo_perfil" in dados and dados["titulo_perfil"] is not None:
        titulo = str(dados["titulo_perfil"]).strip()
        if titulo:
            cfg.titulo_perfil = titulo[:80]

    if "avatar_url" in dados and dados["avatar_url"] is not None:
        url_av = str(dados["avatar_url"]).strip()
        if url_av:
            cfg.avatar_url = url_av[:300]

    if "background_gif_url" in dados and dados["background_gif_url"] is not None:
        cfg.background_gif_url = str(dados["background_gif_url"]).strip()[:300]

    if "button_color" in dados and dados["button_color"] is not None:
        cor = str(dados["button_color"]).strip()
        if not _RE_HEX_COLOR.match(cor):
            raise HTTPException(422, "Cor inválida. Use um código HEX como #10b981.")
        cfg.button_color = cor

    if "cartao_dia_fechamento" in dados and str(dados["cartao_dia_fechamento"]).strip():
        try:
            dia_f = int(dados["cartao_dia_fechamento"])
        except ValueError as exc:
            raise HTTPException(422, "Dia de fechamento inválido.") from exc
        if not (1 <= dia_f <= 31):
            raise HTTPException(422, "O dia de fechamento deve estar entre 1 e 31.")
        cfg.cartao_dia_fechamento = dia_f
        cartao.dia_fechamento = dia_f

    if "cartao_dia_vencimento" in dados and str(dados["cartao_dia_vencimento"]).strip():
        try:
            dia_v = int(dados["cartao_dia_vencimento"])
        except ValueError as exc:
            raise HTTPException(422, "Dia de vencimento inválido.") from exc
        if not (1 <= dia_v <= 31):
            raise HTTPException(422, "O dia de vencimento deve estar entre 1 e 31.")
        cfg.cartao_dia_vencimento = dia_v
        cartao.dia_vencimento = dia_v

    if "cartao_limite_total" in dados and str(dados["cartao_limite_total"]).strip():
        s_lim = str(dados["cartao_limite_total"]).strip().replace("R$", "").replace(" ", "")
        if "," in s_lim:
            s_lim = s_lim.replace(".", "").replace(",", ".")
        try:
            lim_float = float(s_lim)
        except ValueError as exc:
            raise HTTPException(422, "Limite do cartão inválido.") from exc
        if lim_float <= 0:
            raise HTTPException(422, "O limite do cartão deve ser maior que zero.")
        cartao.limite_total_centavos = reais_para_centavos(lim_float)

    if tem_campo_manual_fechada:
        cfg.cartao_fatura_fechada_manualmente = _parse_bool(
            dados.get("cartao_fatura_fechada_manualmente", False)
        )

    db.commit()
    db.refresh(cfg)
    db.refresh(cartao)
    saida = _settings_out(cfg, cartao)

    if "HX-Request" in request.headers:
        triggers = {
            "showToast": {
                "message": "Configurações salvas e aplicadas com sucesso!",
                "type": "success",
            },
            "settingsUpdated": saida.model_dump(),
        }
        return HTMLResponse(
            content='<span class="text-xs text-emerald-400 font-semibold">✓ Configurações salvas!</span>',
            status_code=200,
            headers={"HX-Trigger": json.dumps(triggers)},
        )

    return JSONResponse(content=saida.model_dump(), status_code=200)
