"""Rotas da API."""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import tempfile
from collections import Counter
from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from . import schemas
from .auth import exigir_login
from .categorizacao import Classificador, normalizar
from .database import DB_PATH, get_db
from .importador import ExtratoInvalido, ler_extrato
from .models import ENTRADA, SAIDA, Categoria, Conta, CreditCard, Recorrencia, Transacao
from .parser_texto import TextoNaoReconhecido, interpretar_texto
from .recorrencias import processar_recorrencias
from .schemas import reais_para_centavos
from .stats import calcular_economia_dinamica

# Tudo em /api (exceto /api/auth/login) exige login
router = APIRouter(prefix="/api", dependencies=[Depends(exigir_login)])

MAX_UPLOAD = 5 * 1024 * 1024
_RE_LINHA_SALDO = re.compile(r"^\s*saldo\b", re.I)


# ----------------------------- helpers ------------------------------------- #
def _transacao_out(t: Transacao) -> schemas.TransacaoOut:
    return schemas.TransacaoOut(
        id=t.id, tipo=t.tipo, valor=t.valor, nome=t.nome, categoria_id=t.categoria_id,
        categoria=t.categoria.nome if t.categoria else None,
        cor=t.categoria.cor if t.categoria else None,
        data=t.data, origem=t.origem,
        metodo_pagamento="Cartão de Crédito" if t.credit_card_id else (t.metodo_pagamento or "Pix/Débito"),
        credit_card_id=t.credit_card_id,
        fatura_paga=bool(t.fatura_paga),
        parcela_atual=t.parcela_atual,
        total_parcelas=t.total_parcelas,
        grupo_parcelamento=t.grupo_parcelamento,
    )


def _resolver_cartao(db: Session, tipo: str, metodo: str, credit_card_id: int | None) -> tuple[str, str, int | None]:
    """Se vinculada a um cartão (ou método 'Cartão de Crédito'), garante consistência como despesa de fatura."""
    if credit_card_id is not None:
        cartao = db.get(CreditCard, credit_card_id)
        if cartao is None:
            raise HTTPException(422, "Cartão de crédito informado não existe.")
        return SAIDA, "Cartão de Crédito", cartao.id
    if tipo == SAIDA and metodo == "Cartão de Crédito":
        from .credit_card import obter_ou_criar_cartao_padrao
        return SAIDA, "Cartão de Crédito", obter_ou_criar_cartao_padrao(db).id
    return tipo, metodo, None


def _intervalo_mes(mes: str | None) -> tuple[str, date, date]:
    """'2026-10' -> ('2026-10', 2026-10-01, 2026-11-01)."""
    if mes is None:
        hoje = date.today()
        ano, m = hoje.year, hoje.month
    else:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
            raise HTTPException(422, "Use o formato AAAA-MM no parâmetro 'mes'.")
        ano, m = int(mes[:4]), int(mes[5:])
    inicio = date(ano, m, 1)
    fim = date(ano + (m == 12), 1 if m == 12 else m + 1, 1)
    return f"{ano:04d}-{m:02d}", inicio, fim


def _categoria_ou_422(db: Session, categoria_id: int | None, tipo: str) -> None:
    if categoria_id is None:
        return
    cat = db.get(Categoria, categoria_id)
    if cat is None or cat.tipo != tipo:
        raise HTTPException(422, "Categoria inexistente ou de outro tipo (entrada/saída).")


def _hash(*partes: object) -> str:
    return hashlib.sha1("|".join(map(str, partes)).encode()).hexdigest()


# ----------------------------- categorias ---------------------------------- #
@router.get("/categorias", response_model=list[schemas.CategoriaOut])
def listar_categorias(db: Session = Depends(get_db)):
    return db.scalars(select(Categoria).order_by(Categoria.tipo.desc(), Categoria.id)).all()


@router.post("/categorias", response_model=schemas.CategoriaOut, status_code=201)
def criar_categoria(dados: schemas.CategoriaIn, db: Session = Depends(get_db)):
    palavras = ",".join(filter(None, (normalizar(p) for p in dados.palavras_chave.split(","))))
    cat = Categoria(nome=dados.nome.strip(), tipo=dados.tipo, cor=dados.cor, palavras_chave=palavras)
    if db.scalar(select(Categoria.id).where(Categoria.nome == cat.nome, Categoria.tipo == cat.tipo)):
        raise HTTPException(409, "Já existe uma categoria com esse nome.")
    db.add(cat)
    db.commit()
    return cat


# ----------------------------- transações ---------------------------------- #
@router.get("/transacoes", response_model=list[schemas.TransacaoOut])
def listar_transacoes(
    mes: str | None = None, limite: int = Query(100, le=500), db: Session = Depends(get_db)
):
    _, inicio, fim = _intervalo_mes(mes)
    q = (select(Transacao).where(Transacao.data >= inicio, Transacao.data < fim)
         .order_by(Transacao.data.desc(), Transacao.id.desc()).limit(limite))
    return [_transacao_out(t) for t in db.scalars(q)]


@router.post("/transacoes", response_model=schemas.TransacaoOut, status_code=201)
def criar_transacao(dados: schemas.TransacaoIn, db: Session = Depends(get_db)):
    """Lançamento manual rápido. Só `tipo` e `valor` são obrigatórios."""
    _categoria_ou_422(db, dados.categoria_id, dados.tipo)
    categoria_id = dados.categoria_id
    nome = (dados.nome or "").strip()
    if categoria_id is None:
        categoria_id = Classificador(db).categoria_para(nome, dados.tipo)
    if not nome:
        cat = db.get(Categoria, categoria_id) if categoria_id else None
        nome = cat.nome if cat else ("Entrada" if dados.tipo == ENTRADA else "Saída")

    data = dados.data or date.today()
    centavos = reais_para_centavos(dados.valor)
    metodo = (dados.metodo_pagamento or "Pix/Débito").strip() or "Pix/Débito"
    tipo_final, metodo_final, cc_id = _resolver_cartao(db, dados.tipo, metodo, dados.credit_card_id)
    parcelas = int(dados.parcelas or 1)

    if parcelas > 1 and cc_id is None:
        raise HTTPException(422, "O parcelamento está disponível apenas para compras no Cartão de Crédito.")

    if cc_id is not None and parcelas > 1:
        from .credit_card import criar_lancamentos_cartao, obter_ou_criar_cartao_padrao
        cartao_obj = obter_ou_criar_cartao_padrao(db, cc_id)
        criadas = criar_lancamentos_cartao(
            db,
            cartao=cartao_obj,
            valor_total_centavos=centavos,
            nome_base=nome,
            categoria_id=categoria_id,
            data_compra=data,
            parcelas=parcelas,
        )
        db.commit()
        db.refresh(criadas[0])
        return _transacao_out(criadas[0])

    rec = None
    if dados.recorrente:
        rec = Recorrencia(
            nome=nome, tipo=dados.tipo, valor_centavos=centavos, categoria_id=categoria_id,
            dia_do_mes=data.day, data_inicio=data, gerado_ate=data,  # este lançamento é o 1º
        )
        db.add(rec)
        db.flush()
    t = Transacao(
        tipo=tipo_final, valor_centavos=centavos, nome=nome, categoria_id=categoria_id, data=data,
        origem="manual", metodo_pagamento=metodo_final, credit_card_id=cc_id,
        recorrencia_id=rec.id if rec else None,
    )
    db.add(t)
    db.commit()
    return _transacao_out(t)


@router.delete("/transacoes/{transacao_id}", status_code=204)
def apagar_transacao(
    transacao_id: int,
    todas_parcelas: bool = Query(False),
    db: Session = Depends(get_db),
):
    t = db.get(Transacao, transacao_id)
    if t is None:
        raise HTTPException(404, "Lançamento não encontrado.")
    if todas_parcelas and t.grupo_parcelamento:
        irmas = db.scalars(
            select(Transacao).where(
                Transacao.grupo_parcelamento == t.grupo_parcelamento,
                (Transacao.fatura_paga.is_(False)) | (Transacao.id == t.id),
            )
        ).all()
        for p in irmas:
            db.delete(p)
    else:
        db.delete(t)
    db.commit()


# ----------------------------- automação: texto ---------------------------- #
@router.post("/automacao/texto", response_model=schemas.TextoOut)
def ler_texto(dados: schemas.TextoIn, db: Session = Depends(get_db)):
    """Cola um comprovante de Pix / SMS de cartão e registra sem preencher nada."""
    try:
        r = interpretar_texto(dados.texto)
    except TextoNaoReconhecido as e:
        raise HTTPException(422, str(e))

    categoria_id = Classificador(db).categoria_para(r.nome + " " + dados.texto, r.tipo)
    saida = schemas.TextoOut(
        tipo=r.tipo, valor=r.valor_centavos / 100, nome=r.nome, data=r.data,
        categoria_id=categoria_id, confianca=r.confianca, avisos=r.avisos,
    )
    if not dados.registrar:
        return saida

    h = _hash("texto", normalizar(dados.texto))
    if db.scalar(select(Transacao.id).where(Transacao.hash_externo == h)):
        raise HTTPException(409, "Esse texto já foi registrado antes.")
    tipo_final, metodo_final, cc_id = _resolver_cartao(db, r.tipo, r.metodo_pagamento, None)
    t = Transacao(
        tipo=tipo_final, valor_centavos=r.valor_centavos, nome=r.nome, categoria_id=categoria_id,
        data=r.data, origem="texto", metodo_pagamento=metodo_final, credit_card_id=cc_id, hash_externo=h,
    )
    db.add(t)
    db.commit()
    saida.transacao = _transacao_out(t)
    return saida


# ----------------------------- automação: extrato -------------------------- #
@router.post("/automacao/importar", response_model=schemas.ImportacaoOut)
async def importar_extrato(
    arquivo: UploadFile = File(...),
    cartao: bool = Query(False, description="Fatura de cartão: valores positivos são gastos"),
    db: Session = Depends(get_db),
):
    """Importa OFX/CSV, classifica em lote e ignora linhas já importadas."""
    conteudo = await arquivo.read(MAX_UPLOAD + 1)
    if len(conteudo) > MAX_UPLOAD:
        raise HTTPException(413, "Arquivo maior que 5 MB.")
    try:
        linhas = ler_extrato(arquivo.filename or "", conteudo, invertido=cartao)
    except ExtratoInvalido as e:
        raise HTTPException(422, str(e))

    classificador = Classificador(db)
    vistos: Counter[str] = Counter()
    candidatas = []
    ignoradas = 0
    for l in linhas:
        if _RE_LINHA_SALDO.match(l.descricao):
            ignoradas += 1
            continue
        base = _hash("import", l.data, l.valor_centavos, l.tipo, normalizar(l.descricao))
        vistos[base] += 1  # 2 compras idênticas no mesmo dia continuam sendo 2
        candidatas.append((_hash(base, vistos[base]), l))

    existentes: set[str] = set()
    hashes = [h for h, _ in candidatas]
    for i in range(0, len(hashes), 500):  # limite de variáveis do SQLite
        existentes.update(db.scalars(
            select(Transacao.hash_externo).where(Transacao.hash_externo.in_(hashes[i:i + 500]))))

    importadas = duplicadas = sem_categoria = 0
    ent = sai = 0
    for h, l in candidatas:
        if h in existentes:
            duplicadas += 1
            continue
        cat_id = classificador.categoria_para(l.descricao, l.tipo)
        cat_padrao = db.get(Categoria, cat_id) if cat_id else None
        if cat_padrao is None or not cat_padrao.palavras_chave:
            sem_categoria += 1
        eh_cartao = bool(cartao and l.tipo == SAIDA)
        _, metodo_imp, cc_id = _resolver_cartao(
            db, l.tipo, "Cartão de Crédito" if eh_cartao else "Pix/Débito", None
        )
        db.add(Transacao(
            tipo=l.tipo, valor_centavos=l.valor_centavos, nome=l.descricao[:120], categoria_id=cat_id,
            data=l.data, origem="importacao",
            metodo_pagamento=metodo_imp, credit_card_id=cc_id,
            hash_externo=h,
        ))
        importadas += 1
        if l.tipo == ENTRADA:
            ent += l.valor_centavos
        else:
            sai += l.valor_centavos
    db.commit()
    return schemas.ImportacaoOut(
        importadas=importadas, duplicadas=duplicadas, ignoradas=ignoradas,
        sem_categoria=sem_categoria, total_entradas=ent / 100, total_saidas=sai / 100,
    )


# ----------------------------- recorrências -------------------------------- #
def _recorrencia_out(r: Recorrencia) -> schemas.RecorrenciaOut:
    return schemas.RecorrenciaOut(
        id=r.id, nome=r.nome, tipo=r.tipo, valor=r.valor, categoria_id=r.categoria_id,
        categoria=r.categoria.nome if r.categoria else None,
        dia_do_mes=r.dia_do_mes, ativa=r.ativa,
    )


@router.get("/recorrencias", response_model=list[schemas.RecorrenciaOut])
def listar_recorrencias(db: Session = Depends(get_db)):
    processar_recorrencias(db)
    return [_recorrencia_out(r) for r in db.scalars(select(Recorrencia).order_by(Recorrencia.nome))]


@router.post("/recorrencias", response_model=schemas.RecorrenciaOut, status_code=201)
def criar_recorrencia(dados: schemas.RecorrenciaIn, db: Session = Depends(get_db)):
    _categoria_ou_422(db, dados.categoria_id, dados.tipo)
    categoria_id = dados.categoria_id or Classificador(db).categoria_para(dados.nome, dados.tipo)
    r = Recorrencia(
        nome=dados.nome.strip(), tipo=dados.tipo, valor_centavos=reais_para_centavos(dados.valor),
        categoria_id=categoria_id, dia_do_mes=dados.dia_do_mes,
        data_inicio=dados.data_inicio or date.today(),
    )
    db.add(r)
    db.commit()
    processar_recorrencias(db)  # já lança se o dia deste mês já passou
    db.refresh(r)
    return _recorrencia_out(r)


@router.patch("/recorrencias/{rec_id}", response_model=schemas.RecorrenciaOut)
def editar_recorrencia(rec_id: int, dados: schemas.RecorrenciaPatch, db: Session = Depends(get_db)):
    r = db.get(Recorrencia, rec_id)
    if r is None:
        raise HTTPException(404, "Recorrência não encontrada.")
    if dados.ativa is not None:
        r.ativa = dados.ativa
        if dados.ativa:  # ao reativar não gera os meses em que ficou pausada
            hoje = date.today()
            r.gerado_ate = max(r.gerado_ate or date.min, hoje.replace(day=1) - timedelta(days=1))
    if dados.valor is not None:
        r.valor_centavos = reais_para_centavos(dados.valor)
    if dados.dia_do_mes is not None:
        r.dia_do_mes = dados.dia_do_mes
    db.commit()
    processar_recorrencias(db)
    db.refresh(r)
    return _recorrencia_out(r)


@router.delete("/recorrencias/{rec_id}", status_code=204)
def apagar_recorrencia(rec_id: int, db: Session = Depends(get_db)):
    """Remove a regra; os lançamentos já feitos continuam no histórico."""
    r = db.get(Recorrencia, rec_id)
    if r is None:
        raise HTTPException(404, "Recorrência não encontrada.")
    db.delete(r)
    db.commit()


# ----------------------------- conta / dashboard --------------------------- #
@router.get("/conta", response_model=schemas.ContaOut)
def ver_conta(db: Session = Depends(get_db)):
    return schemas.ContaOut(saldo_inicial=db.scalars(select(Conta)).first().saldo_inicial_centavos / 100)


@router.put("/conta", response_model=schemas.ContaOut)
def definir_saldo_inicial(dados: schemas.ContaIn, db: Session = Depends(get_db)):
    conta = db.scalars(select(Conta)).first()
    conta.saldo_inicial_centavos = reais_para_centavos(dados.saldo_inicial)
    db.commit()
    return schemas.ContaOut(saldo_inicial=dados.saldo_inicial)


@router.get("/dashboard", response_model=schemas.DashboardOut)
def dashboard(mes: str | None = None, db: Session = Depends(get_db)):
    processar_recorrencias(db)
    rotulo, inicio, fim = _intervalo_mes(mes)

    saldo_inicial = sum(db.scalars(select(Conta.saldo_inicial_centavos)))
    # No saldo da conta principal, compras no cartão (credit_card_id != None) só descontam
    # através da transação 'Pagamento de Fatura' (credit_card_id == None) para não descontar 2x
    liquido_anterior = int(db.scalar(
        select(func.coalesce(func.sum(case(
            (Transacao.tipo == ENTRADA, Transacao.valor_centavos),
            (Transacao.credit_card_id.is_(None), -Transacao.valor_centavos),
            else_=0,
        )), 0))
        .where(Transacao.data < inicio)
    ) or 0)
    entradas = int(db.scalar(
        select(func.coalesce(func.sum(Transacao.valor_centavos), 0))
        .where(Transacao.tipo == ENTRADA, Transacao.data >= inicio, Transacao.data < fim)
    ) or 0)
    saidas_conta_mes = int(db.scalar(
        select(func.coalesce(func.sum(Transacao.valor_centavos), 0))
        .where(
            Transacao.tipo == SAIDA,
            Transacao.credit_card_id.is_(None),
            Transacao.data >= inicio,
            Transacao.data < fim,
        )
    ) or 0)
    por_cat = db.execute(
        select(Categoria.id, func.coalesce(Categoria.nome, "Sem categoria"),
               func.coalesce(Categoria.cor, "#64748b"), func.sum(Transacao.valor_centavos))
        .select_from(Transacao).outerjoin(Categoria, Transacao.categoria_id == Categoria.id)
        .where(
            Transacao.tipo == SAIDA,
            Transacao.origem != "pagamento_fatura",
            Transacao.data >= inicio,
            Transacao.data < fim,
        )
        .group_by(Categoria.id).order_by(func.sum(Transacao.valor_centavos).desc())
    ).all()
    gasto = sum((r[3] or 0) for r in por_cat)

    saldo_contas = saldo_inicial + liquido_anterior
    o_que_tenho = saldo_contas + entradas
    sobra = o_que_tenho - saidas_conta_mes
    ultimas = db.scalars(
        select(Transacao).where(Transacao.data >= inicio, Transacao.data < fim)
        .order_by(Transacao.data.desc(), Transacao.id.desc()).limit(15)
    ).all()
    economia_din = calcular_economia_dinamica(
        db, inicio.year, inicio.month, saldo_contas_centavos=saldo_contas
    )
    return schemas.DashboardOut(
        mes=rotulo, saldo_contas=saldo_contas / 100, entradas_mes=entradas / 100,
        o_que_tenho=o_que_tenho / 100, gasto_total=gasto / 100, sobra=sobra / 100,
        status="positivo" if sobra >= 0 else "negativo",
        por_categoria=[
            schemas.GastoCategoria(
                categoria_id=cid, categoria=nome, cor=cor, total=total / 100,
                percentual=round(total * 100 / gasto, 1) if gasto else 0)
            for cid, nome, cor, total in por_cat
        ],
        ultimas=[_transacao_out(t) for t in ultimas],
        economia=economia_din,
    )


# ----------------------------- backup -------------------------------------- #
@router.get("/backup")
def baixar_backup():
    """Baixa uma cópia consistente do banco (usa a API de backup do SQLite, segura com o app em uso)."""
    fd, caminho = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    origem, destino = sqlite3.connect(DB_PATH), sqlite3.connect(caminho)
    try:
        origem.backup(destino)
    finally:
        destino.close()
        origem.close()
    return FileResponse(
        caminho, media_type="application/octet-stream", filename=f"banco-{date.today():%Y-%m-%d}.db",
        background=BackgroundTask(os.remove, caminho),
    )
