"""Testes do leitor de texto (Pix / SMS / cartão)."""
from datetime import date

import pytest

from app.parser_texto import TextoNaoReconhecido, interpretar_texto, para_centavos

HOJE = date(2026, 10, 6)


@pytest.mark.parametrize("bruto,esperado", [
    ("50,00", 5000), ("1.234,56", 123456), ("10.50", 1050), ("1.500", 150000), ("7", 700),
])
def test_para_centavos(bruto, esperado):
    assert para_centavos(bruto) == esperado


def test_pix_enviado():
    r = interpretar_texto(
        "Comprovante de Pix\nVocê enviou R$ 1.250,90 para JOAO DA SILVA em 05/10/2026 às 14:32",
        HOJE)
    assert (r.valor_centavos, r.tipo, r.nome, r.data) == (
        125090, "saida", "Joao da Silva", date(2026, 10, 5))


def test_pix_recebido():
    r = interpretar_texto("Você recebeu um Pix de MARIA SOUZA no valor de R$ 300,00 hoje", HOJE)
    assert (r.valor_centavos, r.tipo, r.nome, r.data) == (30000, "entrada", "Maria Souza", HOJE)


def test_sms_cartao_com_data_sem_ano():
    r = interpretar_texto(
        "Compra aprovada no cartao final 1234 R$ 45,90 em PADARIA PAO QUENTE 04/10 as 08:15", HOJE)
    assert (r.valor_centavos, r.tipo, r.nome, r.data) == (
        4590, "saida", "Padaria Pao Quente", date(2026, 10, 4))


def test_cartao_com_hifen():
    r = interpretar_texto("COMPRA APROVADA: R$ 89,90 - MERCADO LIVRE", HOJE)
    assert (r.valor_centavos, r.nome) == (8990, "Mercado Livre")


def test_comprovante_multilinha_com_saldo_ignorado():
    texto = ("Comprovante de transferência\nValor: R$ 200,00\nSaldo disponível: R$ 5.000,00\n"
             "Destinatário: ACADEMIA FORMA FIT LTDA\nCNPJ: 12.345.678/0001-90\n06 OUT 2026 - 10:00")
    r = interpretar_texto(texto, HOJE)
    assert (r.valor_centavos, r.nome, r.data) == (20000, "Academia Forma Fit", HOJE)


def test_data_ontem_e_sem_nome():
    r = interpretar_texto("Pix enviado R$ 20,00 ontem", HOJE)
    assert r.data == date(2026, 10, 5)
    assert r.nome == "Pix enviado"


def test_sem_valor():
    with pytest.raises(TextoNaoReconhecido):
        interpretar_texto("Olá, tudo bem?", HOJE)
