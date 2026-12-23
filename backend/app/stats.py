"""Serviço e rota de Estatísticas, Pulso Dinâmico de Economia e Radar de Contas Fixas."""
from __future__ import annotations

import calendar
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from . import schemas
from .auth import exigir_login
from .database import get_db
from .models import ENTRADA, SAIDA, Categoria, Conta, Recorrencia, Transacao
from .recorrencias import ocorrencia, processar_recorrencias

MESES_CURTOS = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez")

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


def _deslocar_mes(ano: int, mes: int, delta: int) -> tuple[int, int]:
    idx = (ano * 12 + (mes - 1)) + delta
    return idx // 12, (idx % 12) + 1


def _tipo_resultado(centavos: int) -> str:
    if centavos > 0:
        return "lucro"
    if centavos < 0:
        return "perda"
    return "neutro"


def calcular_economia_dinamica(
    db: Session,
    ano: int,
    mes: int,
    saldo_contas_centavos: int | None = None,
) -> schemas.ResumoEconomiaDinamica:
    """Calcula pulso lançamento a lançamento (sobe/desce), curva diária, 6 meses, projeção e fixas."""
    inicio, fim = _intervalo_ano_mes(ano, mes)
    dias_no_mes = calendar.monthrange(ano, mes)[1]
    hoje = date.today()

    if (ano, mes) < (hoje.year, hoje.month):
        dias_decorridos = dias_no_mes
    elif (ano, mes) == (hoje.year, hoje.month):
        dias_decorridos = max(1, hoje.day)
    else:
        dias_decorridos = 1

    if saldo_contas_centavos is None:
        saldo_inicial = sum(db.scalars(select(Conta.saldo_inicial_centavos)))
        liquido_ant = int(
            db.scalar(
                select(
                    func.coalesce(
                        func.sum(
                            case(
                                (Transacao.tipo == ENTRADA, Transacao.valor_centavos),
                                (Transacao.credit_card_id.is_(None), -Transacao.valor_centavos),
                                else_=0,
                            )
                        ),
                        0,
                    )
                ).where(Transacao.data < inicio)
            )
            or 0
        )
        saldo_contas_centavos = saldo_inicial + liquido_ant

    # 1. Transações cronológicas do mês (exclui pagamento_fatura para não descontar compras do cartão 2x)
    transacoes_mes = db.scalars(
        select(Transacao)
        .where(
            Transacao.data >= inicio,
            Transacao.data < fim,
            Transacao.origem != "pagamento_fatura",
        )
        .order_by(Transacao.data.asc(), Transacao.id.asc())
    ).all()

    pulso: list[schemas.PontoPulsoEconomia] = [
        schemas.PontoPulsoEconomia(
            idx=0,
            id=None,
            rotulo="Início",
            data=inicio.isoformat(),
            nome="Início do mês",
            categoria="",
            tipo="inicio",
            delta=0.0,
            acumulado=0.0,
            saldo_patrimonial=round(saldo_contas_centavos / 100, 2),
        )
    ]

    receitas_c = 0
    despesas_c = 0
    gasto_variavel_c = 0
    qtd_entradas = 0
    qtd_saidas = 0
    acum_c = 0
    patrimonio_c = saldo_contas_centavos
    por_dia_ent: dict[int, int] = {}
    por_dia_sai: dict[int, int] = {}
    recs_lancadas_ids: set[int] = set()
    ultimo_dia_tx = 1

    for idx, t in enumerate(transacoes_mes, start=1):
        eh_ent = t.tipo == ENTRADA
        delta_c = t.valor_centavos if eh_ent else -t.valor_centavos
        acum_c += delta_c
        patrimonio_c += delta_c
        d_num = t.data.day
        ultimo_dia_tx = max(ultimo_dia_tx, d_num)

        if eh_ent:
            receitas_c += t.valor_centavos
            qtd_entradas += 1
            por_dia_ent[d_num] = por_dia_ent.get(d_num, 0) + t.valor_centavos
        else:
            despesas_c += t.valor_centavos
            qtd_saidas += 1
            por_dia_sai[d_num] = por_dia_sai.get(d_num, 0) + t.valor_centavos
            if t.recorrencia_id is None:
                gasto_variavel_c += t.valor_centavos

        if t.recorrencia_id is not None:
            recs_lancadas_ids.add(t.recorrencia_id)

        pulso.append(
            schemas.PontoPulsoEconomia(
                idx=idx,
                id=t.id,
                rotulo=f"{t.data.day:02d}/{t.data.month:02d}",
                data=t.data.isoformat(),
                nome=t.nome or ("Entrada" if eh_ent else "Saída"),
                categoria=t.categoria.nome if t.categoria else "Sem categoria",
                tipo="entrada" if eh_ent else "saida",
                delta=round(delta_c / 100, 2),
                acumulado=round(acum_c / 100, 2),
                saldo_patrimonial=round(patrimonio_c / 100, 2),
            )
        )

    # 2. Série diária acumulada do mês
    if (ano, mes) < (hoje.year, hoje.month):
        ultimo_dia_grafico = dias_no_mes
    elif (ano, mes) == (hoje.year, hoje.month):
        ultimo_dia_grafico = max(hoje.day, ultimo_dia_tx)
    else:
        ultimo_dia_grafico = max(1, ultimo_dia_tx)

    serie_diaria: list[schemas.PontoDiarioEconomia] = []
    acum_dia_c = 0
    for dia_n in range(1, ultimo_dia_grafico + 1):
        ec = por_dia_ent.get(dia_n, 0)
        sc = por_dia_sai.get(dia_n, 0)
        saldo_d = ec - sc
        acum_dia_c += saldo_d
        dt_iso = date(ano, mes, dia_n).isoformat()
        serie_diaria.append(
            schemas.PontoDiarioEconomia(
                dia=f"{dia_n:02d}/{mes:02d}",
                data=dt_iso,
                entradas=round(ec / 100, 2),
                saidas=round(sc / 100, 2),
                saldo_dia=round(saldo_d / 100, 2),
                acumulado=round(acum_dia_c / 100, 2),
            )
        )

    # 3. Radar de Contas Fixas
    recs = db.scalars(
        select(Recorrencia).order_by(Recorrencia.dia_do_mes.asc(), Recorrencia.id.asc())
    ).all()
    total_ativas_c = 0
    total_ent_fixas_c = 0
    lancadas_c = 0
    lancadas_qtd = 0
    pendentes_c = 0
    pendentes_qtd = 0
    pausadas_qtd = 0
    prox_item: tuple[int, Recorrencia] | None = None
    itens_fixas: list[schemas.ItemContaFixaStatus] = []

    for r in recs:
        dt_venc = ocorrencia(ano, mes, r.dia_do_mes)
        if r.id in recs_lancadas_ids or (
            r.ativa and r.gerado_ate is not None and (r.gerado_ate.year, r.gerado_ate.month) >= (ano, mes)
            and dt_venc >= r.data_inicio
        ):
            st = "lancada"
            dias_rest = 0
        elif not r.ativa:
            st = "pausada"
            dias_rest = None
            pausadas_qtd += 1
        else:
            st = "pendente"
            dias_rest = max(0, (dt_venc - hoje).days)

        if r.ativa:
            if r.tipo == SAIDA:
                total_ativas_c += r.valor_centavos
                if st == "lancada":
                    lancadas_c += r.valor_centavos
                    lancadas_qtd += 1
                elif st == "pendente":
                    pendentes_c += r.valor_centavos
                    pendentes_qtd += 1
                    if prox_item is None or dias_rest < prox_item[0]:
                        prox_item = (dias_rest or 0, r)
            else:
                total_ent_fixas_c += r.valor_centavos
        elif st == "lancada" and r.tipo == SAIDA:
            lancadas_c += r.valor_centavos
            lancadas_qtd += 1

        itens_fixas.append(
            schemas.ItemContaFixaStatus(
                id=r.id,
                nome=r.nome,
                tipo="entrada" if r.tipo == ENTRADA else "saida",
                valor=round(r.valor_centavos / 100, 2),
                dia_do_mes=r.dia_do_mes,
                categoria=r.categoria.nome if r.categoria else "Sem categoria",
                cor=r.categoria.cor if r.categoria else "#64748b",
                ativa=r.ativa,
                status_mes=st,
                dias_para_vencer=dias_rest,
            )
        )

    comprometimento_pct = (
        round((total_ativas_c * 100) / receitas_c, 1) if receitas_c > 0 else 0.0
    )
    resumo_fixas = schemas.ResumoContasFixas(
        total_mensal_ativas=round(total_ativas_c / 100, 2),
        total_entradas_fixas=round(total_ent_fixas_c / 100, 2),
        lancadas_valor=round(lancadas_c / 100, 2),
        lancadas_qtd=lancadas_qtd,
        pendentes_valor=round(pendentes_c / 100, 2),
        pendentes_qtd=pendentes_qtd,
        pausadas_qtd=pausadas_qtd,
        comprometimento_renda_pct=comprometimento_pct,
        proxima_nome=prox_item[1].nome if prox_item else None,
        proxima_valor=round(prox_item[1].valor_centavos / 100, 2) if prox_item else None,
        proxima_dia=prox_item[1].dia_do_mes if prox_item else None,
        proxima_em_dias=prox_item[0] if prox_item else None,
        itens=itens_fixas,
    )

    # 4. Histórico dos últimos 6 meses (1 consulta SQL agregada)
    ano_6m, mes_6m = _deslocar_mes(ano, mes, -5)
    inicio_6m = date(ano_6m, mes_6m, 1)
    rows_6m = db.execute(
        select(
            func.strftime("%Y-%m", Transacao.data).label("ym"),
            func.coalesce(
                func.sum(case((Transacao.tipo == ENTRADA, Transacao.valor_centavos), else_=0)),
                0,
            ).label("rec_c"),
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
            ).label("desp_c"),
        )
        .where(Transacao.data >= inicio_6m, Transacao.data < fim)
        .group_by(func.strftime("%Y-%m", Transacao.data))
    ).all()
    mapa_6m = {r.ym: (int(r.rec_c or 0), int(r.desp_c or 0)) for r in rows_6m}

    historico_6m: list[schemas.MesHistoricoEconomia] = []
    for delta in range(-5, 1):
        aa, mm = _deslocar_mes(ano, mes, delta)
        chave_ym = f"{aa:04d}-{mm:02d}"
        rc, dc = mapa_6m.get(chave_ym, (0, 0))
        ec = rc - dc
        historico_6m.append(
            schemas.MesHistoricoEconomia(
                mes=chave_ym,
                rotulo=f"{MESES_CURTOS[mm - 1]}/{str(aa)[2:]}",
                receitas=round(rc / 100, 2),
                despesas=round(dc / 100, 2),
                economia=round(ec / 100, 2),
                resultado=_tipo_resultado(ec),
            )
        )

    ant = historico_6m[-2]
    tem_ant = (ant.receitas > 0) or (ant.despesas > 0)

    # 5. Economia líquida, ritmo diário e projeção inteligente (sem multiplicar contas fixas!)
    economia_c = receitas_c - despesas_c
    taxa_econ = round((economia_c / receitas_c) * 100, 1) if receitas_c > 0 else 0.0
    media_dia_c = round(despesas_c / dias_decorridos)

    if (ano, mes) < (hoje.year, hoje.month):
        proj_desp_c = despesas_c
    else:
        dias_restantes = max(0, dias_no_mes - dias_decorridos)
        var_extra_c = round((gasto_variavel_c / dias_decorridos) * dias_restantes)
        proj_desp_c = despesas_c + pendentes_c + var_extra_c

    receita_esperada_c = max(receitas_c, total_ent_fixas_c)
    proj_econ_c = receita_esperada_c - proj_desp_c
    econ_liquida = round(economia_c / 100, 2)

    return schemas.ResumoEconomiaDinamica(
        economia_liquida=econ_liquida,
        resultado_tipo=_tipo_resultado(economia_c),
        taxa_economia_percentual=taxa_econ,
        economia_mes_anterior=ant.economia,
        despesas_mes_anterior=ant.despesas,
        variacao_economia=round(econ_liquida - ant.economia, 2),
        tem_dados_mes_anterior=tem_ant,
        media_gasto_diario=round(media_dia_c / 100, 2),
        projecao_despesas_fim_mes=round(proj_desp_c / 100, 2),
        projecao_economia_fim_mes=round(proj_econ_c / 100, 2),
        dias_decorridos=dias_decorridos,
        dias_no_mes=dias_no_mes,
        qtd_entradas=qtd_entradas,
        qtd_saidas=qtd_saidas,
        pulso_lancamentos=pulso,
        serie_diaria=serie_diaria,
        historico_6_meses=historico_6m,
        fixas=resumo_fixas,
    )


def obter_estatisticas_mensais(
    db: Session, ano: int, mes: int
) -> schemas.MonthlyStatsResponse:
    """Agrega receitas, despesas, cartão de crédito, categorias, Top 5 e economia dinâmica."""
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

    economia_dinamica = calcular_economia_dinamica(db, ano, mes)

    return schemas.MonthlyStatsResponse(
        ano=ano,
        mes=mes,
        total_receitas=total_receitas,
        total_despesas=total_despesas,
        total_cartao_credito=total_cartao_credito,
        taxa_economia_percentual=taxa_economia_percentual,
        gastos_por_categoria=gastos_por_categoria,
        top_5_despesas=top_5_despesas,
        economia=economia_dinamica,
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
