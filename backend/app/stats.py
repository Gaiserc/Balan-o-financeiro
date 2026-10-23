"""Serviço e rota de Estatísticas e Insights Mensais (/api/v1/stats/{ano}/{mes})."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from . import schemas
from .auth import exigir_login
from .database import get_db
from .models import ENTRADA, SAIDA, Categoria, Transacao
from .recorrencias import processar_recorrencias

stats_router = APIRouter(
    prefix="/api/v1/stats",
    tags=["Estatísticas"],
    dependencies=[Depends(exigir_login)],
)


def _intervalo_ano_mes(ano: int, mes: int) -> tuple[date, date]:
    """Retorna [inicio, fim) para o mês/ano informados."""
    inicio = date(ano, mes, 1)
    fim = date(ano + 1, 1, 1) if mes == 12 else date(ano, mes + 1, 1)
    return inicio, fim


def obter_estatisticas_mensais(
    db: Session, ano: int, mes: int
) -> schemas.MonthlyStatsResponse:
    """Agrega receitas, despesas, cartão de crédito, categorias e Top 5 via SQL no SQLite."""
    processar_recorrencias(db)
    inicio, fim = _intervalo_ano_mes(ano, mes)

    # 1. Totais agregados em uma única consulta SQL (receitas, despesas e cartão de crédito)
    totais_row = db.execute(
        select(
            func.coalesce(
                func.sum(
                    case((Transacao.tipo == ENTRADA, Transacao.valor_centavos), else_=0)
                ),
                0,
            ).label("receitas_centavos"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Transacao.tipo == SAIDA) & (Transacao.origem != "pagamento_fatura"),
                            Transacao.valor_centavos,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("despesas_centavos"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Transacao.tipo == SAIDA)
                            & (
                                (Transacao.metodo_pagamento == "Cartão de Crédito")
                                | (Transacao.credit_card_id.is_not(None))
                            ),
                            Transacao.valor_centavos,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("cartao_centavos"),
        ).where(Transacao.data >= inicio, Transacao.data < fim)
    ).one()

    receitas_centavos = int(totais_row.receitas_centavos or 0)
    despesas_centavos = int(totais_row.despesas_centavos or 0)
    cartao_centavos = int(totais_row.cartao_centavos or 0)

    total_receitas = round(receitas_centavos / 100, 2)
    total_despesas = round(despesas_centavos / 100, 2)
    total_cartao_credito = round(cartao_centavos / 100, 2)

    if receitas_centavos > 0:
        taxa_economia_percentual = round(
            ((receitas_centavos - despesas_centavos) / receitas_centavos) * 100, 1
        )
    else:
        taxa_economia_percentual = 0.0

    # 2. Gastos por categoria agregados no SQLite com GROUP BY e SUM()
    por_cat_rows = db.execute(
        select(
            func.coalesce(Categoria.nome, "Sem categoria").label("categoria"),
            func.coalesce(Categoria.cor, "#64748b").label("cor"),
            func.sum(Transacao.valor_centavos).label("total_centavos"),
        )
        .select_from(Transacao)
        .outerjoin(Categoria, Transacao.categoria_id == Categoria.id)
        .where(
            Transacao.tipo == SAIDA,
            Transacao.origem != "pagamento_fatura",
            Transacao.data >= inicio,
            Transacao.data < fim,
        )
        .group_by(Categoria.id, Categoria.nome, Categoria.cor)
        .order_by(func.sum(Transacao.valor_centavos).desc())
    ).all()

    gastos_por_categoria = [
        schemas.CategoriaStatItem(
            categoria=row.categoria,
            valor=round(row.total_centavos / 100, 2),
            cor=row.cor,
            percentual=(
                round((row.total_centavos * 100) / despesas_centavos, 1)
                if despesas_centavos > 0
                else 0.0
            ),
        )
        for row in por_cat_rows
    ]

    # 3. Top 5 maiores despesas do mês direto pelo SQLite (ORDER BY + LIMIT 5)
    top_5_rows = db.scalars(
        select(Transacao)
        .where(
            Transacao.tipo == SAIDA,
            Transacao.origem != "pagamento_fatura",
            Transacao.data >= inicio,
            Transacao.data < fim,
        )
        .order_by(
            Transacao.valor_centavos.desc(),
            Transacao.data.desc(),
            Transacao.id.desc(),
        )
        .limit(5)
    ).all()

    top_5_despesas = [
        schemas.TopDespesaOut(
            id=t.id,
            nome=t.nome,
            valor=t.valor,
            data=t.data,
            categoria=t.categoria.nome if t.categoria else "Sem categoria",
            cor=t.categoria.cor if t.categoria else "#64748b",
            metodo_pagamento=t.metodo_pagamento or "Pix/Débito",
        )
        for t in top_5_rows
    ]

    return schemas.MonthlyStatsResponse(
        ano=ano,
        mes=mes,
        total_receitas=total_receitas,
        total_despesas=total_despesas,
        total_cartao_credito=total_cartao_credito,
        taxa_economia_percentual=taxa_economia_percentual,
        gastos_por_categoria=gastos_por_categoria,
        top_5_despesas=top_5_despesas,
    )


@stats_router.get("/{ano}/{mes}", response_model=schemas.MonthlyStatsResponse)
def get_monthly_stats(
    ano: int = Path(..., ge=1970, le=2100, description="Ano com 4 dígitos (ex: 2026)"),
    mes: int = Path(..., ge=1, le=12, description="Mês de 1 a 12"),
    db: Session = Depends(get_db),
):
    """Retorna as estatísticas e insights financeiros consolidados do mês."""
    try:
        return obter_estatisticas_mensais(db, ano, mes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
