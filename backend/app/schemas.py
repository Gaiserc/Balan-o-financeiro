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
    parcelas: int = Field(default=1, ge=1, le=48)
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
    parcela_atual: Optional[int] = None
    total_parcelas: Optional[int] = None
    grupo_parcelamento: Optional[str] = None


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


class PontoPulsoEconomia(BaseModel):
    idx: int
    id: Optional[int] = None
    rotulo: str
    data: str
    nome: str
    categoria: str = ""
    tipo: Literal["inicio", "entrada", "saida"]
    delta: float
    acumulado: float
    saldo_patrimonial: float


class PontoDiarioEconomia(BaseModel):
    dia: str
    data: str
    entradas: float
    saidas: float
    saldo_dia: float
    acumulado: float


class MesHistoricoEconomia(BaseModel):
    mes: str
    rotulo: str
    receitas: float
    despesas: float
    economia: float
    resultado: Literal["lucro", "perda", "neutro"]


class ItemContaFixaStatus(BaseModel):
    id: int
    nome: str
    tipo: Literal["entrada", "saida"]
    valor: float
    dia_do_mes: int
    categoria: Optional[str] = None
    cor: str = "#64748b"
    ativa: bool = True
    status_mes: Literal["lancada", "pendente", "pausada"]
    dias_para_vencer: Optional[int] = None


class ResumoContasFixas(BaseModel):
    total_mensal_ativas: float = 0.0
    total_entradas_fixas: float = 0.0
    lancadas_valor: float = 0.0
    lancadas_qtd: int = 0
    pendentes_valor: float = 0.0
    pendentes_qtd: int = 0
    pausadas_qtd: int = 0
    comprometimento_renda_pct: float = 0.0
    proxima_nome: Optional[str] = None
    proxima_valor: Optional[float] = None
    proxima_dia: Optional[int] = None
    proxima_em_dias: Optional[int] = None
    itens: list[ItemContaFixaStatus] = Field(default_factory=list)


class ResumoEconomiaDinamica(BaseModel):
    economia_liquida: float = 0.0
    resultado_tipo: Literal["lucro", "perda", "neutro"] = "neutro"
    taxa_economia_percentual: float = 0.0
    economia_mes_anterior: float = 0.0
    despesas_mes_anterior: float = 0.0
    variacao_economia: float = 0.0
    tem_dados_mes_anterior: bool = False
    media_gasto_diario: float = 0.0
    projecao_despesas_fim_mes: float = 0.0
    projecao_economia_fim_mes: float = 0.0
    dias_decorridos: int = 1
    dias_no_mes: int = 30
    qtd_entradas: int = 0
    qtd_saidas: int = 0
    pulso_lancamentos: list[PontoPulsoEconomia] = Field(default_factory=list)
    serie_diaria: list[PontoDiarioEconomia] = Field(default_factory=list)
    historico_6_meses: list[MesHistoricoEconomia] = Field(default_factory=list)
    fixas: ResumoContasFixas = Field(default_factory=ResumoContasFixas)


class DashboardOut(BaseModel):
    mes: str
    saldo_contas: float  # saldo inicial + movimentações dos meses anteriores
    entradas_mes: float
    o_que_tenho: float  # saldo_contas + entradas_mes
    gasto_total: float
    sobra: float  # o_que_tenho - saidas_conta_mes
    status: Literal["positivo", "negativo"]
    por_categoria: list[GastoCategoria]
    ultimas: list[TransacaoOut]
    economia: ResumoEconomiaDinamica = Field(default_factory=ResumoEconomiaDinamica)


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
    economia: ResumoEconomiaDinamica = Field(default_factory=ResumoEconomiaDinamica)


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
    faturas_demais: float = 0.0
    fatura_paga_ciclo: float = 0.0
    saldo_principal: float = 0.0
    fatura_fechada_manualmente: bool = False
    dias_para_fechamento: int
    dias_para_vencimento: int
    ultimas_transacoes_cartao: list[TransacaoOut]


class UserSettingsOut(BaseModel):
    id: int = 1
    nome_exibicao: str = "Erick"
    avatar_url: str = "/icon.svg"
    background_gif_url: str = ""
    button_color: str = "#10b981"
    cartao_dia_fechamento: int = 25
    cartao_dia_vencimento: int = 5
    cartao_limite_total: float = 5000.0
    cartao_fatura_fechada_manualmente: bool = False


class UserSettingsUpdateIn(BaseModel):
    nome_exibicao: Optional[str] = Field(default=None, max_length=60)
    avatar_url: Optional[str] = Field(default=None, max_length=300)
    background_gif_url: Optional[str] = Field(default=None, max_length=300)
    button_color: Optional[str] = Field(default=None, max_length=16)
    cartao_dia_fechamento: Optional[int] = Field(default=None, ge=1, le=31)
    cartao_dia_vencimento: Optional[int] = Field(default=None, ge=1, le=31)
    cartao_limite_total: Optional[float] = Field(default=None, gt=0)
    cartao_fatura_fechada_manualmente: Optional[bool] = None
