"""Sistema de XP: nível 0–1001, classes e títulos, com histórico à prova de bugs.

Garantias de segurança do histórico:
  1. LIVRO-RAZÃO IMUTÁVEL: `xp_eventos` e `xp_niveis` têm gatilhos SQLite que abortam UPDATE/DELETE.
  2. IDEMPOTÊNCIA: cada ganho tem uma `chave` UNIQUE (ex.: `tx:12:20261217153000`); repetir a
     sincronização nunca paga duas vezes.
  3. XP NUNCA DIMINUI: apagar um lançamento não toca no livro-razão (não há FK para transações).
  4. NÍVEL É DERIVADO: o nível sempre sai de `nivel_por_xp(soma do livro-razão)`; `xp_perfil` é
     só cache e se autocorrige.
  5. CADEIA DE HASH: cada evento guarda o hash do anterior; `verificar_integridade` detecta
     corrupção/adulteração e reconstrói perfil e histórico de níveis se algo faltar.
  6. ANTI-ABUSO: no máximo LIMITE_LANCAMENTOS_DIA lançamentos por dia rendem XP.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from . import xp_catalogo as cat
from .auth import exigir_login
from .database import engine, get_db
from .models import ENTRADA, Categoria, Transacao, XpEvento, XpNivel, XpPerfil

log = logging.getLogger("balanco.xp")

XP_LANCAMENTO = 20
XP_BONUS_ENTRADA = 5       # incentiva registrar receitas/entradas (+25 XP base)
XP_BONUS_DETALHE = 5       # incentiva dar nome real ao gasto/entrada em vez de genérico
LIMITE_LANCAMENTOS_DIA = 8
XP_META_DIARIA = 30        # bônus ao registrar 3 movimentações no mesmo dia
META_DIARIA_QTD = 3
XP_COMBO_FLUXO = 35        # bônus ao registrar Entrada + Saída no mesmo dia
XP_FATURA_PAGA = 50        # bônus ao quitar a fatura do cartão de crédito
XP_STREAK_BASE = 15
XP_STREAK_POR_DIA = 2
STREAK_DIAS_MAX_BONUS = 30
MARCOS_STREAK = {3: 50, 7: 120, 14: 250, 30: 500, 60: 1000, 100: 2000, 365: 10000}

# só lançamentos feitos por você rendem XP (importações e recorrências automáticas não)
ORIGENS_LANCAMENTO = ("manual", "texto")
ORIGEM_FATURA = "pagamento_fatura"
_NOMES_GENERICOS = {"", "entrada", "saida", "saída", "compra no cartao", "compra no cartão"}

_BRT = timezone(timedelta(hours=-3))  # Brasil não tem horário de verão desde 2019
_HASH_GENESIS = "0" * 64
_LOCK = threading.RLock()
_ultima_verificacao: dict = {}

_GATILHOS = [
    f"""CREATE TRIGGER IF NOT EXISTS trg_{tabela}_sem_{op.lower()}
        BEFORE {op} ON {tabela}
        BEGIN SELECT RAISE(ABORT, '{tabela} e append-only: {op} proibido'); END"""
    for tabela in ("xp_eventos", "xp_niveis")
    for op in ("UPDATE", "DELETE")
]


def garantir_gatilhos() -> None:
    """Cria (se faltarem) os gatilhos que tornam o histórico imutável."""
    with engine.begin() as conn:
        for sql in _GATILHOS:
            conn.execute(text(sql))


# --------------------------------------------------------------------------- #
# utilidades                                                                   #
# --------------------------------------------------------------------------- #
def hoje_brt() -> date:
    return datetime.now(_BRT).date()


def _agora_utc() -> datetime:
    return datetime.now(timezone.utc)


def _fmt(dt: datetime) -> str:
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _hash_evento(anterior: str, chave: str, tipo: str, pontos: int, dia: date,
                 dia_registro: date, criado_em: str) -> str:
    base = f"{anterior}|{chave}|{tipo}|{pontos}|{dia.isoformat()}|{dia_registro.isoformat()}|{criado_em}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def _chave_tx(tid: int, criado_em: Optional[datetime]) -> str:
    # Mantém formato de segundos para registros antigos do SQLite (microsecond == 0)
    # e usa microssegundos únicos para todos os novos lançamentos, evitando colisão se um ID for reusado.
    if not criado_em:
        return f"tx:{tid}:0"
    if criado_em.microsecond:
        return f"tx:{tid}:{criado_em.strftime('%Y%m%d%H%M%S%f')}"
    return f"tx:{tid}:{criado_em.strftime('%Y%m%d%H%M%S')}"


def _tem_detalhe(nome: Optional[str], nome_categoria: Optional[str] = None) -> bool:
    limpo = re.sub(r"\s*\(\d+/\d+\)\s*$", "", (nome or "").strip()).strip().lower()
    if len(limpo) < 2 or limpo in _NOMES_GENERICOS:
        return False
    if nome_categoria and limpo == nome_categoria.strip().lower():
        return False
    return True


def _consecutivos(dias: set[date], fim: date) -> int:
    n, d = 0, fim
    while d in dias:
        n += 1
        d -= timedelta(days=1)
    return n


def _streaks(db: Session, hoje: date) -> tuple[int, int, set[date]]:
    """(sequência atual, melhor sequência, dias com streak), calculados do livro-razão."""
    dias = {d for (d,) in db.execute(select(XpEvento.dia).where(XpEvento.tipo == "streak"))}
    if not dias:
        return 0, 0, dias
    ultimo = max(dias)
    atual = _consecutivos(dias, ultimo) if ultimo >= hoje - timedelta(days=1) else 0
    melhor, corrente, anterior = 0, 0, None
    for d in sorted(dias):
        corrente = corrente + 1 if anterior and d - anterior == timedelta(days=1) else 1
        melhor = max(melhor, corrente)
        anterior = d
    return atual, melhor, dias


# --------------------------------------------------------------------------- #
# núcleo: conceder XP                                                          #
# --------------------------------------------------------------------------- #
def _ler_estado(db: Session) -> dict:
    xp = db.scalar(select(func.coalesce(func.sum(XpEvento.pontos), 0))) or 0
    ultimo = db.scalar(select(XpEvento.hash).order_by(XpEvento.id.desc()).limit(1))
    return {"xp": int(xp), "nivel": cat.nivel_por_xp(int(xp)), "hash": ultimo or _HASH_GENESIS}


def _registrar_niveis(db: Session, de: int, ate: int, xp_total: int, quando: str) -> list[dict]:
    subidas = []
    for n in range(de + 1, ate + 1):
        info = cat.info_nivel(n)
        db.execute(
            insert(XpNivel).prefix_with("OR IGNORE").values(
                nivel=n, alcancado_em=quando, xp_total=xp_total,
                classe=info["classe"], titulo=info["titulo"], tema=info["tema"],
            )
        )
        antes = cat.classe_do_nivel(n - 1) if n > 0 else None
        subidas.append({**info, "nova_classe": antes != info["classe"]})
    return subidas


def _conceder(db: Session, estado: dict, resultado: dict, *, chave: str, tipo: str, pontos: int,
              descricao: str, dia: date, dia_registro: date, criado_em: str,
              transacao_ref: Optional[int] = None) -> bool:
    """Grava UM evento no livro-razão. As chaves já foram checadas pelo chamador (e há UNIQUE no banco
    como rede de segurança final: se algo escapar, a transação inteira é desfeita, nunca paga em dobro)."""
    novo_total = estado["xp"] + pontos
    novo_nivel = cat.nivel_por_xp(novo_total)
    hash_novo = _hash_evento(estado["hash"], chave, tipo, pontos, dia, dia_registro, criado_em)
    db.add(XpEvento(
        chave=chave, tipo=tipo, pontos=pontos, descricao=descricao[:160], dia=dia,
        dia_registro=dia_registro, transacao_ref=transacao_ref, criado_em=criado_em,
        xp_total_apos=novo_total, nivel_apos=novo_nivel,
        hash_anterior=estado["hash"], hash=hash_novo,
    ))
    db.flush()
    if novo_nivel > estado["nivel"]:
        resultado["niveis"].extend(_registrar_niveis(db, estado["nivel"], novo_nivel, novo_total, criado_em))
    estado.update(xp=novo_total, nivel=novo_nivel, hash=hash_novo)
    if pontos > 0:
        resultado["xp"] += pontos
        resultado["ganhos"].append({"tipo": tipo, "pontos": pontos, "descricao": descricao})
    return True


def _conceder_streak(db: Session, estado: dict, resultado: dict, hoje: date, agora: str) -> None:
    chave = f"streak:{hoje.isoformat()}"
    if db.scalar(select(XpEvento.id).where(XpEvento.chave == chave)):
        return
    _, _, dias = _streaks(db, hoje)
    tamanho = _consecutivos(dias, hoje - timedelta(days=1)) + 1
    pontos = XP_STREAK_BASE + XP_STREAK_POR_DIA * min(tamanho, STREAK_DIAS_MAX_BONUS)
    desc = f"Sequência de {tamanho} dias lançando" if tamanho > 1 else "Primeiro lançamento do dia"
    _conceder(db, estado, resultado, chave=chave, tipo="streak", pontos=pontos, descricao=desc,
              dia=hoje, dia_registro=hoje, criado_em=agora)
    if tamanho in MARCOS_STREAK:
        _conceder(db, estado, resultado, chave=f"marco:{tamanho}:{hoje.isoformat()}", tipo="marco",
                  pontos=MARCOS_STREAK[tamanho], descricao=f"Marco: {tamanho} dias seguidos!",
                  dia=hoje, dia_registro=hoje, criado_em=agora)


def _sincronizar(db: Session, agora_dt: datetime, hoje: date) -> dict:
    perfil = db.get(XpPerfil, 1)
    bootstrap = perfil is None
    agora = _fmt(agora_dt)
    if bootstrap:
        perfil = XpPerfil(id=1, xp_total=0, nivel=0, atualizado_em=agora)
        db.add(perfil)
        db.flush()
    db.execute(insert(XpNivel).prefix_with("OR IGNORE").values(
        nivel=0, alcancado_em=agora, xp_total=0,
        classe=cat.classe_do_nivel(0), titulo=cat.titulo_do_nivel(0), tema=cat.tema_do_nivel(0)["nome"],
    ))

    estado = _ler_estado(db)
    resultado: dict = {"xp": 0, "ganhos": [], "niveis": []}
    chaves_existentes = set(db.scalars(select(XpEvento.chave)))

    por_dia: dict[date, int] = {}
    tipos_por_dia: dict[date, set[str]] = {}
    for dia_ev, desc_ev in db.execute(
        select(XpEvento.dia, XpEvento.descricao).where(XpEvento.tipo == "lancamento")
    ):
        por_dia[dia_ev] = por_dia.get(dia_ev, 0) + 1
        if desc_ev.startswith("Entrada"):
            tipos_por_dia.setdefault(dia_ev, set()).add("entrada")
        else:
            tipos_por_dia.setdefault(dia_ev, set()).add("saida")

    candidatas = db.execute(
        select(
            Transacao.id,
            Transacao.tipo,
            Transacao.nome,
            Categoria.nome,
            Transacao.data,
            Transacao.origem,
            Transacao.criado_em,
        )
        .outerjoin(Categoria, Transacao.categoria_id == Categoria.id)
        .where(
            Transacao.origem.in_((*ORIGENS_LANCAMENTO, ORIGEM_FATURA)),
            (Transacao.parcela_atual.is_(None)) | (Transacao.parcela_atual <= 1),
        )
        .order_by(Transacao.data, Transacao.id)
    ).all()

    processadas = 0
    for tid, tipo_tx, nome_tx, nome_cat, data, origem, criado in candidatas:
        chave = _chave_tx(tid, criado)
        if chave in chaves_existentes:
            continue
        dia_xp = min(data, hoje)  # lançamento "no futuro" conta como hoje
        dia_reg = dia_xp if bootstrap else hoje
        quando = _fmt(criado.replace(tzinfo=timezone.utc)) if (bootstrap and criado) else agora
        if origem == ORIGEM_FATURA:
            _conceder(db, estado, resultado, chave=chave, tipo="fatura", pontos=XP_FATURA_PAGA,
                      descricao="Fatura do cartão paga em dia", dia=dia_xp, dia_registro=dia_reg,
                      criado_em=quando, transacao_ref=tid)
            chaves_existentes.add(chave)
        elif por_dia.get(dia_xp, 0) < LIMITE_LANCAMENTOS_DIA:
            eh_entrada = tipo_tx == ENTRADA
            detalhado = _tem_detalhe(nome_tx, nome_cat)
            pts = (
                XP_LANCAMENTO
                + (XP_BONUS_ENTRADA if eh_entrada else 0)
                + (XP_BONUS_DETALHE if detalhado else 0)
            )
            rotulo_base = "Entrada registrada" if eh_entrada else "Gasto registrado"
            desc = f"{rotulo_base} (+detalhe)" if detalhado else rotulo_base
            if _conceder(db, estado, resultado, chave=chave, tipo="lancamento", pontos=pts,
                         descricao=desc, dia=dia_xp, dia_registro=dia_reg,
                         criado_em=quando, transacao_ref=tid):
                chaves_existentes.add(chave)
                por_dia[dia_xp] = por_dia.get(dia_xp, 0) + 1
                tipos_por_dia.setdefault(dia_xp, set()).add("entrada" if eh_entrada else "saida")

                # Bônus 1: Meta Diária (3 registros no mesmo dia)
                chave_meta = f"meta3:{dia_xp.isoformat()}"
                if por_dia[dia_xp] >= META_DIARIA_QTD and chave_meta not in chaves_existentes:
                    _conceder(
                        db, estado, resultado, chave=chave_meta, tipo="meta", pontos=XP_META_DIARIA,
                        descricao=f"Meta diária: {META_DIARIA_QTD} registros no dia",
                        dia=dia_xp, dia_registro=dia_reg, criado_em=quando,
                    )
                    chaves_existentes.add(chave_meta)

                # Bônus 2: Combo Fluxo Completo (atualizou Entrada + Saída no mesmo dia)
                chave_combo = f"combo_es:{dia_xp.isoformat()}"
                if {"entrada", "saida"}.issubset(tipos_por_dia[dia_xp]) and chave_combo not in chaves_existentes:
                    _conceder(
                        db, estado, resultado, chave=chave_combo, tipo="combo", pontos=XP_COMBO_FLUXO,
                        descricao="Fluxo Completo: Entrada + Saída atualizadas",
                        dia=dia_xp, dia_registro=dia_reg, criado_em=quando,
                    )
                    chaves_existentes.add(chave_combo)
        else:  # passou do limite diário: marca como processado, sem XP (e sem repetir a cada sync)
            _conceder(db, estado, resultado, chave=chave, tipo="limite", pontos=0,
                      descricao="Limite diário de XP atingido", dia=dia_xp, dia_registro=dia_reg,
                      criado_em=quando, transacao_ref=tid)
            chaves_existentes.add(chave)
        processadas += 1

    if processadas and not bootstrap:
        _conceder_streak(db, estado, resultado, hoje, agora)

    perfil.xp_total = estado["xp"]
    perfil.nivel = estado["nivel"]
    perfil.atualizado_em = agora

    # histórico de níveis incompleto? reconstrói do livro-razão
    if (db.scalar(select(func.count()).select_from(XpNivel)) or 0) < estado["nivel"] + 1:
        _reconstruir_niveis(db)
    db.commit()
    return resultado


def sincronizar_xp(db: Session) -> dict:
    """Concede o XP pendente (idempotente). Nunca levanta exceção: falha de XP não pode quebrar o app."""
    with _LOCK:
        try:
            return _sincronizar(db, _agora_utc(), hoje_brt())
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("Falha ao sincronizar XP (o lançamento em si não é afetado)")
            return {"xp": 0, "ganhos": [], "niveis": [], "erro": True}


# --------------------------------------------------------------------------- #
# integridade / reconstrução                                                   #
# --------------------------------------------------------------------------- #
def _reconstruir_niveis(db: Session) -> int:
    """Recria no histórico os níveis que faltarem, a partir do livro-razão. Devolve quantos criou."""
    existentes = set(db.scalars(select(XpNivel.nivel)))
    acumulado, nivel, criados = 0, 0, 0
    eventos = db.execute(select(XpEvento.pontos, XpEvento.criado_em).order_by(XpEvento.id)).all()
    primeiro = eventos[0][1] if eventos else _fmt(_agora_utc())

    def gravar(n: int, total: int, quando: str) -> None:
        nonlocal criados
        if n in existentes:
            return
        info = cat.info_nivel(n)
        db.execute(insert(XpNivel).prefix_with("OR IGNORE").values(
            nivel=n, alcancado_em=quando, xp_total=total,
            classe=info["classe"], titulo=info["titulo"], tema=info["tema"]))
        existentes.add(n)
        criados += 1

    gravar(0, 0, primeiro)
    for pontos, quando in eventos:
        acumulado += pontos
        novo = cat.nivel_por_xp(acumulado)
        for n in range(nivel + 1, novo + 1):
            gravar(n, acumulado, quando)
        nivel = max(nivel, novo)
    return criados


def verificar_integridade(db: Session, reparar: bool = True) -> dict:
    """Confere cadeia de hash, totais e histórico de níveis; corrige o que for CACHE (perfil/níveis)."""
    with _LOCK:
        eventos = db.execute(
            select(XpEvento.id, XpEvento.chave, XpEvento.tipo, XpEvento.pontos, XpEvento.dia,
                   XpEvento.dia_registro, XpEvento.criado_em, XpEvento.xp_total_apos,
                   XpEvento.hash_anterior, XpEvento.hash).order_by(XpEvento.id)
        ).all()
        anterior, acumulado = _HASH_GENESIS, 0
        cadeia_ok = totais_ok = True
        primeiro_erro: Optional[int] = None
        for (eid, chave, tipo, pontos, dia, dia_reg, criado, total_apos, h_ant, h) in eventos:
            esperado = _hash_evento(anterior, chave, tipo, pontos, dia, dia_reg, criado)
            if h_ant != anterior or h != esperado:
                cadeia_ok = False
                primeiro_erro = primeiro_erro or eid
            acumulado += pontos
            if total_apos != acumulado:
                totais_ok = False
                primeiro_erro = primeiro_erro or eid
            anterior = h

        perfil = db.get(XpPerfil, 1)
        nivel = cat.nivel_por_xp(acumulado)
        perfil_corrigido = False
        niveis_criados = 0
        if reparar:
            if perfil is None:
                perfil = XpPerfil(id=1, xp_total=acumulado, nivel=nivel, atualizado_em=_fmt(_agora_utc()))
                db.add(perfil)
                perfil_corrigido = True
            elif perfil.xp_total != acumulado or perfil.nivel != nivel:
                perfil.xp_total, perfil.nivel = acumulado, nivel
                perfil.atualizado_em = _fmt(_agora_utc())
                perfil_corrigido = True
            niveis_criados = _reconstruir_niveis(db)
            db.commit()
        resultado = {
            "ok": cadeia_ok and totais_ok,
            "eventos": len(eventos), "xp_total": acumulado, "nivel": nivel,
            "cadeia_ok": cadeia_ok, "totais_ok": totais_ok, "primeiro_erro_id": primeiro_erro,
            "perfil_corrigido": perfil_corrigido, "niveis_reconstruidos": niveis_criados,
        }
        _ultima_verificacao.clear()
        _ultima_verificacao.update(resultado)
        if not resultado["ok"]:
            log.error("XP: livro-razão com inconsistência: %s", resultado)
        return resultado


# --------------------------------------------------------------------------- #
# leitura                                                                      #
# --------------------------------------------------------------------------- #
def montar_perfil(db: Session) -> dict:
    hoje = hoje_brt()
    estado = _ler_estado(db)
    xp, nivel = estado["xp"], estado["nivel"]
    atual, melhor, dias_streak = _streaks(db, hoje)
    base = cat.LIMIARES[nivel]
    proximo = cat.LIMIARES[nivel + 1] if nivel < cat.NIVEL_MAX else None
    no_nivel = xp - base
    faixa = (proximo - base) if proximo else 1

    ev_hoje = db.execute(
        select(XpEvento.chave, XpEvento.tipo, XpEvento.descricao)
        .where(XpEvento.dia == hoje)
    ).all()
    usados = sum(1 for _, tp, _ in ev_hoje if tp == "lancamento")
    chaves_hoje = {ch for ch, _, _ in ev_hoje}
    tem_entrada_hoje = any(tp == "lancamento" and desc.startswith("Entrada") for _, tp, desc in ev_hoje)
    tem_saida_hoje = any(tp == "lancamento" and not desc.startswith("Entrada") for _, tp, desc in ev_hoje)

    xp_hoje = db.scalar(select(func.coalesce(func.sum(XpEvento.pontos), 0))
                        .where(XpEvento.dia_registro == hoje)) or 0
    total_eventos = db.scalar(select(func.count()).select_from(XpEvento)) or 0

    prox_streak_pts = XP_STREAK_BASE + XP_STREAK_POR_DIA * min(
        (atual if hoje in dias_streak else atual + 1), STREAK_DIAS_MAX_BONUS
    )
    missoes_hoje = [
        {
            "id": "checkin",
            "titulo": "Check-in & Sequência Diária",
            "detalhe": f"Registre ao menos 1 movimentação hoje ({atual}d seguidos)",
            "xp": prox_streak_pts,
            "concluida": hoje in dias_streak,
            "progresso": "1/1" if hoje in dias_streak else "0/1",
        },
        {
            "id": "meta3",
            "titulo": f"Meta Diária ({META_DIARIA_QTD} registros)",
            "detalhe": "Anote 3 gastos ou entradas do seu dia",
            "xp": XP_META_DIARIA,
            "concluida": f"meta3:{hoje.isoformat()}" in chaves_hoje or usados >= META_DIARIA_QTD,
            "progresso": f"{min(usados, META_DIARIA_QTD)}/{META_DIARIA_QTD}",
        },
        {
            "id": "combo_es",
            "titulo": "Fluxo Completo (Entrada + Saída)",
            "detalhe": "Atualize tanto uma receita quanto uma despesa no mesmo dia",
            "xp": XP_COMBO_FLUXO,
            "concluida": f"combo_es:{hoje.isoformat()}" in chaves_hoje or (tem_entrada_hoje and tem_saida_hoje),
            "progresso": f"{int(tem_entrada_hoje) + int(tem_saida_hoje)}/2",
        },
        {
            "id": "fatura",
            "titulo": "Guardião da Fatura",
            "detalhe": "Pague a fatura atual do cartão de crédito quando fechar",
            "xp": XP_FATURA_PAGA,
            "concluida": any(tp == "fatura" for _, tp, _ in ev_hoje),
            "progresso": "Bônus de Ciclo",
        },
    ]

    return {
        **cat.info_nivel(nivel),
        "nivel_max": cat.NIVEL_MAX,
        "xp_total": xp,
        "xp_base_nivel": base,
        "xp_proximo_nivel": proximo,
        "xp_no_nivel": no_nivel,
        "xp_faixa_nivel": faixa,
        "xp_faltando": (proximo - xp) if proximo else 0,
        "progresso_pct": 100.0 if proximo is None else round(100 * no_nivel / faixa, 1),
        "proxima_classe": cat.proxima_classe(nivel),
        "proximo_titulo": cat.titulo_do_nivel(nivel + 1) if nivel < cat.NIVEL_MAX else None,
        "streak_atual": atual,
        "melhor_streak": melhor,
        "checkin_hoje": hoje in dias_streak,
        "xp_hoje": int(xp_hoje),
        "lancamentos_com_xp_hoje": int(usados),
        "limite_lancamentos_dia": LIMITE_LANCAMENTOS_DIA,
        "lancamentos_restantes_hoje": max(0, LIMITE_LANCAMENTOS_DIA - int(usados)),
        "missoes_hoje": missoes_hoje,
        "regras_xp": {
            "gasto": XP_LANCAMENTO,
            "entrada": XP_LANCAMENTO + XP_BONUS_ENTRADA,
            "bonus_detalhe": XP_BONUS_DETALHE,
            "meta_diaria": XP_META_DIARIA,
            "combo_fluxo": XP_COMBO_FLUXO,
            "fatura_paga": XP_FATURA_PAGA,
            "limite_dia": LIMITE_LANCAMENTOS_DIA,
        },
        "eventos_registrados": total_eventos,
        "integridade_ok": _ultima_verificacao.get("ok", True),
    }


def resumo_para_cabecalho(db: Session, resultado: dict) -> Optional[dict]:
    """Versão compacta (cabe num header HTTP) do que acabou de acontecer."""
    if not resultado.get("ganhos") and not resultado.get("niveis"):
        return None
    p = montar_perfil(db)
    niveis = resultado["niveis"]
    return {
        "xp": resultado["xp"],
        "ganhos": resultado["ganhos"][:8],
        "niveis": niveis[-3:],
        "total_niveis": len(niveis),
        "perfil": {k: p[k] for k in (
            "nivel", "classe", "titulo", "emoji", "cor", "tema", "xp_total", "progresso_pct",
            "xp_no_nivel", "xp_faixa_nivel", "xp_proximo_nivel", "xp_base_nivel",
            "streak_atual", "xp_hoje", "lancamentos_restantes_hoje")},
    }


# --------------------------------------------------------------------------- #
# API                                                                          #
# --------------------------------------------------------------------------- #
xp_router = APIRouter(prefix="/api/v1/xp", tags=["XP e Níveis"], dependencies=[Depends(exigir_login)])


@xp_router.get("/perfil")
def get_perfil(db: Session = Depends(get_db)):
    """Nível, classe, título, barra de progresso, sequência diária e missões do dia."""
    sincronizar_xp(db)
    return montar_perfil(db)


@xp_router.get("/niveis")
def get_niveis(db: Session = Depends(get_db)):
    """Histórico permanente de level-ups (do mais recente para o mais antigo)."""
    linhas = db.scalars(select(XpNivel).order_by(XpNivel.nivel.desc()).limit(250)).all()
    return [{"nivel": n.nivel, "alcancado_em": n.alcancado_em, "xp_total": n.xp_total,
             "classe": n.classe, "titulo": n.titulo, "tema": n.tema,
             "emoji": cat.tema_do_nivel(n.nivel)["emoji"], "cor": cat.tema_do_nivel(n.nivel)["cor"]}
            for n in linhas]


@xp_router.get("/eventos")
def get_eventos(limite: int = Query(40, ge=1, le=200), db: Session = Depends(get_db)):
    """Últimos ganhos de XP (livro-razão), sem os registros de 0 XP."""
    linhas = db.scalars(select(XpEvento).where(XpEvento.pontos > 0)
                        .order_by(XpEvento.id.desc()).limit(limite)).all()
    return [{"id": e.id, "tipo": e.tipo, "pontos": e.pontos, "descricao": e.descricao,
             "dia": e.dia.isoformat(), "criado_em": e.criado_em, "nivel_apos": e.nivel_apos}
            for e in linhas]


@xp_router.get("/catalogo")
def get_catalogo():
    """Todos os temas, classes e faixas de nível (0–1001)."""
    return {"nivel_max": cat.NIVEL_MAX, "temas": cat.catalogo()}


@xp_router.post("/verificar")
def post_verificar(db: Session = Depends(get_db)):
    """Confere a cadeia de hash do livro-razão e reconstrói perfil/histórico de níveis se preciso."""
    sincronizar_xp(db)
    return verificar_integridade(db, reparar=True)
