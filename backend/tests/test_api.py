"""Testes de integração da API (banco SQLite temporário)."""
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ["BALANCO_DB"] = os.path.join(_tmp, "teste.db")
os.environ["APP_USER"] = "erick"
os.environ["APP_PASSWORD"] = "senha-de-teste-123"
os.environ["JWT_SECRET"] = "x" * 48

from fastapi.testclient import TestClient  # noqa: E402

from sqlalchemy import text  # noqa: E402

from app import auth  # noqa: E402
from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # dispara o lifespan (cria tabelas + seed)
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM transacoes"))
            conn.execute(text("DELETE FROM recorrencias"))
            conn.execute(text("UPDATE contas SET saldo_inicial_centavos = 0"))
        r = c.post("/api/auth/login", json={"usuario": "erick", "senha": "senha-de-teste-123"})
        assert r.status_code == 200
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c


def _cat(client, nome, tipo="saida"):
    return next(c["id"] for c in client.get("/api/categorias").json() if c["nome"] == nome and c["tipo"] == tipo)


def test_rotas_exigem_login(client):
    anonimo = TestClient(app)  # sem o header Authorization
    for metodo, url in [("get", "/api/dashboard"), ("get", "/api/transacoes"), ("get", "/api/backup"),
                        ("get", "/api/categorias"), ("get", "/api/auth/me"), ("get", "/api/v1/stats/2026/10")]:
        assert getattr(anonimo, metodo)(url).status_code == 401, url
    assert anonimo.post("/api/automacao/texto", json={"texto": "R$ 10,00"}).status_code == 401
    assert anonimo.get("/api/dashboard", headers={"Authorization": "Bearer lixo"}).status_code == 401
    assert anonimo.get("/healthz").status_code == 200
    assert anonimo.get("/").status_code == 200  # frontend (tela de login) é público
    assert anonimo.get("/docs").status_code == 404  # docs desligados por padrão


def test_login_errado_e_bloqueio(client, monkeypatch):
    monkeypatch.setattr(auth, "ATRASO_FALHA", 0)
    auth._falhas.clear()
    anonimo = TestClient(app)
    for _ in range(auth.MAX_FALHAS):
        r = anonimo.post("/api/auth/login", json={"usuario": "erick", "senha": "errada"})
        assert r.status_code == 401
    r = anonimo.post("/api/auth/login", json={"usuario": "erick", "senha": "senha-de-teste-123"})
    assert r.status_code == 429 and "Retry-After" in r.headers  # bloqueado mesmo com a senha certa
    auth._falhas.clear()


def test_token_expirado_ou_adulterado(client):
    import jwt
    from datetime import datetime, timedelta, timezone
    anonimo = TestClient(app)
    expirado = jwt.encode({"sub": "erick", "exp": datetime.now(timezone.utc) - timedelta(seconds=5)},
                          "x" * 48, algorithm="HS256")
    outro_segredo = jwt.encode({"sub": "erick", "exp": datetime.now(timezone.utc) + timedelta(days=1)},
                               "y" * 48, algorithm="HS256")
    for tk in (expirado, outro_segredo):
        assert anonimo.get("/api/dashboard", headers={"Authorization": f"Bearer {tk}"}).status_code == 401


def test_backup_baixa_sqlite_valido(client):
    r = client.get("/api/backup")
    assert r.status_code == 200 and r.content.startswith(b"SQLite format 3")


def test_fluxo_completo(client):
    hoje = date.today()
    client.put("/api/conta", json={"saldo_inicial": 1000})

    # lançamentos manuais
    r = client.post("/api/transacoes", json={"tipo": "entrada", "valor": 3000, "categoria_id": _cat(client, "Salário", "entrada")})
    assert r.status_code == 201 and r.json()["nome"] == "Salário"
    r = client.post("/api/transacoes", json={"tipo": "saida", "valor": 120.5, "nome": "Mercado do Zé"})
    assert r.json()["categoria"] == "Alimentação"  # classificada pela palavra-chave

    # texto colado
    texto = f"Você enviou R$ 45,90 para PADARIA SOL em {hoje:%d/%m/%Y}"
    r = client.post("/api/automacao/texto", json={"texto": texto})
    assert r.status_code == 200
    assert r.json()["transacao"]["categoria"] == "Alimentação"
    assert client.post("/api/automacao/texto", json={"texto": texto}).status_code == 409  # duplicado
    assert client.post("/api/automacao/texto", json={"texto": "oi"}).status_code == 422

    d = client.get("/api/dashboard").json()
    assert d["entradas_mes"] == 3000
    assert d["gasto_total"] == pytest.approx(166.40)
    assert d["o_que_tenho"] == 4000
    assert d["status"] == "positivo"
    assert d["por_categoria"][0]["categoria"] == "Alimentação"


def test_importar_ofx_sem_duplicar(client):
    ofx = (
        "OFXHEADER:100\nDATA:OFXSGML\n\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST>\n"
        "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260102120000[-3:BRT]<TRNAMT>-39,90<FITID>1<MEMO>NETFLIX.COM</STMTTRN>\n"
        "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260102120000[-3:BRT]<TRNAMT>-39,90<FITID>2<MEMO>NETFLIX.COM</STMTTRN>\n"
        "<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20260105<TRNAMT>2500.00<FITID>3<MEMO>SALARIO EMPRESA</STMTTRN>\n"
        "</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"
    ).encode()
    r = client.post("/api/automacao/importar", files={"arquivo": ("extrato.ofx", ofx)})
    assert r.status_code == 200
    assert r.json()["importadas"] == 3 and r.json()["total_saidas"] == pytest.approx(79.80)
    r = client.post("/api/automacao/importar", files={"arquivo": ("extrato.ofx", ofx)})
    assert r.json()["importadas"] == 0 and r.json()["duplicadas"] == 3
    jan = client.get("/api/transacoes?mes=2026-01").json()
    assert {t["categoria"] for t in jan} == {"Assinaturas", "Salário"}


def test_importar_csv(client):
    csv_txt = "Data;Descrição;Valor\n03/02/2026;UBER *TRIP;-23,50\n04/02/2026;SALDO DO DIA;100,00\n"
    r = client.post("/api/automacao/importar", files={"arquivo": ("e.csv", csv_txt.encode("utf-8"))})
    assert r.json()["importadas"] == 1 and r.json()["ignoradas"] == 1
    assert client.get("/api/transacoes?mes=2026-02").json()[0]["categoria"] == "Transporte"


def test_recorrencia_gera_meses_atrasados(client):
    hoje = date.today()
    inicio = (hoje.replace(day=1) - timedelta(days=62)).replace(day=1)
    r = client.post("/api/recorrencias", json={
        "nome": "Internet", "valor": 99.9, "dia_do_mes": 31, "data_inicio": inicio.isoformat()})
    assert r.status_code == 201
    datas = [t["data"] for m in range(4) for t in client.get(
        f"/api/transacoes?mes={(inicio.replace(day=15) + timedelta(days=31 * m)).strftime('%Y-%m')}").json()
        if t["nome"] == "Internet"]
    assert len(datas) >= 2
    # idempotente
    total = len(client.get("/api/transacoes?limite=500").json())
    client.get("/api/dashboard")
    assert len(client.get("/api/transacoes?limite=500").json()) == total


def test_monthly_stats_endpoint(client):
    # Usa um mês isolado (2025-05) para testar agregações exatas
    client.post("/api/transacoes", json={
        "tipo": "entrada", "valor": 5000.0, "nome": "Salário Maio", "data": "2025-05-05"
    })
    despesas = [
        ("Aluguel", 1500.0, "Pix/Débito", "2025-05-06"),
        ("Notebook", 800.0, "Cartão de Crédito", "2025-05-10"),
        ("Supermercado", 450.0, "Cartão de Crédito", "2025-05-12"),
        ("Restaurante", 150.0, "Cartão de Crédito", "2025-05-14"),
        ("Uber", 60.0, "Cartão de Crédito", "2025-05-15"),
        ("Padaria", 40.0, "Pix/Débito", "2025-05-16"),
    ]
    for nome, valor, metodo, dt in despesas:
        r = client.post("/api/transacoes", json={
            "tipo": "saida", "valor": valor, "nome": nome,
            "metodo_pagamento": metodo, "data": dt,
        })
        assert r.status_code == 201

    res = client.get("/api/v1/stats/2025/5")
    assert res.status_code == 200
    stats = res.json()

    assert stats["total_receitas"] == pytest.approx(5000.0)
    assert stats["total_despesas"] == pytest.approx(3000.0)
    assert stats["total_cartao_credito"] == pytest.approx(1460.0)
    assert stats["taxa_economia_percentual"] == pytest.approx(40.0)

    # Verifica agrupamento por categoria
    por_cat = {c["categoria"]: c["valor"] for c in stats["gastos_por_categoria"]}
    assert por_cat["Moradia"] == pytest.approx(1500.0)
    assert por_cat["Alimentação"] == pytest.approx(640.0)  # 450 + 150 + 40

    # Verifica Top 5 maiores despesas (Padaria de 40.0 fica de fora)
    top5 = stats["top_5_despesas"]
    assert len(top5) == 5
    assert [t["valor"] for t in top5] == [1500.0, 800.0, 450.0, 150.0, 60.0]

    # Verifica página frontend stats.html
    html_res = client.get("/stats.html")
    assert html_res.status_code == 200 and ("Chart.js" in html_res.text or "chart.js" in html_res.text)

    # Verifica economia dinâmica: pulso sobe na entrada e desce nas saídas
    ec = stats["economia"]
    assert ec["economia_liquida"] == pytest.approx(2000.0)
    assert ec["resultado_tipo"] == "lucro"
    pulso = ec["pulso_lancamentos"]
    # 1 ponto inicial (0.0) + 1 entrada (+5000) + 6 saídas = 8 pontos
    assert len(pulso) == 8
    assert pulso[0]["acumulado"] == pytest.approx(0.0)
    assert pulso[1]["tipo"] == "entrada" and pulso[1]["acumulado"] == pytest.approx(5000.0)  # SUBIU!
    assert pulso[2]["tipo"] == "saida" and pulso[2]["acumulado"] == pytest.approx(3500.0)    # DESCEU!
    assert pulso[-1]["acumulado"] == pytest.approx(2000.0)
    assert len(ec["historico_6_meses"]) == 6

    # Mês seguinte (2025-06) com perda/déficit + comparativo com mês anterior (2025-05)
    client.post("/api/transacoes", json={"tipo": "entrada", "valor": 1000.0, "nome": "Freela Jun", "data": "2025-06-05"})
    client.post("/api/transacoes", json={"tipo": "saida", "valor": 1600.0, "nome": "Conserto", "data": "2025-06-10"})
    dash_jun = client.get("/api/dashboard?mes=2025-06").json()
    ec_jun = dash_jun["economia"]
    assert ec_jun["economia_liquida"] == pytest.approx(-600.0)
    assert ec_jun["resultado_tipo"] == "perda"
    assert ec_jun["tem_dados_mes_anterior"] is True
    assert ec_jun["economia_mes_anterior"] == pytest.approx(2000.0)
    assert ec_jun["variacao_economia"] == pytest.approx(-2600.0)


def test_credit_card_cycles_and_htmx_oob(client):
    # Configura cartão: Limite R$ 2.000,00, fecha dia 25, vence dia 5
    r_cfg = client.put("/api/v1/credit-card/config", json={
        "nome": "Nubank Ultravioleta",
        "limite_total": 2000.0,
        "dia_fechamento": 25,
        "dia_vencimento": 5,
    })
    assert r_cfg.status_code == 200
    card_id = r_cfg.json()["id"]

    # Usa o ciclo de 2025-08 (fechamento em 25/08/2025):
    # - Compra em 10/08/2025 (R$ 1.000,00) -> Fatura Atual (ciclo 26/07 a 25/08)
    # - Compra em 25/08/2025 (R$ 300,00)  -> Fatura Atual (no dia do fechamento)
    # - Compra em 26/08/2025 (R$ 400,00)  -> Próxima Fatura (após fechamento: ciclo 26/08 a 25/09)
    client.post("/api/transacoes", json={
        "tipo": "saida", "valor": 1000.0, "nome": "Passagem Aérea",
        "credit_card_id": card_id, "data": "2025-08-10",
    })
    client.post("/api/transacoes", json={
        "tipo": "saida", "valor": 300.0, "nome": "Jantar Aniversário",
        "credit_card_id": card_id, "data": "2025-08-25",
    })

    # Testa submissão via HTMX (hx-post) para a compra do dia 26/08 (que também faz passar de 80% do limite: 1700/2000 = 85%)
    r_htmx = client.post(
        "/api/v1/credit-card/htmx/transactions",
        data={
            "valor": "400,00",
            "nome": "Hotel Fazenda",
            "data": "2025-08-26",
            "mes_atual": "2025-08",
        },
    )
    assert r_htmx.status_code == 200
    assert 'hx-swap-oob="true"' in r_htmx.text
    assert 'id="cc-limit-bar"' in r_htmx.text
    assert 'id="cc-cards-summary"' in r_htmx.text
    assert 'id="cc-transactions-container"' in r_htmx.text
    assert "bg-red-500" in r_htmx.text  # 85% > 80% -> barra vermelha!
    assert "HX-Trigger" in r_htmx.headers

    # Verifica o endpoint JSON GET /api/v1/credit-card/summary
    res = client.get("/api/v1/credit-card/summary?mes=2025-08")
    assert res.status_code == 200
    s = res.json()
    assert s["limite_total"] == pytest.approx(2000.0)
    assert s["fatura_atual"] == pytest.approx(1300.0)   # 1000 + 300
    assert s["fatura_proxima"] == pytest.approx(400.0)  # compra do dia 26 caiu na próxima!
    assert s["limite_utilizado"] >= 1700.0
    assert s["alerta_limite"] is True
    assert isinstance(s["dias_para_fechamento"], int)
    assert isinstance(s["dias_para_vencimento"], int)
    assert len(s["ultimas_transacoes_cartao"]) == 3

    # Verifica página credit_card.html (SPA com HTMX + Alpine)
    page = client.get("/credit_card.html")
    assert page.status_code == 200
    assert 'hx-get="/api/v1/credit-card/htmx/panel"' in page.text
    assert 'hx-trigger="load"' in page.text

    # Verifica se o painel HTMX responde 200 mesmo em um mês sem transações no cartão
    r_vazio = client.get("/api/v1/credit-card/htmx/panel?mes=2024-01")
    assert r_vazio.status_code == 200
    assert 'id="cc-limit-bar"' in r_vazio.text

    # Verifica saldo principal antes de pagar a fatura de 2025-08 (fatura_atual = R$ 1.300,00)
    saldo_antes = client.get("/api/v1/credit-card/summary?mes=2025-08").json()["saldo_principal"]

    # Testa POST /api/v1/credit-card/pay-invoice (pagamento da fatura atual de 2025-08)
    r_pay = client.post(
        "/api/v1/credit-card/pay-invoice",
        data={"mes": "2025-08"},
        headers={"HX-Request": "true"},
    )
    assert r_pay.status_code == 200
    assert 'hx-swap-oob="true"' in r_pay.text
    assert 'id="cc-main-balance"' in r_pay.text
    assert 'id="cc-limit-bar"' in r_pay.text
    assert 'id="cc-cards-summary"' in r_pay.text

    # Após pagar a fatura de 2025-08:
    # 1) fatura_atual zera (0.0)
    # 2) fatura_proxima (R$ 400,00 do dia 26/08) continua intacta
    # 3) saldo_principal diminui em R$ 1.300,00
    # 4) transações do ciclo 2025-08 ficam com fatura_paga == True
    s_depois = client.get("/api/v1/credit-card/summary?mes=2025-08").json()
    assert s_depois["fatura_atual"] == pytest.approx(0.0)
    assert s_depois["fatura_paga_ciclo"] == pytest.approx(1300.0)
    assert s_depois["fatura_proxima"] == pytest.approx(400.0)
    assert s_depois["saldo_principal"] == pytest.approx(saldo_antes - 1300.0)

    pagas_ciclo = [
        t for t in s_depois["ultimas_transacoes_cartao"]
        if t["data"] <= "2025-08-25"
    ]
    assert len(pagas_ciclo) == 2 and all(t["fatura_paga"] is True for t in pagas_ciclo)


def test_user_settings_singleton_upload_and_steam_theme(client):
    # 1. Singleton UserSettings deve vir inicializado com valores padrão
    r_get = client.get("/api/v1/settings")
    assert r_get.status_code == 200
    cfg = r_get.json()
    assert cfg["id"] == 1
    assert cfg["button_color"].startswith("#")
    assert cfg["cartao_dia_fechamento"] == 25
    assert cfg["cartao_fatura_fechada_manualmente"] is False

    # 2. Atualiza configurações de texto, cor HEX e regras do cartão via POST /api/v1/settings/update
    r_upd = client.post(
        "/api/v1/settings/update",
        data={
            "nome_exibicao": "Erick Gamer",
            "button_color": "#8b5cf6",
            "cartao_dia_fechamento": 20,
            "cartao_dia_vencimento": 28,
            "cartao_limite_total": "12000,00",
            "cartao_fatura_fechada_manualmente": "true",
        },
        headers={"HX-Request": "true"},
    )
    assert r_upd.status_code == 200
    assert "HX-Trigger" in r_upd.headers

    cfg_depois = client.get("/api/v1/settings").json()
    assert cfg_depois["nome_exibicao"] == "Erick Gamer"
    assert cfg_depois["button_color"] == "#8b5cf6"
    assert cfg_depois["cartao_dia_fechamento"] == 20
    assert cfg_depois["cartao_dia_vencimento"] == 28
    assert cfg_depois["cartao_fatura_fechada_manualmente"] is True

    # Verifica sincronização com o Cartão de Crédito (fechamento manual força novas compras na próxima fatura)
    resumo_cc = client.get("/api/v1/credit-card/summary?mes=2025-09").json()
    assert resumo_cc["dia_fechamento"] == 20
    assert resumo_cc["dia_vencimento"] == 28
    assert resumo_cc["limite_total"] == pytest.approx(12000.0)
    assert resumo_cc["fatura_fechada_manualmente"] is True

    # 3. Upload de foto de perfil e GIF de fundo via POST /api/v1/settings/upload
    fake_gif = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
    fake_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"

    r_up = client.post(
        "/api/v1/settings/upload",
        files={
            "background_file": ("steam_bg.gif", fake_gif, "image/gif"),
            "avatar_file": ("avatar.png", fake_png, "image/png"),
        },
        data={"button_color": "#ec4899"},
        headers={"HX-Request": "true"},
    )
    assert r_up.status_code == 200
    assert "HX-Trigger" in r_up.headers

    cfg_up = client.get("/api/v1/settings").json()
    assert cfg_up["background_gif_url"].startswith("/static/uploads/bg_")
    assert cfg_up["background_gif_url"].endswith(".gif")
    assert cfg_up["avatar_url"].startswith("/static/uploads/avatar_")
    assert cfg_up["avatar_url"].endswith(".png")
    assert cfg_up["button_color"] == "#ec4899"

    # 4. Verifica se a rota /static serve os arquivos enviados fisicamente
    r_static_bg = client.get(cfg_up["background_gif_url"])
    assert r_static_bg.status_code == 200
    assert r_static_bg.content == fake_gif

    # 5. Verifica se o layout principal (/) e /settings.html injetam as variáveis de UserSettings
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert cfg_up["background_gif_url"] in r_index.text
    assert cfg_up["avatar_url"] in r_index.text
    assert "#ec4899" in r_index.text
    assert "bg-gray-900/60 backdrop-blur-md border border-white/10 text-white" in r_index.text

    r_settings_page = client.get("/settings.html")
    assert r_settings_page.status_code == 200
    assert "Perfil &amp; Estilo" in r_settings_page.text or "Perfil & Estilo" in r_settings_page.text

    # Limpa arquivos temporários criados pelo teste em static/uploads
    from app.settings import UPLOADS_DIR
    for url in (cfg_up["background_gif_url"], cfg_up["avatar_url"]):
        nome_arq = url.split("/")[-1]
        arq = UPLOADS_DIR / nome_arq
        if arq.exists():
            arq.unlink()


def test_parcelamento_cartao_ciclos_limite_pagamento_e_xp(client):
    # 1. Parcelar em método diferente de Cartão de Crédito deve retornar 422
    r_inv = client.post("/api/transacoes", json={
        "tipo": "saida", "valor": 300.0, "nome": "Pix errado",
        "metodo_pagamento": "Pix/Débito", "parcelas": 3, "data": "2028-02-10",
    })
    assert r_inv.status_code == 422

    # 2. Compra de R$ 1.000,00 em 3x no cartão em 10/02/2028 (dia de fechamento configurado anteriormente = 20)
    # Divisão exata em centavos: 1ª = 333,34 | 2ª = 333,33 | 3ª = 333,33
    xp_antes = client.get("/api/v1/xp/perfil").json()["xp_total"]
    lim_antes = client.get("/api/v1/credit-card/summary?mes=2028-02").json()["limite_utilizado"]

    r_ok = client.post("/api/transacoes", json={
        "tipo": "saida", "valor": 1000.0, "nome": "Monitor Gamer",
        "metodo_pagamento": "Cartão de Crédito", "parcelas": 3, "data": "2028-02-10",
    })
    assert r_ok.status_code == 201
    p1 = r_ok.json()
    assert p1["nome"] == "Monitor Gamer (1/3)"
    assert p1["valor"] == pytest.approx(333.34)
    assert p1["parcela_atual"] == 1 and p1["total_parcelas"] == 3 and p1["grupo_parcelamento"]

    # XP só conta 1 compra (nunca multiplica pelas 3 parcelas)
    xp_depois = client.get("/api/v1/xp/perfil").json()["xp_total"]
    assert 20 <= (xp_depois - xp_antes) <= 100

    # Resumo do cartão em 2028-02:
    # - fatura_atual = 333,34 (1/3)
    # - fatura_proxima = 333,33 (2/3)
    # - faturas_demais = 333,33 (3/3)
    # - limite_utilizado subiu exatamente R$ 1.000,00
    s_fev = client.get("/api/v1/credit-card/summary?mes=2028-02").json()
    assert s_fev["fatura_atual"] == pytest.approx(333.34)
    assert s_fev["fatura_proxima"] == pytest.approx(333.33)
    assert s_fev["faturas_demais"] == pytest.approx(333.33)
    assert s_fev["limite_utilizado"] == pytest.approx(lim_antes + 1000.0)

    # 3. Pagar a fatura de 2028-02 quita a parcela 1/3 e libera R$ 333,34 do limite, mantendo 2/3 e 3/3 em aberto
    r_pay = client.post("/api/v1/credit-card/pay-invoice", data={"mes": "2028-02"}, headers={"HX-Request": "true"})
    assert r_pay.status_code == 200
    s_apos_pagar = client.get("/api/v1/credit-card/summary?mes=2028-02").json()
    assert s_apos_pagar["fatura_atual"] == pytest.approx(0.0)
    assert s_apos_pagar["limite_utilizado"] == pytest.approx(lim_antes + 666.66)

    # 4. Compra parcelada via HTMX (2x de R$ 150,00) + exclusão estornando todas as parcelas em aberto
    r_htmx = client.post("/api/v1/credit-card/htmx/transactions", data={
        "valor": "300,00", "nome": "Teclado Mecânico", "data": "2028-05-10",
        "parcelas": "2", "mes_atual": "2028-05",
    })
    assert r_htmx.status_code == 200
    s_mai = client.get("/api/v1/credit-card/summary?mes=2028-05").json()
    assert s_mai["fatura_atual"] == pytest.approx(150.0)
    assert s_mai["fatura_proxima"] == pytest.approx(150.0)
    tx_mai_id = next(t["id"] for t in s_mai["ultimas_transacoes_cartao"] if "Teclado" in t["nome"])

    r_del = client.delete(f"/api/v1/credit-card/htmx/transactions/{tx_mai_id}?mes=2028-05")
    assert r_del.status_code == 200
    s_mai_depois = client.get("/api/v1/credit-card/summary?mes=2028-05").json()
    assert s_mai_depois["fatura_atual"] == pytest.approx(0.0)
    assert s_mai_depois["fatura_proxima"] == pytest.approx(0.0)





