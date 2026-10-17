"""Categorias padrão e classificação automática por palavras-chave."""
from __future__ import annotations

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ENTRADA, SAIDA, Categoria, Conta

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
    """Cria categorias padrão e a conta principal na primeira execução."""
    if db.scalar(select(Categoria.id).limit(1)) is None:
        for nome, tipo, cor, palavras in CATEGORIAS_INICIAIS:
            db.add(Categoria(nome=nome, tipo=tipo, cor=cor, palavras_chave=palavras))
    if db.scalar(select(Conta.id).limit(1)) is None:
        db.add(Conta())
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
