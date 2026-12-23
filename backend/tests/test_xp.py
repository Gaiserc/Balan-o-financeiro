"""Testes do sistema de XP (níveis 0–1001, classes/títulos, histórico imutável e idempotente)."""
import json
import os
import tempfile
from datetime import date

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("BALANCO_DB", os.path.join(_tmp, "teste_xp.db"))
os.environ.setdefault("APP_USER", "erick")
os.environ.setdefault("APP_PASSWORD", "senha-de-teste-123")
os.environ.setdefault("JWT_SECRET", "x" * 48)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import auth, xp, xp_catalogo as cat  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {auth.criar_token('erick')}"
        yield c
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM transacoes"))


# ------------------------------- catálogo (puro) ------------------------------- #
def test_curva_de_niveis_vai_de_0_a_1001_e_e_estritamente_crescente():
    assert len(cat.LIMIARES) == 1002 and cat.NIVEL_MAX == 1001
    assert cat.LIMIARES[0] == 0
    assert all(b > a for a, b in zip(cat.LIMIARES, cat.LIMIARES[1:]))
    assert cat.nivel_por_xp(0) == 0 and cat.nivel_por_xp(-50) == 0
    for n in (1, 2, 10, 100, 500, 1001):
        assert cat.nivel_por_xp(cat.LIMIARES[n]) == n
        assert cat.nivel_por_xp(cat.LIMIARES[n] - 1) == n - 1
    assert cat.nivel_por_xp(10**12) == 1001  # nunca passa do nível máximo


def test_todo_nivel_tem_classe_tema_e_titulo_unico():
    titulos = set()
    for n in range(1002):
        info = cat.info_nivel(n)
        assert info["classe"] and info["titulo"] and info["tema"] and info["emoji"]
        titulos.add(info["titulo"])
    assert len(titulos) == 1002  # nenhum título repetido
    assert cat.info_nivel(0)["classe"] == "Plebeu"
    assert cat.info_nivel(1)["classe"] == "Lutador"
    assert cat.info_nivel(3)["classe"] == "Guerreiro"
    assert cat.info_nivel(500)["tema"] == "Horror Cósmico"
    assert cat.info_nivel(1001)["classe"] == "Contador Último"
    assert "Besta" in cat.titulo_do_nivel(666)
    # determinístico: duas chamadas dão o mesmo resultado
    assert [cat.titulo_do_nivel(n) for n in range(0, 1002, 37)] == [cat.titulo_do_nivel(n) for n in range(0, 1002, 37)]


def test_temas_cobrem_exatamente_0_a_1001():
    temas = cat.catalogo()
    assert temas[0]["nivel_min"] == 0 and temas[-1]["nivel_max"] == 1001
    for a, b in zip(temas, temas[1:]):
        assert b["nivel_min"] == a["nivel_max"] + 1


# ------------------------------- API / ledger ---------------------------------- #
def _perfil(client):
    r = client.get("/api/v1/xp/perfil")
    assert r.status_code == 200
    return r.json()


def _lancar(client, dia: str, valor=10.0, nome="Teste XP"):
    return client.post("/api/transacoes", json={"tipo": "saida", "valor": valor, "nome": nome, "data": dia})


def test_xp_exige_login(client):
    anonimo = TestClient(app)
    for url in ("/api/v1/xp/perfil", "/api/v1/xp/niveis", "/api/v1/xp/catalogo", "/api/v1/xp/eventos"):
        assert anonimo.get(url).status_code == 401, url
    assert anonimo.post("/api/v1/xp/verificar").status_code == 401


def test_lancamento_rende_xp_avisa_pelo_header_e_e_idempotente(client):
    antes = _perfil(client)["xp_total"]
    r = _lancar(client, "2024-03-15")
    assert r.status_code == 201
    assert "X-XP" in r.headers
    aviso = json.loads(r.headers["X-XP"])
    assert aviso["xp"] >= xp.XP_LANCAMENTO and aviso["ganhos"] and aviso["perfil"]["nivel"] >= 0

    depois = _perfil(client)
    assert depois["xp_total"] >= antes + xp.XP_LANCAMENTO
    # várias sincronizações seguidas não pagam de novo
    for _ in range(3):
        assert _perfil(client)["xp_total"] == depois["xp_total"]
    assert depois["streak_atual"] >= 1


def test_apagar_lancamento_nao_remove_xp(client):
    tid = _lancar(client, "2024-03-16", nome="Vai ser apagado").json()["id"]
    com_xp = _perfil(client)["xp_total"]
    assert client.delete(f"/api/transacoes/{tid}").status_code == 204
    assert _perfil(client)["xp_total"] == com_xp  # histórico preservado


def test_limite_diario_de_xp(client):
    dia = "2024-04-10"
    antes = _perfil(client)["xp_total"]
    for i in range(xp.LIMITE_LANCAMENTOS_DIA + 4):
        assert _lancar(client, dia, nome=f"Spam {i}").status_code == 201
    ganho_do_dia = _perfil(client)["xp_total"] - antes
    # 8 lançamentos pagam XP (+ eventual streak de hoje); os 4 extras não pagam nada
    assert ganho_do_dia >= xp.LIMITE_LANCAMENTOS_DIA * xp.XP_LANCAMENTO
    assert ganho_do_dia < (xp.LIMITE_LANCAMENTOS_DIA + 1) * xp.XP_LANCAMENTO + 200


def test_importacao_e_recorrencia_nao_rendem_xp(client):
    antes = _perfil(client)["xp_total"]
    with SessionLocal() as db:
        from app.models import Transacao
        db.add(Transacao(tipo="saida", valor_centavos=500, nome="auto", data=date(2024, 5, 1), origem="importacao"))
        db.add(Transacao(tipo="saida", valor_centavos=500, nome="rec", data=date(2024, 5, 2), origem="recorrencia"))
        db.commit()
    assert _perfil(client)["xp_total"] == antes


def test_historico_e_imutavel(client):
    _lancar(client, "2024-06-01")
    for sql in ("UPDATE xp_eventos SET pontos = 999999",
                "DELETE FROM xp_eventos",
                "UPDATE xp_niveis SET classe = 'hack'",
                "DELETE FROM xp_niveis"):
        with pytest.raises(Exception):
            with engine.begin() as conn:
                conn.execute(text(sql))
    assert client.post("/api/v1/xp/verificar").json()["ok"] is True


def test_perfil_corrompido_se_recupera_do_livro_razao(client):
    esperado = _perfil(client)["xp_total"]
    assert esperado > 0
    with engine.begin() as conn:  # simula um bug zerando o cache
        conn.execute(text("UPDATE xp_perfil SET xp_total = 0, nivel = 0"))
    with SessionLocal() as db:  # direto na função (o endpoint sincroniza antes e já se autocorrigiria)
        rel = xp.verificar_integridade(db)
    assert rel["perfil_corrigido"] is True and rel["ok"] is True
    assert _perfil(client)["xp_total"] == esperado


def test_historico_de_niveis_e_reconstruido_se_perdido(client):
    # leva o usuário a, pelo menos, o nível 1 com XP suficiente
    with SessionLocal() as db:
        nivel = xp.montar_perfil(db)["nivel"]
    assert nivel >= 1
    with engine.begin() as conn:  # o dono do banco removendo gatilho + linhas (pior caso)
        conn.execute(text("DROP TRIGGER trg_xp_niveis_sem_delete"))
        conn.execute(text("DELETE FROM xp_niveis WHERE nivel > 0"))
    try:
        with SessionLocal() as db:
            rel = xp.verificar_integridade(db)
    finally:
        xp.garantir_gatilhos()
    assert rel["niveis_reconstruidos"] == nivel
    niveis = client.get("/api/v1/xp/niveis").json()
    assert [n["nivel"] for n in niveis] == list(range(nivel, -1, -1))
    assert niveis[-1]["classe"] == "Plebeu"


def test_cadeia_de_hash_detecta_adulteracao(client):
    assert client.post("/api/v1/xp/verificar").json()["cadeia_ok"] is True
    with engine.begin() as conn:
        conn.execute(text("DROP TRIGGER trg_xp_eventos_sem_update"))
        conn.execute(text("UPDATE xp_eventos SET pontos = pontos + 1 WHERE id = (SELECT MIN(id) FROM xp_eventos WHERE pontos > 0)"))
    try:
        rel = client.post("/api/v1/xp/verificar").json()
        assert rel["ok"] is False and rel["primeiro_erro_id"] is not None
    finally:
        with engine.begin() as conn:  # desfaz a adulteração do teste e recoloca o gatilho
            conn.execute(text("UPDATE xp_eventos SET pontos = pontos - 1 WHERE id = (SELECT MIN(id) FROM xp_eventos WHERE pontos > 0)"))
        xp.garantir_gatilhos()
    assert client.post("/api/v1/xp/verificar").json()["ok"] is True


def test_catalogo_e_eventos(client):
    cata = client.get("/api/v1/xp/catalogo").json()
    assert cata["nivel_max"] == 1001 and len(cata["temas"]) == 12
    eventos = client.get("/api/v1/xp/eventos?limite=5").json()
    assert 0 < len(eventos) <= 5 and all(e["pontos"] > 0 for e in eventos)


def test_titulos_crescem_ate_horror_cosmico_e_absoluto():
    curto_mortal = cat.titulo_do_nivel(5)
    medio_horror = cat.titulo_do_nivel(500)
    final_absoluto = cat.titulo_do_nivel(1001)
    assert len(medio_horror) > len(curto_mortal) * 2
    assert len(final_absoluto) > 120
    assert "R'lyeh" in medio_horror
    assert "Yog-Sothoth" in cat.titulo_do_nivel(777)
    assert "Azathoth" in final_absoluto


def test_bonus_entrada_combo_fluxo_completo_e_meta_diaria(client):
    dia = "2024-07-20"
    antes = _perfil(client)["xp_total"]

    # 1ª movimentação do dia: Entrada nomeada (+20 base + 5 entrada + 5 detalhe = 30 XP)
    r1 = client.post("/api/transacoes", json={"tipo": "entrada", "valor": 1500.0, "nome": "Freela", "data": dia})
    assert r1.status_code == 201
    p_apos_1 = _perfil(client)["xp_total"]
    # Pode incluir streak se hoje ainda não tinha, mas pelo menos +30 XP
    assert p_apos_1 - antes >= xp.XP_LANCAMENTO + xp.XP_BONUS_ENTRADA + xp.XP_BONUS_DETALHE

    # 2ª movimentação do dia: Saída nomeada (+25 XP) + dispara Combo Fluxo Completo (+35 XP)
    r2 = client.post("/api/transacoes", json={"tipo": "saida", "valor": 45.0, "nome": "Almoço", "data": dia})
    assert r2.status_code == 201
    p_apos_2 = _perfil(client)["xp_total"]
    assert p_apos_2 - p_apos_1 == (xp.XP_LANCAMENTO + xp.XP_BONUS_DETALHE) + xp.XP_COMBO_FLUXO

    # 3ª movimentação do dia: Saída sem nome genérica (+20 XP) + dispara Meta Diária (+30 XP)
    r3 = client.post("/api/transacoes", json={"tipo": "saida", "valor": 12.0, "nome": "", "data": dia})
    assert r3.status_code == 201
    p_apos_3 = _perfil(client)["xp_total"]
    assert p_apos_3 - p_apos_2 == xp.XP_LANCAMENTO + xp.XP_META_DIARIA

    # 4ª movimentação do dia: Entrada nomeada (+30 XP), SEM repetir combo nem meta diária
    r4 = client.post("/api/transacoes", json={"tipo": "entrada", "valor": 50.0, "nome": "Pix amigo", "data": dia})
    assert r4.status_code == 201
    p_apos_4 = _perfil(client)["xp_total"]
    assert p_apos_4 - p_apos_3 == xp.XP_LANCAMENTO + xp.XP_BONUS_ENTRADA + xp.XP_BONUS_DETALHE

    perfil = _perfil(client)
    assert len(perfil["missoes_hoje"]) == 4


def test_arquivos_frontend_estao_em_utf8_sem_mojibake():
    from pathlib import Path
    frontend_dir = Path(__file__).resolve().parent.parent.parent / "frontend"
    padroes_quebrados = ("ðŸ", "Ã£", "Ã§", "Ã©", "Ã­", "Ã³", "Ãº", "âš", "âž")
    for arq in frontend_dir.glob("*"):
        if arq.suffix in (".html", ".js", ".json"):
            conteudo = arq.read_text(encoding="utf-8")
            for ruim in padroes_quebrados:
                assert ruim not in conteudo, f"Codificação corrompida ('{ruim}') em {arq.name}"

