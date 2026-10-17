# Balanço Pessoal

App mobile-first (PWA) de balanço financeiro. Backend FastAPI + SQLite, frontend em JS puro + Tailwind.

## Rodar

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend\requirements.txt
cd backend
..\.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Abra `http://localhost:8000`. Docs da API: `http://localhost:8000/docs`.
Testes: `cd backend; ..\.venv\Scripts\python -m pytest`.

> **PWA no celular:** instalar o app e usar "Compartilhar → Balanço" exige **HTTPS**
> (exceto em `localhost`). Para testar no celular use um túnel (ex.: `cloudflared tunnel --url http://localhost:8000`)
> ou publique atrás de um proxy com TLS.

## Estrutura

```
backend/app/
  models.py          Transacao, Categoria, Recorrencia, Conta (valores em centavos)
  parser_texto.py    Leitor de Pix/SMS por Regex (valor, tipo, destino, data)
  importador.py      OFX/CSV -> linhas normalizadas
  recorrencias.py    Gera as despesas fixas mensais (idempotente)
  categorizacao.py   Categorias padrão + classificação por palavras-chave
  routes.py          Endpoints  |  main.py  app + serve o frontend
frontend/            index.html, app.js, sw.js, manifest.webmanifest
```

## Regras principais

- **O que tenho** = saldo inicial + movimentações de meses anteriores + entradas do mês.
  **Sobra** = O que tenho − saídas do mês (verde ≥ 0, vermelho < 0).
- **Texto colado** (`POST /api/automacao/texto`): extrai valor (ignora "saldo/limite/tarifa"), entrada/saída,
  destino e data (`dd/mm/aaaa`, `dd/mm`, `06 OUT 2026`, "hoje", "ontem"). Colar o mesmo texto 2× retorna 409.
  `registrar=false` só pré-visualiza.
- **Extrato** (`POST /api/automacao/importar?cartao=false`): OFX e CSV; reimportar o arquivo não duplica.
  Em fatura de cartão com valores positivos como gasto, use `cartao=true`.
- **Recorrência**: dia 31 vira o último dia de meses curtos; lançamentos são gerados ao abrir o app/dashboard.
  Apagar um lançamento gerado não o recria. Marcar "Repetir todo mês" no lançamento rápido cria a regra.
- No Android, o app instalado aparece no menu **Compartilhar** (share target): compartilhe o comprovante do banco
  e ele é registrado automaticamente.
