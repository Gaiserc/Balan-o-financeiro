"""Configuração via variáveis de ambiente (12-factor).

Em desenvolvimento, as variáveis podem ficar em `backend/.env` (não versionado).
Em produção (Fly.io) vêm de `fly secrets set`.
"""
import os
from dataclasses import dataclass
from pathlib import Path

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _carregar_dotenv() -> None:
    """Leitor mínimo de .env (CHAVE=valor). Variáveis já definidas no ambiente têm prioridade."""
    if not _ENV_FILE.is_file():
        return
    for linha in _ENV_FILE.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        os.environ.setdefault(chave.strip(), valor.strip().strip("'\""))


_carregar_dotenv()


@dataclass(frozen=True)
class Settings:
    usuario: str
    senha: str
    jwt_secret: str
    token_dias: int


def carregar_settings() -> Settings:
    """Lê (e valida) as variáveis. O app se recusa a subir sem senha/segredo — falha fechada."""
    senha = os.getenv("APP_PASSWORD", "")
    segredo = os.getenv("JWT_SECRET", "")
    erros = []
    if len(senha) < 8:
        erros.append("APP_PASSWORD (mínimo 8 caracteres)")
    if len(segredo) < 32:
        erros.append("JWT_SECRET (mínimo 32 caracteres)")
    if erros:
        raise RuntimeError(
            "Configuração de segurança ausente/fraca: " + ", ".join(erros) + ". "
            "Veja backend/.env.example."
        )
    return Settings(
        usuario=os.getenv("APP_USER", "admin"),
        senha=senha,
        jwt_secret=segredo,
        token_dias=int(os.getenv("TOKEN_DIAS", "30")),
    )
