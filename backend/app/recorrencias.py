"""Geração automática das despesas recorrentes (uma transação por mês)."""
from __future__ import annotations

import calendar
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Recorrencia, Transacao


def ocorrencia(ano: int, mes: int, dia: int) -> date:
    """Dia 31 em fevereiro vira o último dia do mês."""
    return date(ano, mes, min(dia, calendar.monthrange(ano, mes)[1]))


def _proximo_mes(ano: int, mes: int) -> tuple[int, int]:
    return (ano + 1, 1) if mes == 12 else (ano, mes + 1)


def _proxima_ocorrencia(r: Recorrencia) -> date:
    if r.gerado_ate:
        ano, mes = _proximo_mes(r.gerado_ate.year, r.gerado_ate.month)
        return ocorrencia(ano, mes, r.dia_do_mes)
    d = ocorrencia(r.data_inicio.year, r.data_inicio.month, r.dia_do_mes)
    if d < r.data_inicio:
        ano, mes = _proximo_mes(d.year, d.month)
        d = ocorrencia(ano, mes, r.dia_do_mes)
    return d


def processar_recorrencias(db: Session, hoje: date | None = None) -> int:
    """Lança todas as ocorrências vencidas (<= hoje). Idempotente; devolve quantas criou."""
    hoje = hoje or date.today()
    criadas = 0
    for r in db.scalars(select(Recorrencia).where(Recorrencia.ativa.is_(True))):
        prox = _proxima_ocorrencia(r)
        while prox <= hoje:
            db.add(Transacao(
                tipo=r.tipo, valor_centavos=r.valor_centavos, nome=r.nome,
                categoria_id=r.categoria_id, data=prox, origem="recorrencia", recorrencia_id=r.id,
            ))
            r.gerado_ate = prox
            criadas += 1
            prox = _proxima_ocorrencia(r)
    if criadas:
        db.commit()
    return criadas
