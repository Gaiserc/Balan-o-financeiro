"""Leitura de extratos bancários (OFX e CSV) em linhas normalizadas."""
from __future__ import annotations

import csv
import html
import io
import re
from dataclasses import dataclass
from datetime import date, datetime

from .categorizacao import normalizar
from .models import ENTRADA, SAIDA
from .parser_texto import para_centavos


@dataclass
class LinhaExtrato:
    data: date
    descricao: str
    valor_centavos: int  # sempre positivo
    tipo: str


class ExtratoInvalido(ValueError):
    pass


def decodificar(conteudo: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return conteudo.decode(enc)
        except UnicodeDecodeError:
            continue
    return conteudo.decode("utf-8", errors="replace")


def _valor_assinado(bruto: str) -> int:
    """'-1.234,56' | '-1234.56' | 'R$ 50,00' -> centavos com sinal."""
    s = bruto.strip().replace("R$", "").replace(" ", "")
    negativo = s.startswith("-") or s.startswith("(") or s.endswith("-")
    s = s.strip("-+()")
    return -para_centavos(s) if negativo else para_centavos(s)


def _linha(data: date, desc: str, assinado: int, invertido: bool) -> LinhaExtrato | None:
    if assinado == 0:
        return None
    if invertido:  # fatura de cartão: positivo = gasto
        assinado = -assinado
    return LinhaExtrato(
        data=data,
        descricao=re.sub(r"\s+", " ", desc).strip(),
        valor_centavos=abs(assinado),
        tipo=ENTRADA if assinado > 0 else SAIDA,
    )


# ------------------------------- OFX ---------------------------------------- #
_RE_BLOCO = re.compile(r"<STMTTRN>(.*?)(?=</STMTTRN>|<STMTTRN>|</BANKTRANLIST>|$)", re.I | re.S)


def _tag(bloco: str, nome: str) -> str:
    m = re.search(rf"<{nome}>\s*([^<\r\n]*)", bloco, re.I)
    return html.unescape(m.group(1).strip()) if m else ""


def ler_ofx(texto: str, invertido: bool = False) -> list[LinhaExtrato]:
    blocos = _RE_BLOCO.findall(texto)
    if not blocos:
        raise ExtratoInvalido("Nenhuma transação encontrada no arquivo OFX.")
    linhas = []
    for b in blocos:
        dt, amt = _tag(b, "DTPOSTED"), _tag(b, "TRNAMT")
        if len(dt) < 8 or not amt:
            continue
        data = datetime.strptime(dt[:8], "%Y%m%d").date()
        desc = _tag(b, "MEMO") or _tag(b, "NAME") or _tag(b, "FITID")
        if l := _linha(data, desc, _valor_assinado(amt), invertido):
            linhas.append(l)
    return linhas


# ------------------------------- CSV ---------------------------------------- #
_COL_DATA = ("data", "date", "dt", "lancamento data")
_COL_DESC = ("descricao", "historico", "lancamento", "title", "memo", "estabelecimento", "detalhes", "nome")
_COL_VALOR = ("valor", "amount", "value", "quantia")
_COL_TIPO = ("tipo", "d/c", "dc", "natureza")


def _achar(cabecalho: list[str], candidatos: tuple[str, ...]) -> int | None:
    for cand in candidatos:  # prioridade na ordem de `candidatos`
        for i, col in enumerate(cabecalho):
            if col == cand or col.startswith(cand):
                return i
    return None


def _parse_data(s: str) -> date:
    s = s.strip()[:10]
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Data inválida: {s!r}")


def ler_csv(texto: str, invertido: bool = False) -> list[LinhaExtrato]:
    linhas_txt = [l for l in texto.splitlines() if l.strip()]
    if not linhas_txt:
        raise ExtratoInvalido("Arquivo CSV vazio.")
    amostra = "\n".join(linhas_txt[:10])
    delim = max(";,\t", key=amostra.count)
    leitor = list(csv.reader(linhas_txt, delimiter=delim))

    # procura a linha de cabeçalho (alguns bancos colocam texto antes dela)
    for idx, linha in enumerate(leitor[:15]):
        cab = [normalizar(c) for c in linha]
        i_data, i_valor = _achar(cab, _COL_DATA), _achar(cab, _COL_VALOR)
        if i_data is not None and i_valor is not None:
            break
    else:
        raise ExtratoInvalido("Não encontrei as colunas de data e valor no CSV.")
    i_desc, i_tipo = _achar(cab, _COL_DESC), _achar(cab, _COL_TIPO)

    linhas = []
    for row in leitor[idx + 1:]:
        if len(row) <= max(i_data, i_valor):
            continue
        try:
            data = _parse_data(row[i_data])
            assinado = _valor_assinado(row[i_valor])
        except ValueError:
            continue  # linhas de rodapé/saldo
        if i_tipo is not None and i_tipo < len(row) and assinado > 0:
            t = normalizar(row[i_tipo])
            if t.startswith(("d", "saida")):  # D, débito, saída
                assinado = -assinado
        desc = row[i_desc] if i_desc is not None and i_desc < len(row) else ""
        if l := _linha(data, desc or "Sem descrição", assinado, invertido):
            linhas.append(l)
    return linhas


def ler_extrato(nome_arquivo: str, conteudo: bytes, invertido: bool = False) -> list[LinhaExtrato]:
    texto = decodificar(conteudo)
    nome = nome_arquivo.lower()
    if nome.endswith((".ofx", ".qfx")) or "<OFX" in texto[:2000].upper():
        return ler_ofx(texto, invertido)
    if nome.endswith((".csv", ".txt")) or ";" in texto[:500] or "," in texto[:500]:
        return ler_csv(texto, invertido)
    raise ExtratoInvalido("Formato não suportado. Envie um arquivo .ofx ou .csv.")
