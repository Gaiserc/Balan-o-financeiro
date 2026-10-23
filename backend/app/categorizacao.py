"""Categorias padrão e classificação automática por palavras-chave."""
from __future__ import annotations

import re
import unicodedata

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .models import ENTRADA, SAIDA, Categoria, Conta, CreditCard, Transacao, UserSettings

CATEGORIA_PADRAO_SAIDA = "Outros"
CATEGORIA_PADRAO_ENTRADA = "Outras entradas"

# (nome, tipo, cor, palavras-chave)
CATEGORIAS_INICIAIS = [
    ("Alimentação", SAIDA, "#f97316",
     "mercado,supermercado,padaria,ifood,rappi,restaurante,lanchonete,acougue,hortifruti,pizzaria,"
     "burger,mcdonalds,subway,cafe,sorveteria,atacadao,assai,carrefour,extra"),
    ("Transporte", SAIDA, "#3b82f6",
     "uber,99,99pop,posto,combustivel,gasolina,estacionamento,pedagio,sem parar,metro,onibus,bilhete unico"),
    ("Moradia", SAIDA, "#8b5cf6",
     "aluguel,condominio,energia,luz,enel,cemig,agua,sabesp,gas,internet,claro,vivo,tim,oi"),
    ("Assinaturas", SAIDA, "#ec4899",
     "netflix,spotify,prime,amazon prime,disney,hbo,max,youtube,globoplay,deezer,icloud,google one"),
    ("Saúde", SAIDA, "#10b981",
     "farmacia,drogaria,droga raia,drogasil,pague menos,medico,hospital,clinica,dentista,plano de saude,unimed"),
    ("Lazer", SAIDA, "#eab308", "cinema,ingresso,bar,show,viagem,hotel,airbnb,steam,playstation,xbox"),
    ("Compras", SAIDA, "#06b6d4",
     "amazon,mercado livre,shopee,magalu,magazine luiza,americanas,shein,aliexpress,renner,riachuelo,zara"),
    ("Educação", SAIDA, "#6366f1", "escola,faculdade,curso,udemy,alura,livraria,mensalidade"),
    (CATEGORIA_PADRAO_SAIDA, SAIDA, "#64748b", ""),
    ("Salário", ENTRADA, "#22c55e", "salario,folha de pagamento,holerite,proventos,13o"),
    (CATEGORIA_PADRAO_ENTRADA, ENTRADA, "#14b8a6", ""),
]


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e sem espaços repetidos."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento.lower()).strip()


def semear(db: Session) -> None:
    """Cria categorias padrão, conta principal e cartão de crédito inicial na primeira execução."""
    if db.scalar(select(Categoria.id).limit(1)) is None:
        for nome, tipo, cor, palavras in CATEGORIAS_INICIAIS:
            db.add(Categoria(nome=nome, tipo=tipo, cor=cor, palavras_chave=palavras))
    if db.scalar(select(Conta.id).limit(1)) is None:
        db.add(Conta())
    cartao_id = db.scalar(select(CreditCard.id).order_by(CreditCard.id).limit(1))
    if cartao_id is None:
        cartao = CreditCard(
            nome="Cartão Principal",
            limite_total_centavos=500_000,  # R$ 5.000,00
            dia_fechamento=25,
            dia_vencimento=5,
        )
        db.add(cartao)
        db.flush()
        cartao_id = cartao.id
    # Sincroniza transações antigas marcadas como 'Cartão de Crédito' mas sem credit_card_id
    db.execute(
        update(Transacao)
        .where(
            Transacao.metodo_pagamento == "Cartão de Crédito",
            Transacao.credit_card_id.is_(None),
        )
        .values(credit_card_id=cartao_id)
    )
    if db.get(UserSettings, 1) is None:
        db.add(UserSettings(id=1))
    db.commit()


class Classificador:
    """Carrega as categorias uma vez e classifica vários textos (útil em lote)."""

    def __init__(self, db: Session):
        cats = db.scalars(select(Categoria)).all()
        self._padrao: dict[str, int | None] = {ENTRADA: None, SAIDA: None}
        self._regras: dict[str, list[tuple[re.Pattern, int]]] = {ENTRADA: [], SAIDA: []}
        for c in cats:
            if c.tipo == ENTRADA and c.nome == CATEGORIA_PADRAO_ENTRADA:
                self._padrao[ENTRADA] = c.id
            if c.tipo == SAIDA and c.nome == CATEGORIA_PADRAO_SAIDA:
                self._padrao[SAIDA] = c.id
            for kw in filter(None, (normalizar(k) for k in c.palavras_chave.split(","))):
                padrao = re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])")
                self._regras[c.tipo].append((padrao, c.id))

    def categoria_para(self, texto: str, tipo: str) -> int | None:
        alvo = normalizar(texto)
        for padrao, cat_id in self._regras[tipo]:
            if padrao.search(alvo):
                return cat_id
        return self._padrao[tipo]
