"""Modelo de dados (SQLAlchemy 2.0) e esquema do SQLite.

Valores monetários são guardados em CENTAVOS (inteiro) para evitar erros de
ponto flutuante. A propriedade `valor` expõe o valor em reais.

Tabelas:
    categorias    -> categorias simples + palavras-chave p/ classificação automática
    transacoes    -> entradas e saídas (manuais, texto colado, extrato, recorrência)
    recorrencias  -> contas fixas que geram uma transação todo mês
    contas        -> saldo inicial das contas (base do "O que tenho")
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

ENTRADA = "entrada"
SAIDA = "saida"


_ultimo_criado_us = 0


def _agora_unico_utc() -> datetime:
    """Timestamp UTC sem tzinfo com microssegundo estritamente único (nunca é 0)."""
    global _ultimo_criado_us
    dt = datetime.now(timezone.utc).replace(tzinfo=None)
    us_total = int(dt.timestamp() * 1_000_000)
    if us_total <= _ultimo_criado_us:
        us_total = _ultimo_criado_us + 1
        dt = datetime.fromtimestamp(us_total / 1_000_000, tz=timezone.utc).replace(tzinfo=None)
    if dt.microsecond == 0:
        us_total += 1
        dt = dt.replace(microsecond=1)
    _ultimo_criado_us = us_total
    return dt


class Categoria(Base):
    __tablename__ = "categorias"
    __table_args__ = (
        UniqueConstraint("nome", "tipo", name="uq_categoria_nome_tipo"),
        CheckConstraint("tipo IN ('entrada','saida')", name="ck_categoria_tipo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(40))
    tipo: Mapped[str] = mapped_column(String(10))
    cor: Mapped[str] = mapped_column(String(9), default="#64748b")
    # palavras-chave separadas por vírgula, sem acento, minúsculas ("ifood,mercado")
    palavras_chave: Mapped[str] = mapped_column(Text, default="")


class CreditCard(Base):
    """Cartão de Crédito (entidade protagonista com controle de ciclo de fatura e limite)."""

    __tablename__ = "cartoes_credito"
    __table_args__ = (
        CheckConstraint("limite_total_centavos > 0", name="ck_cartao_limite"),
        CheckConstraint("dia_fechamento BETWEEN 1 AND 31", name="ck_cartao_fechamento"),
        CheckConstraint("dia_vencimento BETWEEN 1 AND 31", name="ck_cartao_vencimento"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(80), default="Cartão Principal")
    limite_total_centavos: Mapped[int] = mapped_column(Integer, default=500_000)  # R$ 5.000,00
    dia_fechamento: Mapped[int] = mapped_column(Integer, default=25)
    dia_vencimento: Mapped[int] = mapped_column(Integer, default=5)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime, default=_agora_unico_utc, server_default=func.now()
    )

    @property
    def limite_total(self) -> float:
        return self.limite_total_centavos / 100


class Transacao(Base):
    __tablename__ = "transacoes"
    __table_args__ = (
        CheckConstraint("tipo IN ('entrada','saida')", name="ck_transacao_tipo"),
        CheckConstraint("valor_centavos > 0", name="ck_transacao_valor"),
        UniqueConstraint("recorrencia_id", "data", name="uq_transacao_recorrencia_data"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(10), index=True)
    valor_centavos: Mapped[int] = mapped_column(Integer)
    nome: Mapped[str] = mapped_column(String(120), default="")
    categoria_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("categorias.id", ondelete="SET NULL"), nullable=True
    )
    data: Mapped[date] = mapped_column(Date, index=True)
    # manual | texto | importacao | recorrencia
    origem: Mapped[str] = mapped_column(String(15), default="manual")
    # Pix/Débito | Cartão de Crédito | Dinheiro | Outros
    metodo_pagamento: Mapped[Optional[str]] = mapped_column(
        String(40), default="Pix/Débito", server_default="Pix/Débito", nullable=True
    )
    # evita duplicar o mesmo texto/linha de extrato importado duas vezes
    hash_externo: Mapped[Optional[str]] = mapped_column(String(40), unique=True, nullable=True)
    recorrencia_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("recorrencias.id", ondelete="SET NULL"), nullable=True
    )
    credit_card_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cartoes_credito.id", ondelete="SET NULL"), nullable=True, index=True
    )
    fatura_paga: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    parcela_atual: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_parcelas: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    grupo_parcelamento: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True, index=True
    )
    criado_em: Mapped[datetime] = mapped_column(
        DateTime, default=_agora_unico_utc, server_default=func.now()
    )

    categoria: Mapped[Optional[Categoria]] = relationship(lazy="joined")
    cartao: Mapped[Optional[CreditCard]] = relationship(lazy="joined")

    @property
    def valor(self) -> float:
        return self.valor_centavos / 100


class Recorrencia(Base):
    __tablename__ = "recorrencias"
    __table_args__ = (
        CheckConstraint("tipo IN ('entrada','saida')", name="ck_recorrencia_tipo"),
        CheckConstraint("valor_centavos > 0", name="ck_recorrencia_valor"),
        CheckConstraint("dia_do_mes BETWEEN 1 AND 31", name="ck_recorrencia_dia"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    tipo: Mapped[str] = mapped_column(String(10), default=SAIDA)
    valor_centavos: Mapped[int] = mapped_column(Integer)
    categoria_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("categorias.id", ondelete="SET NULL"), nullable=True
    )
    dia_do_mes: Mapped[int] = mapped_column(Integer)  # dia 31 => último dia nos meses curtos
    data_inicio: Mapped[date] = mapped_column(Date)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    # data da última ocorrência já lançada (marcador: apagar o lançamento não o recria)
    gerado_ate: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    categoria: Mapped[Optional[Categoria]] = relationship(lazy="joined")

    @property
    def valor(self) -> float:
        return self.valor_centavos / 100


class Conta(Base):
    """Conta/carteira. O saldo atual = saldo inicial + movimentações anteriores ao mês."""

    __tablename__ = "contas"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(60), default="Minhas contas")
    saldo_inicial_centavos: Mapped[int] = mapped_column(Integer, default=0)


class XpEvento(Base):
    """Livro-razão de XP: APPEND-ONLY (gatilhos do SQLite bloqueiam UPDATE/DELETE).

    É a única fonte da verdade do progresso. Não tem FK para `transacoes` de propósito:
    apagar um lançamento nunca apaga (nem altera) o histórico de XP. Cada linha encadeia o
    hash da anterior, então qualquer adulteração/corrupção é detectável.
    """

    __tablename__ = "xp_eventos"
    __table_args__ = (
        UniqueConstraint("chave", name="uq_xp_evento_chave"),   # idempotência: nunca paga 2x
        CheckConstraint("pontos >= 0", name="ck_xp_evento_pontos"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    chave: Mapped[str] = mapped_column(String(80))
    # lancamento | limite (0 XP, limite diário) | streak | marco | fatura
    tipo: Mapped[str] = mapped_column(String(20))
    pontos: Mapped[int] = mapped_column(Integer)
    descricao: Mapped[str] = mapped_column(String(160), default="")
    dia: Mapped[date] = mapped_column(Date)            # dia ao qual o limite diário se aplica
    dia_registro: Mapped[date] = mapped_column(Date)   # dia (Brasília) em que o XP foi concedido
    transacao_ref: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # sem FK
    criado_em: Mapped[str] = mapped_column(String(24))  # ISO-8601 UTC
    xp_total_apos: Mapped[int] = mapped_column(Integer)
    nivel_apos: Mapped[int] = mapped_column(Integer)
    hash_anterior: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class XpNivel(Base):
    """Histórico de level-ups (um registro por nível alcançado). Append-only e reconstruível do livro-razão."""

    __tablename__ = "xp_niveis"

    nivel: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    alcancado_em: Mapped[str] = mapped_column(String(24))
    xp_total: Mapped[int] = mapped_column(Integer)
    classe: Mapped[str] = mapped_column(String(80))
    titulo: Mapped[str] = mapped_column(Text)
    tema: Mapped[str] = mapped_column(String(60))


class XpPerfil(Base):
    """Cache do progresso (Singleton id=1). Sempre recalculável a partir de `xp_eventos`."""

    __tablename__ = "xp_perfil"
    __table_args__ = (CheckConstraint("id = 1", name="ck_xp_perfil_singleton"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    xp_total: Mapped[int] = mapped_column(Integer, default=0)
    nivel: Mapped[int] = mapped_column(Integer, default=0)
    atualizado_em: Mapped[str] = mapped_column(String(24), default="")


class UserSettings(Base):
    """Configurações visuais (estilo Steam) e financeiras do usuário — Formato Singleton (id=1)."""

    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_user_settings_singleton"),
        CheckConstraint("cartao_dia_fechamento BETWEEN 1 AND 31", name="ck_settings_dia_fechamento"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    # Visuais (Perfil Steam + Tema)
    nome_exibicao: Mapped[str] = mapped_column(String(60), default="Erick")
    # coluna legada mantida apenas para compatibilidade de schema com bancos SQLite existentes
    titulo_perfil: Mapped[str] = mapped_column(String(80), default="")
    avatar_url: Mapped[str] = mapped_column(String(300), default="/icon.svg")
    background_gif_url: Mapped[str] = mapped_column(String(300), default="")
    button_color: Mapped[str] = mapped_column(String(16), default="#10b981")

    # Finanças (Cartão de Crédito)
    cartao_dia_fechamento: Mapped[int] = mapped_column(Integer, default=25)
    cartao_dia_vencimento: Mapped[int] = mapped_column(Integer, default=5)
    cartao_fatura_fechada_manualmente: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
