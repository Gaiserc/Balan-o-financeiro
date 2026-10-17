"""Autenticação: usuário/senha fixos (env) -> JWT (HS256) enviado como Bearer."""
from __future__ import annotations

import hmac
import time
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .config import carregar_settings

ALGORITMO = "HS256"
MAX_FALHAS = 5          # tentativas erradas...
JANELA_SEGUNDOS = 600   # ...dentro de 10 min bloqueiam o IP por esse mesmo tempo
ATRASO_FALHA = 0.6      # segundos de espera numa senha errada (dificulta força bruta)

_falhas: dict[str, list[float]] = {}
_bearer = HTTPBearer(auto_error=False)
_nao_autorizado = HTTPException(
    status_code=401, detail="Não autorizado.", headers={"WWW-Authenticate": "Bearer"}
)


class LoginIn(BaseModel):
    usuario: str = Field(max_length=100)
    senha: str = Field(max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expira_em_dias: int


def criar_token(usuario: str) -> str:
    cfg = carregar_settings()
    agora = datetime.now(timezone.utc)
    payload = {"sub": usuario, "iat": agora, "exp": agora + timedelta(days=cfg.token_dias)}
    return jwt.encode(payload, cfg.jwt_secret, algorithm=ALGORITMO)


def exigir_login(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    """Dependência que protege as rotas. Devolve o usuário do token."""
    if cred is None:
        raise _nao_autorizado
    cfg = carregar_settings()
    try:
        payload = jwt.decode(
            cred.credentials, cfg.jwt_secret, algorithms=[ALGORITMO],
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        raise _nao_autorizado
    if not hmac.compare_digest(str(payload["sub"]).encode(), cfg.usuario.encode()):
        raise _nao_autorizado
    return payload["sub"]


def _iguais(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _bloqueado(ip: str) -> int:
    """Segundos restantes de bloqueio (0 = liberado)."""
    agora = time.monotonic()
    recentes = [t for t in _falhas.get(ip, []) if agora - t < JANELA_SEGUNDOS]
    _falhas[ip] = recentes
    if len(recentes) >= MAX_FALHAS:
        return int(JANELA_SEGUNDOS - (agora - recentes[0])) + 1
    return 0


auth_router = APIRouter(prefix="/api/auth", tags=["auth"])


@auth_router.post("/login", response_model=TokenOut)
def login(dados: LoginIn, request: Request):
    ip = request.client.host if request.client else "desconhecido"
    espera = _bloqueado(ip)
    if espera:
        raise HTTPException(
            429, f"Muitas tentativas. Tente de novo em {espera // 60 + 1} min.",
            headers={"Retry-After": str(espera)},
        )
    cfg = carregar_settings()
    # compara as duas credenciais sempre (sem curto-circuito) para não vazar qual errou
    ok_usuario, ok_senha = _iguais(dados.usuario, cfg.usuario), _iguais(dados.senha, cfg.senha)
    if not (ok_usuario and ok_senha):
        _falhas.setdefault(ip, []).append(time.monotonic())
        time.sleep(ATRASO_FALHA)
        raise HTTPException(401, "Usuário ou senha incorretos.")
    _falhas.pop(ip, None)
    return TokenOut(access_token=criar_token(cfg.usuario), expira_em_dias=cfg.token_dias)


@auth_router.get("/me")
def me(usuario: str = Depends(exigir_login)):
    """Usado pelo frontend para saber se o token salvo ainda vale."""
    return {"usuario": usuario}
