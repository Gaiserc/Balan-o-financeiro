"""Leitor de texto (Pix / SMS / notificação de cartão) baseado em Regex.

`interpretar_texto()` recebe o texto colado e devolve valor, tipo, estabelecimento
(ou pessoa) e data. Nenhuma dependência externa; é uma função pura e fácil de testar.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from .models import ENTRADA, SAIDA

# --------------------------------------------------------------------------- #
# Valor monetário
# --------------------------------------------------------------------------- #
# aceita: 1.234,56 | 1234,56 | 50,00 | 50 | 10.50 | 1.500
_NUM = r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+\.\d{2}(?!\d)|\d+(?:,\d{1,2})?"
_RE_VALOR_RS = re.compile(rf"(?<![A-Za-z])(?:R\$|RS|BRL)\s*(?P<num>{_NUM})", re.I)
_RE_VALOR_ROTULO = re.compile(rf"\bvalor\b[^\d\n]{{0,15}}(?P<num>\d+(?:\.\d{{3}})*,\d{{2}})", re.I)
# valores que NÃO são o da transação (saldo, limite, tarifa...)
_RE_CTX_IGNORAR = re.compile(r"(saldo|limite|tarifa|iof|dispon\w*)\W*\w{0,12}\W*$", re.I)
_RE_CTX_VALOR = re.compile(r"\bvalor\W*(?:\w+\W+){0,3}$", re.I)


def para_centavos(num: str) -> int:
    """'1.234,56' -> 123456 | '10.50' -> 1050 | '1.500' -> 150000."""
    num = num.strip()
    if "," in num:
        num = num.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", num):
        num = num.replace(".", "")
    try:
        return int((Decimal(num) * 100).to_integral_value())
    except InvalidOperation as exc:
        raise ValueError(f"Valor inválido: {num!r}") from exc


def _extrair_valor(texto: str) -> tuple[int, re.Match] | None:
    candidatos: list[tuple[int, re.Match, str]] = []
    for m in _RE_VALOR_RS.finditer(texto):
        contexto = texto[max(0, m.start() - 25): m.start()]
        centavos = para_centavos(m.group("num"))
        if centavos <= 0 or _RE_CTX_IGNORAR.search(contexto):
            continue
        candidatos.append((centavos, m, contexto))

    if candidatos:
        # prefere o que vem logo depois de "Valor"; senão o primeiro
        for centavos, m, contexto in candidatos:
            if _RE_CTX_VALOR.search(contexto):
                return centavos, m
        return candidatos[0][0], candidatos[0][1]

    # sem "R$": "Valor: 50,00"
    m = _RE_VALOR_ROTULO.search(texto)
    if m:
        centavos = para_centavos(m.group("num"))
        if centavos > 0:
            return centavos, m
    return None


# --------------------------------------------------------------------------- #
# Tipo (entrada x saída)
# --------------------------------------------------------------------------- #
_RE_ENTRADA = re.compile(r"\b(recebeu|recebid[oa]s?|recebemos|cr[eé]dito|dep[oó]sito|estorno|reembolso)\b", re.I)
_RE_SAIDA_FORTE = re.compile(
    r"\b(enviou|enviad[oa]s?|pagou|pago|compra|d[eé]bito|debitad[oa]|transferiu|saque|"
    r"paguei|transfer[eê]ncia enviada)\b", re.I)
_RE_SAIDA_FRACA = re.compile(r"\b(pagamento|pix|boleto|fatura)\b", re.I)


def _detectar_tipo(texto: str) -> tuple[str, bool]:
    """Retorna (tipo, certeza). Na dúvida assume saída (foco em despesas)."""
    ent, sai = _RE_ENTRADA.search(texto), _RE_SAIDA_FORTE.search(texto)
    if ent and sai:
        return (ENTRADA, True) if ent.start() < sai.start() else (SAIDA, True)
    if ent:
        return ENTRADA, True
    if sai:
        return SAIDA, True
    return SAIDA, bool(_RE_SAIDA_FRACA.search(texto))


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
_MESES = {m: i for i, m in enumerate(
    ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"], 1)}
_RE_DATA_NUM = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])")
_RE_DATA_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_RE_DATA_EXTENSO = re.compile(
    r"(?<!\d)(\d{1,2})\s+(?:de\s+)?(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-zç]*\.?"
    r"(?:\s+(?:de\s+)?(\d{4}))?", re.I)


def _montar_data(dia: int, mes: int, ano: int | None, hoje: date) -> date | None:
    try:
        if ano is None:
            d = date(hoje.year, mes, dia)
            # "28/12" lido em janeiro => ano passado
            return d.replace(year=d.year - 1) if d > hoje + timedelta(days=1) else d
        return date(2000 + ano if ano < 100 else ano, mes, dia)
    except ValueError:
        return None


def _extrair_data(texto: str, hoje: date) -> date | None:
    if m := _RE_DATA_ISO.search(texto):
        if d := _montar_data(int(m[3]), int(m[2]), int(m[1]), hoje):
            return d
    for m in _RE_DATA_NUM.finditer(texto):
        ano = int(m[3]) if m[3] else None
        if d := _montar_data(int(m[1]), int(m[2]), ano, hoje):
            return d
    for m in _RE_DATA_EXTENSO.finditer(texto):
        ano = int(m[3]) if m[3] else None
        if d := _montar_data(int(m[1]), _MESES[m[2].lower()], ano, hoje):
            return d
    baixo = texto.lower()
    if re.search(r"\bontem\b", baixo):
        return hoje - timedelta(days=1)
    if re.search(r"\bhoje\b", baixo):
        return hoje
    return None


# --------------------------------------------------------------------------- #
# Estabelecimento / pessoa
# --------------------------------------------------------------------------- #
# nome: começa em caractere não-espacial e vai até um "terminador" (palavra-chave
# de outro campo, data, pontuação ou fim da linha).
_FIM_NOME = (
    r"(?=\s+(?:em|às|as|no|na|via|cpf|cnpj|chave|ag[eê]ncia|banco|data|valor|r\$|rs|dia|com|"
    r"cart[aã]o|final|id)\b|\s*[\n\r,;|()•*]|\s*\.(?:\s|$)|\s+\d{1,2}/\d{1,2}|\s*[-–—]\s|$)"
)
_NOME = r"(?P<nome>[^\s,;|()•*][^\n\r,;|()•*]{1,79}?)" + _FIM_NOME
_NAO_NOME = r"(?!R\$|RS\b|\d{1,2}/\d|cart[aã]o\b|conta\b|valor\b|data\b|dia\b|[àa]s\b|\d{2}:\d{2})"

_PADROES_SAIDA = [
    # Pix enviado para JOAO / Destinatário: JOAO / Favorecido: ...
    r"(?:\bpara\b|destinat[aá]rio|favorecido|recebedor|benefici[aá]rio)\s*:?\s*" + _NAO_NOME + _NOME,
    # R$ 45,90 em PADARIA X | R$ 45,90 - MERCADO LIVRE | R$ 45,90 @ LOJA
    rf"(?:R\$|RS)\s*(?:{_NUM})\s*(?:[-–—:@]|\bem\b|\bno\b|\bna\b|\bde\b)\s*" + _NAO_NOME + _NOME,
    # Compra aprovada em PADARIA X | Estabelecimento: LOJA
    r"(?:\bem\b|\bno\b|\bna\b|loja|estabelecimento|local)\s*:?\s*" + _NAO_NOME + _NOME,
]
_PADROES_ENTRADA = [
    r"(?:remetente|origem|pagador|quem pagou)\s*:?\s*" + _NAO_NOME + _NOME,
    r"(?:recebeu|recebid[oa]s?)\b[^\n]*?\bde\s+" + _NAO_NOME + _NOME,
    r"\bde\s*:\s*" + _NAO_NOME + _NOME,
]
_MINUSCULAS = {"de", "da", "do", "das", "dos", "e", "em", "a", "o"}


def _limpar_nome(bruto: str) -> str:
    nome = re.sub(r"\s+", " ", bruto).strip(" .:-–—@")
    nome = re.sub(r"\b(ltda|s/?a|me|eireli)\b\.?$", "", nome, flags=re.I).strip(" .,-")
    if nome.isupper() or nome.islower():
        palavras = nome.lower().split(" ")
        nome = " ".join(p if (i and p in _MINUSCULAS) else p.capitalize()
                        for i, p in enumerate(palavras))
    return nome[:80]


def _extrair_nome(texto: str, tipo: str) -> str | None:
    padroes = _PADROES_ENTRADA if tipo == ENTRADA else _PADROES_SAIDA
    for padrao in padroes:
        for m in re.finditer(padrao, texto, re.I):
            nome = _limpar_nome(m.group("nome"))
            if len(nome) >= 2 and not nome.isdigit():
                return nome
    return None


# --------------------------------------------------------------------------- #
# API pública
# --------------------------------------------------------------------------- #
_RE_CARTAO_CREDITO = re.compile(
    r"\b(cart[aã]o(?:\s+de)?\s+cr[eé]dito|compra\s+aprovada|no\s+cr[eé]dito|fatura|cart[aã]o\s+final)\b",
    re.I,
)


@dataclass
class TextoInterpretado:
    valor_centavos: int
    tipo: str
    nome: str
    data: date
    confianca: float  # 0..1
    avisos: list[str] = field(default_factory=list)
    metodo_pagamento: str = "Pix/Débito"


class TextoNaoReconhecido(ValueError):
    """Não foi possível achar um valor em R$ no texto."""


def interpretar_texto(texto: str, hoje: date | None = None) -> TextoInterpretado:
    hoje = hoje or date.today()
    texto = texto.replace("\u00a0", " ").replace("\r", "\n").strip()
    if not texto:
        raise TextoNaoReconhecido("Texto vazio.")

    achado = _extrair_valor(texto)
    if not achado:
        raise TextoNaoReconhecido("Não encontrei nenhum valor em R$ no texto.")
    valor, _ = achado

    avisos: list[str] = []
    confianca = 0.5  # o valor foi achado

    tipo, certo = _detectar_tipo(texto)
    if certo:
        confianca += 0.2
    else:
        avisos.append("Não ficou claro se é entrada ou saída; assumi saída.")

    nome = _extrair_nome(texto, tipo)
    if nome:
        confianca += 0.2
    else:
        avisos.append("Não identifiquei o estabelecimento/pessoa.")
        if re.search(r"\bpix\b", texto, re.I):
            nome = "Pix recebido" if tipo == ENTRADA else "Pix enviado"
        else:
            nome = "Entrada" if tipo == ENTRADA else "Compra"

    data = _extrair_data(texto, hoje)
    if data:
        confianca += 0.1
    else:
        data = hoje
        avisos.append("Não encontrei a data; usei hoje.")

    metodo_pagamento = (
        "Cartão de Crédito"
        if tipo == SAIDA and _RE_CARTAO_CREDITO.search(texto)
        else "Pix/Débito"
    )
    return TextoInterpretado(
        valor, tipo, nome, data, round(min(confianca, 1.0), 2), avisos, metodo_pagamento
    )
