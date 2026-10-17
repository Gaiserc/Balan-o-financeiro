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

from app import auth  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # dispara o lifespan (cria tabelas + seed)
        r = c.post("/api/auth/login", json={"usuario": "erick", "senha": "senha-de-teste-123"})
        assert r.status_code == 200
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c


def _cat(client, nome, tipo="saida"):
    return next(c["id"] for c in client.get("/api/categorias").json() if c["nome"] == nome and c["tipo"] == tipo)


def test_rotas_exigem_login(client):
    anonimo = TestClient(app)  # sem o header Authorization
    for metodo, url in [("get", "/api/dashboard"), ("get", "/api/transacoes"), ("get", "/api/backup"),
                        ("get", "/api/categorias"), ("get", "/api/auth/me")]:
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
