"""Conexão com o SQLite e utilitários de sessão."""
import os
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("BALANCO_DB", BASE_DIR / "data" / "banco.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def _configurar_sqlite(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA journal_mode=WAL")    # leituras não bloqueiam escrita; resiste a quedas
    cur.execute("PRAGMA synchronous=NORMAL")  # seguro com WAL
    cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def migrar_esquema() -> None:
    """Adiciona colunas novas em bancos SQLite já existentes sem perder dados."""
    with engine.begin() as conn:
        colunas = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(transacoes)")).fetchall()
        }
        if "metodo_pagamento" not in colunas:
            conn.execute(
                text(
                    "ALTER TABLE transacoes ADD COLUMN metodo_pagamento VARCHAR(40) DEFAULT 'Pix/Débito'"
                )
            )
        if "credit_card_id" not in colunas:
            conn.execute(
                text(
                    "ALTER TABLE transacoes ADD COLUMN credit_card_id INTEGER REFERENCES cartoes_credito(id) ON DELETE SET NULL"
                )
            )
        if "fatura_paga" not in colunas:
            conn.execute(
                text(
                    "ALTER TABLE transacoes ADD COLUMN fatura_paga BOOLEAN NOT NULL DEFAULT 0"
                )
            )
        if "parcela_atual" not in colunas:
            conn.execute(text("ALTER TABLE transacoes ADD COLUMN parcela_atual INTEGER"))
        if "total_parcelas" not in colunas:
            conn.execute(text("ALTER TABLE transacoes ADD COLUMN total_parcelas INTEGER"))
        if "grupo_parcelamento" not in colunas:
            conn.execute(
                text("ALTER TABLE transacoes ADD COLUMN grupo_parcelamento VARCHAR(36)")
            )
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_transacoes_grupo_parcelamento ON transacoes (grupo_parcelamento)"
                )
            )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
