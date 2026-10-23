"""Esquemas Pydantic (entrada/saída da API)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field

Tipo = Literal["entrada", "saida"]


def reais_para_centavos(v: float) -> int:
    return int((Decimal(str(v)) * 100).to_integral_value())


class CategoriaIn(BaseModel):
    nome: str = Field(min_length=1, max_length=40)
    tipo: Tipo
    cor: str = "#64748b"
    palavras_chave: str = ""


class CategoriaOut(BaseModel):
    id: int
    nome: str
    tipo: Tipo
    cor: str
    palavras_chave: str = ""

    model_config = {"from_attributes": True}


class TransacaoIn(BaseModel):
    tipo: Tipo = "saida"
    valor: float = Field(gt=0, le=100_000_000)
    nome: Optional[str] = Field(default=None, max_length=120)
    categoria_id: Optional[int] = None
    data: Optional[date] = None
    metodo_pagamento: Optional[str] = Field(default="Pix/Débito", max_length=40)
    credit_card_id: Optional[int] = None
    recorrente: bool = False  # "repetir todo mês"


class TransacaoOut(BaseModel):
    id: int
    tipo: Tipo
    valor: float
    nome: str
    categoria_id: Optional[int]
    categoria: Optional[str]
    cor: Optional[str]
    data: date
    origem: str
    metodo_pagamento: Optional[str] = "Pix/Débito"
    credit_card_id: Optional[int] = None
    fatura_paga: bool = False


class TextoIn(BaseModel):
    texto: str = Field(min_length=1, max_length=5000)
    registrar: bool = True  # False = só pré-visualiza


class TextoOut(BaseModel):
    tipo: Tipo
    valor: float
    nome: str
    data: date
    categoria_id: Optional[int]
    confianca: float
    avisos: list[str]
    transacao: Optional[TransacaoOut] = None  # preenchido quando registrou


class ImportacaoOut(BaseModel):
    importadas: int
    duplicadas: int
    ignoradas: int
    sem_categoria: int
    total_entradas: float
    total_saidas: float


class RecorrenciaIn(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    tipo: Tipo = "saida"
    valor: float = Field(gt=0, le=100_000_000)
    categoria_id: Optional[int] = None
    dia_do_mes: int = Field(ge=1, le=31)
    data_inicio: Optional[date] = None


class RecorrenciaOut(BaseModel):
    id: int
    nome: str
    tipo: Tipo
    valor: float
    categoria_id: Optional[int]
    categoria: Optional[str]
    dia_do_mes: int
    ativa: bool


class RecorrenciaPatch(BaseModel):
    ativa: Optional[bool] = None
    valor: Optional[float] = Field(default=None, gt=0)
    dia_do_mes: Optional[int] = Field(default=None, ge=1, le=31)


class ContaIn(BaseModel):
    saldo_inicial: float


class ContaOut(BaseModel):
    saldo_inicial: float


class GastoCategoria(BaseModel):
    categoria_id: Optional[int]
    categoria: str
    cor: str
    total: float
    percentual: float


class DashboardOut(BaseModel):
    mes: str
    saldo_contas: float  # saldo inicial + movimentações dos meses anteriores
    entradas_mes: float
    o_que_tenho: float  # saldo_contas + entradas_mes
    gasto_total: float
    sobra: float  # o_que_tenho - gasto_total
    status: Literal["positivo", "negativo"]
    por_categoria: list[GastoCategoria]
    ultimas: list[TransacaoOut]


class CategoriaStatItem(BaseModel):
    categoria: str
    valor: float
    cor: str = "#64748b"
    percentual: float = 0.0


class TopDespesaOut(BaseModel):
    id: int
    nome: str
    valor: float
    data: date
    categoria: Optional[str] = None
    cor: Optional[str] = None
    metodo_pagamento: Optional[str] = "Pix/Débito"


class MonthlyStatsResponse(BaseModel):
    ano: int
    mes: int
    total_receitas: float
    total_despesas: float
    total_cartao_credito: float
    taxa_economia_percentual: float
    gastos_por_categoria: list[CategoriaStatItem]
    top_5_despesas: list[TopDespesaOut]


class CreditCardConfigIn(BaseModel):
    nome: str = Field(default="Cartão Principal", min_length=1, max_length=80)
    limite_total: float = Field(gt=0, le=100_000_000)
    dia_fechamento: int = Field(ge=1, le=31)
    dia_vencimento: int = Field(ge=1, le=31)


class CreditCardOut(BaseModel):
    id: int
    nome: str
    limite_total: float
    dia_fechamento: int
    dia_vencimento: int


class CreditCardSummaryResponse(BaseModel):
    card_id: int
    nome_cartao: str
    dia_fechamento: int
    dia_vencimento: int
    mes_referencia: str
    inicio_ciclo_atual: date
    fim_ciclo_atual: date
    limite_total: float
    limite_utilizado: float
    limite_disponivel: float
    percentual_utilizado: float
    alerta_limite: bool
    fatura_atual: float
    fatura_proxima: float
    fatura_paga_ciclo: float = 0.0
    saldo_principal: float = 0.0
    fatura_fechada_manualmente: bool = False
    dias_para_fechamento: int
    dias_para_vencimento: int
    ultimas_transacoes_cartao: list[TransacaoOut]


class UserSettingsOut(BaseModel):
    id: int = 1
    nome_exibicao: str = "Erick"
    titulo_perfil: str = "Nível 42 · Controle Financeiro"
    avatar_url: str = "/icon.svg"
    background_gif_url: str = ""
    button_color: str = "#10b981"
    cartao_dia_fechamento: int = 25
    cartao_dia_vencimento: int = 5
    cartao_limite_total: float = 5000.0
    cartao_fatura_fechada_manualmente: bool = False


class UserSettingsUpdateIn(BaseModel):
    nome_exibicao: Optional[str] = Field(default=None, max_length=60)
    titulo_perfil: Optional[str] = Field(default=None, max_length=80)
    avatar_url: Optional[str] = Field(default=None, max_length=300)
    background_gif_url: Optional[str] = Field(default=None, max_length=300)
    button_color: Optional[str] = Field(default=None, max_length=16)
    cartao_dia_fechamento: Optional[int] = Field(default=None, ge=1, le=31)
    cartao_dia_vencimento: Optional[int] = Field(default=None, ge=1, le=31)
    cartao_limite_total: Optional[float] = Field(default=None, gt=0)
    cartao_fatura_fechada_manualmente: Optional[bool] = None
