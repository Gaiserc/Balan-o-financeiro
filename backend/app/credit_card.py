"""Módulo dedicado ao Cartão de Crédito: regras de ciclo de fatura, API JSON e fragmentos HTMX (OOB)."""
from __future__ import annotations

import calendar
import json
import re
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Response
from fastapi.responses import HTMLResponse
from jinja2 import Environment, BaseLoader
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from . import schemas
from .auth import exigir_login
from .categorizacao import Classificador
from .database import get_db
from .models import SAIDA, Categoria, CreditCard, Transacao
from .recorrencias import processar_recorrencias
from .routes import _transacao_out
from .schemas import reais_para_centavos

credit_card_router = APIRouter(
    prefix="/api/v1/credit-card",
    tags=["Cartão de Crédito"],
    dependencies=[Depends(exigir_login)],
)

# Ambiente Jinja2 com autoescape ativado para renderizar fragmentos HTMX com segurança
_jinja_env = Environment(loader=BaseLoader(), autoescape=True)
_jinja_env.filters["brl"] = lambda v: (
    f"R$ {float(v or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
)
_jinja_env.filters["data_curta"] = lambda d: (
    d.strftime("%d/%m/%Y") if hasattr(d, "strftime") else str(d)
)


# --------------------------------------------------------------------------- #
# Funções Utilitárias de Datas e Ciclos de Fatura (Prevenção de Bugs)         #
# --------------------------------------------------------------------------- #
def _data_segura(ano: int, mes: int, dia: int) -> date:
    """Garante uma data válida mesmo em meses mais curtos (ex: dia 31 em fevereiro -> 28/29)."""
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    return date(ano, mes, min(max(1, dia), ultimo_dia))


def _mes_anterior(ano: int, mes: int) -> tuple[int, int]:
    return (ano - 1, 12) if mes == 1 else (ano, mes - 1)


def _proximo_mes(ano: int, mes: int) -> tuple[int, int]:
    return (ano + 1, 1) if mes == 12 else (ano, mes + 1)


def calcular_ciclos_fatura(
    dia_fechamento: int, ano_ref: int, mes_ref: int
) -> tuple[date, date, date, date]:
    """Calcula os intervalos [inicio_atual, fim_atual] e [inicio_proxima, fim_proxima].

    Regra:
    - O ciclo da Fatura Atual do mês `ano_ref/mes_ref` encerra no `dia_fechamento` desse mês
      e inicia no dia seguinte ao fechamento do mês anterior.
    - Compras realizadas após `fim_atual` (ex: dia 26 quando fecha dia 25) entram
      automaticamente na Próxima Fatura (`inicio_proxima` até `fim_proxima`).
    """
    ano_ant, mes_ant = _mes_anterior(ano_ref, mes_ref)
    ano_prox, mes_prox = _proximo_mes(ano_ref, mes_ref)

    fechamento_anterior = _data_segura(ano_ant, mes_ant, dia_fechamento)
    fechamento_atual = _data_segura(ano_ref, mes_ref, dia_fechamento)
    fechamento_proximo = _data_segura(ano_prox, mes_prox, dia_fechamento)

    inicio_atual = fechamento_anterior + timedelta(days=1)
    fim_atual = fechamento_atual
    inicio_proxima = fechamento_atual + timedelta(days=1)
    fim_proxima = fechamento_proximo

    return inicio_atual, fim_atual, inicio_proxima, fim_proxima


def calcular_dias_fechamento_vencimento(
    dia_fechamento: int, dia_vencimento: int, hoje: date | None = None
) -> tuple[int, int]:
    """Retorna (dias_para_fechamento, dias_para_vencimento) a partir de `hoje`."""
    hoje = hoje or date.today()

    fech_este_mes = _data_segura(hoje.year, hoje.month, dia_fechamento)
    if hoje <= fech_este_mes:
        prox_fechamento = fech_este_mes
    else:
        a_prox, m_prox = _proximo_mes(hoje.year, hoje.month)
        prox_fechamento = _data_segura(a_prox, m_prox, dia_fechamento)

    venc_este_mes = _data_segura(hoje.year, hoje.month, dia_vencimento)
    if hoje <= venc_este_mes:
        prox_vencimento = venc_este_mes
    else:
        a_prox, m_prox = _proximo_mes(hoje.year, hoje.month)
        prox_vencimento = _data_segura(a_prox, m_prox, dia_vencimento)

    return (prox_fechamento - hoje).days, (prox_vencimento - hoje).days


def obter_ou_criar_cartao_padrao(db: Session, card_id: int | None = None) -> CreditCard:
    """Retorna o cartão solicitado ou o cartão principal (criando um padrão se o banco estiver vazio)."""
    if card_id is not None:
        cartao = db.get(CreditCard, card_id)
        if cartao is None:
            raise HTTPException(404, "Cartão de crédito não encontrado.")
        return cartao

    cartao = db.scalars(select(CreditCard).order_by(CreditCard.id).limit(1)).first()
    if cartao is None:
        cartao = CreditCard(
            nome="Cartão Principal",
            limite_total_centavos=500_000,
            dia_fechamento=25,
            dia_vencimento=5,
        )
        db.add(cartao)
        db.commit()
        db.refresh(cartao)
    return cartao


def _parse_mes_referencia(mes: str | None, hoje: date, dia_fechamento: int) -> tuple[str, int, int]:
    """Se `mes` não for informado, usa o mês vigente (ou se for informado AAAA-MM, valida)."""
    if mes:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
            raise HTTPException(422, "Use o formato AAAA-MM no parâmetro 'mes'.")
        ano, m = int(mes[:4]), int(mes[5:])
        return f"{ano:04d}-{m:02d}", ano, m
    return f"{hoje.year:04d}-{hoje.month:02d}", hoje.year, hoje.month


def obter_resumo_cartao(
    db: Session,
    mes: str | None = None,
    card_id: int | None = None,
    hoje: date | None = None,
) -> schemas.CreditCardSummaryResponse:
    """Calcula fatura atual, próxima fatura, limite utilizado/disponível e extrato do cartão via SQL."""
    processar_recorrencias(db)
    hoje = hoje or date.today()
    cartao = obter_ou_criar_cartao_padrao(db, card_id)

    rotulo_mes, ano_ref, mes_ref = _parse_mes_referencia(mes, hoje, cartao.dia_fechamento)
    inicio_atual, fim_atual, inicio_proxima, fim_proxima = calcular_ciclos_fatura(
        cartao.dia_fechamento, ano_ref, mes_ref
    )

    filtro_cartao = (Transacao.tipo == SAIDA) & (
        (Transacao.credit_card_id == cartao.id)
        | (
            Transacao.credit_card_id.is_(None)
            & (Transacao.metodo_pagamento == "Cartão de Crédito")
        )
    )

    # Agregação SQL eficiente em uma única consulta
    somas = db.execute(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Transacao.data >= inicio_atual) & (Transacao.data <= fim_atual),
                            Transacao.valor_centavos,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("fatura_atual_centavos"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Transacao.data >= inicio_proxima) & (Transacao.data <= fim_proxima),
                            Transacao.valor_centavos,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("fatura_proxima_centavos"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            Transacao.data > fim_atual,
                            Transacao.valor_centavos,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("faturas_futuras_centavos"),
        ).where(filtro_cartao)
    ).one()

    fatura_atual_cent = int(somas.fatura_atual_centavos or 0)
    fatura_proxima_cent = int(somas.fatura_proxima_centavos or 0)
    faturas_futuras_cent = int(somas.faturas_futuras_centavos or 0)

    # Limite utilizado = fatura atual + faturas futuras em aberto
    utilizado_cent = fatura_atual_cent + faturas_futuras_cent
    disponivel_cent = cartao.limite_total_centavos - utilizado_cent

    limite_total = round(cartao.limite_total_centavos / 100, 2)
    limite_utilizado = round(utilizado_cent / 100, 2)
    limite_disponivel = round(disponivel_cent / 100, 2)

    percentual_utilizado = (
        round((utilizado_cent / cartao.limite_total_centavos) * 100, 1)
        if cartao.limite_total_centavos > 0
        else 0.0
    )
    alerta_limite = percentual_utilizado > 80.0

    dias_fech, dias_venc = calcular_dias_fechamento_vencimento(
        cartao.dia_fechamento, cartao.dia_vencimento, hoje
    )

    # Lista as transações do cartão (do início do ciclo atual até o fim do próximo ciclo)
    transacoes_rows = db.scalars(
        select(Transacao)
        .where(
            filtro_cartao,
            Transacao.data >= inicio_atual,
            Transacao.data <= fim_proxima,
        )
        .order_by(Transacao.data.desc(), Transacao.id.desc())
        .limit(50)
    ).all()

    return schemas.CreditCardSummaryResponse(
        card_id=cartao.id,
        nome_cartao=cartao.nome,
        dia_fechamento=cartao.dia_fechamento,
        dia_vencimento=cartao.dia_vencimento,
        mes_referencia=rotulo_mes,
        inicio_ciclo_atual=inicio_atual,
        fim_ciclo_atual=fim_atual,
        limite_total=limite_total,
        limite_utilizado=limite_utilizado,
        limite_disponivel=limite_disponivel,
        percentual_utilizado=percentual_utilizado,
        alerta_limite=alerta_limite,
        fatura_atual=round(fatura_atual_cent / 100, 2),
        fatura_proxima=round(fatura_proxima_cent / 100, 2),
        dias_para_fechamento=dias_fech,
        dias_para_vencimento=dias_venc,
        ultimas_transacoes_cartao=[_transacao_out(t) for t in transacoes_rows],
    )


# --------------------------------------------------------------------------- #
# Endpoints JSON (/api/v1/credit-card/...)                                    #
# --------------------------------------------------------------------------- #
@credit_card_router.get("/summary", response_model=schemas.CreditCardSummaryResponse)
def get_credit_card_summary(
    mes: Optional[str] = Query(None, description="Mês de referência AAAA-MM"),
    card_id: Optional[int] = Query(None, description="ID do cartão (opcional)"),
    db: Session = Depends(get_db),
):
    """Retorna o resumo completo de limite, faturas (atual e próxima), prazos e extrato do cartão."""
    return obter_resumo_cartao(db, mes=mes, card_id=card_id)


@credit_card_router.put("/config", response_model=schemas.CreditCardOut)
def atualizar_config_cartao(
    dados: schemas.CreditCardConfigIn,
    card_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    """Atualiza nome, limite total, dia de fechamento e dia de vencimento do cartão."""
    cartao = obter_ou_criar_cartao_padrao(db, card_id)
    cartao.nome = dados.nome.strip() or "Cartão Principal"
    cartao.limite_total_centavos = reais_para_centavos(dados.limite_total)
    cartao.dia_fechamento = dados.dia_fechamento
    cartao.dia_vencimento = dados.dia_vencimento
    db.commit()
    db.refresh(cartao)
    return schemas.CreditCardOut(
        id=cartao.id,
        nome=cartao.nome,
        limite_total=cartao.limite_total,
        dia_fechamento=cartao.dia_fechamento,
        dia_vencimento=cartao.dia_vencimento,
    )


# --------------------------------------------------------------------------- #
# Templates Jinja2 & Rotas HTMX com Out-of-Band Swaps (hx-swap-oob)           #
# --------------------------------------------------------------------------- #
_TEMPLATE_FRAGMENTOS = _jinja_env.from_string(
    """
<!-- 1. Barra de Progresso do Limite -->
<section id="cc-limit-bar" {% if oob %}hx-swap-oob="true"{% endif %}
  class="rounded-3xl bg-slate-800 p-5 border border-slate-700/80 shadow-xl">
  <div class="flex items-center justify-between mb-2">
    <div>
      <span class="text-xs uppercase tracking-wider font-semibold text-slate-400">
        💳 {{ s.nome_cartao }} · Limite Utilizado
      </span>
      <p class="text-lg font-extrabold text-slate-100 mt-0.5">
        {{ s.limite_utilizado | brl }}
        <span class="text-xs font-normal text-slate-400">de {{ s.limite_total | brl }}</span>
      </p>
    </div>
    <div class="text-right">
      <span class="text-xs uppercase tracking-wider text-slate-400 block">Disponível</span>
      <span class="text-lg font-extrabold {% if s.limite_disponivel < 0 %}text-red-400{% else %}text-emerald-400{% endif %}">
        {{ s.limite_disponivel | brl }}
      </span>
    </div>
  </div>

  <!-- Progress Bar Tailwind (Vermelha se > 80%) -->
  <div class="w-full h-4 bg-slate-900 rounded-full overflow-hidden border border-slate-700/70 p-0.5">
    <div class="h-full rounded-full transition-all duration-500 {% if s.alerta_limite %}bg-red-500{% elif s.percentual_utilizado > 50 %}bg-amber-500{% else %}bg-emerald-500{% endif %}"
         style="width: {{ [100, [0, s.percentual_utilizado] | max] | min }}%"></div>
  </div>

  <div class="flex items-center justify-between text-xs mt-2">
    <span class="{% if s.alerta_limite %}text-red-400 font-bold{% else %}text-slate-400{% endif %}">
      {% if s.alerta_limite %}
        ⚠️ Atenção: {{ s.percentual_utilizado }}% do limite comprometido (acima de 80%)
      {% else %}
        {{ s.percentual_utilizado }}% do limite utilizado
      {% endif %}
    </span>
    <span class="text-slate-400">Fecha dia {{ s.dia_fechamento }} · Vence dia {{ s.dia_vencimento }}</span>
  </div>
</section>

<!-- 2. Cards de Fatura Atual, Próxima Fatura e Aviso de Fechamento -->
<section id="cc-cards-summary" {% if oob %}hx-swap-oob="true"{% endif %} class="mt-4 space-y-3">
  <!-- Banner de aviso de fechamento -->
  <div class="rounded-2xl px-4 py-3 border flex items-center justify-between
    {% if s.dias_para_fechamento <= 3 %}bg-amber-500/15 border-amber-500/40 text-amber-200{% else %}bg-indigo-500/15 border-indigo-500/30 text-indigo-200{% endif %}">
    <div class="flex items-center gap-2.5 text-sm font-medium">
      <span class="text-lg">🗓️</span>
      <span>
        {% if s.dias_para_fechamento == 0 %}
          <strong>A fatura fecha hoje!</strong> Compras a partir de amanhã entram no próximo ciclo.
        {% elif s.dias_para_fechamento == 1 %}
          Falta <strong>1 dia</strong> para o fechamento da fatura (dia {{ s.dia_fechamento }}).
        {% else %}
          Faltam <strong>{{ s.dias_para_fechamento }} dias</strong> para o fechamento da fatura (dia {{ s.dia_fechamento }}).
        {% endif %}
      </span>
    </div>
    <span class="text-xs px-2.5 py-1 rounded-full bg-slate-900/60 text-slate-300 whitespace-nowrap ml-2">
      Vencimento: {{ s.dias_para_vencimento }}d
    </span>
  </div>

  <!-- Dupla de Cards: Fatura Atual vs Próxima Fatura -->
  <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
    <article class="rounded-3xl bg-gradient-to-br from-rose-600/25 to-slate-800 p-5 border border-rose-500/40 shadow-lg">
      <div class="flex items-center justify-between">
        <span class="text-xs uppercase tracking-wider font-semibold text-rose-200">Fatura Atual</span>
        <span class="text-xs px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/30">
          Ciclo {{ s.inicio_ciclo_atual.strftime('%d/%m') }} a {{ s.fim_ciclo_atual.strftime('%d/%m') }}
        </span>
      </div>
      <p id="cc-fatura-atual-valor" class="text-3xl font-extrabold text-rose-400 mt-2">
        {{ s.fatura_atual | brl }}
      </p>
      <p class="text-xs text-slate-400 mt-1">
        Compras até dia {{ s.dia_fechamento }} entram nesta fatura
      </p>
    </article>

    <article class="rounded-3xl bg-gradient-to-br from-amber-600/20 to-slate-800 p-5 border border-amber-500/30 shadow-lg">
      <div class="flex items-center justify-between">
        <span class="text-xs uppercase tracking-wider font-semibold text-amber-200">Próxima Fatura</span>
        <span class="text-xs px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30">
          Após dia {{ s.dia_fechamento }}
        </span>
      </div>
      <p id="cc-fatura-proxima-valor" class="text-3xl font-extrabold text-amber-400 mt-2">
        {{ s.fatura_proxima | brl }}
      </p>
      <p class="text-xs text-slate-400 mt-1">
        Compras após o fechamento caem no mês seguinte
      </p>
    </article>
  </div>
</section>

<!-- 3. Tabela de Extrato Exclusivo do Cartão -->
<section id="cc-transactions-container" {% if oob %}hx-swap-oob="true"{% endif %}
  class="mt-5 rounded-3xl bg-slate-800 p-5 border border-slate-700/80 shadow-xl">
  <div class="flex items-center justify-between mb-3">
    <div>
      <h2 class="text-sm uppercase tracking-wider font-semibold text-slate-300">Extrato do Cartão</h2>
      <p class="text-xs text-slate-400">Lançamentos do ciclo selecionado ({{ s.mes_referencia }})</p>
    </div>
    <span class="text-xs px-2.5 py-1 rounded-full bg-slate-700 text-slate-300 font-medium">
      {{ s.ultimas_transacoes_cartao | length }} itens
    </span>
  </div>

  {% if s.ultimas_transacoes_cartao %}
  <div class="overflow-x-auto">
    <table class="w-full text-left border-collapse">
      <thead>
        <tr class="border-b border-slate-700 text-xs uppercase text-slate-400">
          <th class="py-2.5 pr-2">Compra / Categoria</th>
          <th class="py-2.5 px-2">Ciclo</th>
          <th class="py-2.5 px-2 text-right">Data</th>
          <th class="py-2.5 pl-2 text-right">Valor</th>
          <th class="py-2.5 pl-2 text-right w-10"></th>
        </tr>
      </thead>
      <tbody id="cc-transactions-tbody" class="divide-y divide-slate-700/70 text-sm">
        {% for t in s.ultimas_transacoes_cartao %}
        {% set eh_proxima = t.data > s.fim_ciclo_atual %}
        <tr class="hover:bg-slate-700/30 transition-colors">
          <td class="py-3 pr-2">
            <p class="font-semibold text-slate-100 truncate max-w-[160px] sm:max-w-xs">{{ t.nome }}</p>
            <div class="flex items-center gap-1.5 mt-0.5">
              <span class="w-2 h-2 rounded-full" style="background: {{ t.cor or '#64748b' }}"></span>
              <span class="text-xs text-slate-400">{{ t.categoria or 'Sem categoria' }}</span>
            </div>
          </td>
          <td class="py-3 px-2">
            {% if eh_proxima %}
              <span class="text-xs px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30">
                Próxima
              </span>
            {% else %}
              <span class="text-xs px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/30">
                Atual
              </span>
            {% endif %}
          </td>
          <td class="py-3 px-2 text-right text-xs text-slate-400 whitespace-nowrap">{{ t.data | data_curta }}</td>
          <td class="py-3 pl-2 text-right font-bold text-rose-400 whitespace-nowrap">{{ t.valor | brl }}</td>
          <td class="py-3 pl-2 text-right">
            <button type="button"
              hx-delete="/api/v1/credit-card/htmx/transactions/{{ t.id }}?mes={{ s.mes_referencia }}"
              hx-swap="none"
              class="text-slate-400 hover:text-red-400 px-2 py-1 rounded-lg"
              title="Apagar compra">🗑</button>
          </td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="py-8 text-center text-slate-500 text-sm">
    Nenhuma compra no cartão registrada neste ciclo.
  </p>
  {% endif %}
</section>
"""
)


def _renderizar_fragmentos(resumo: schemas.CreditCardSummaryResponse, oob: bool) -> str:
    return _TEMPLATE_FRAGMENTOS.render(s=resumo, oob=oob)


def _parse_valor_form(valor_str: str) -> float:
    s = str(valor_str or "").strip().replace("R$", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        v = float(s)
    except ValueError as exc:
        raise HTTPException(422, "Valor monetário inválido.") from exc
    if v <= 0:
        raise HTTPException(422, "O valor deve ser maior que zero.")
    return v


@credit_card_router.get("/htmx/panel", response_class=HTMLResponse)
def htmx_credit_card_panel(
    mes: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Retorna o painel HTML do cartão para carregamento ou filtro assíncrono de mês (hx-get)."""
    resumo = obter_resumo_cartao(db, mes=mes)
    return HTMLResponse(content=_renderizar_fragmentos(resumo, oob=False))


@credit_card_router.post("/htmx/transactions", response_class=HTMLResponse)
def htmx_criar_transacao_cartao(
    valor: str = Form(...),
    nome: str = Form(""),
    categoria_id: Optional[str] = Form(None),
    data: Optional[str] = Form(None),
    mes_atual: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Registra uma nova compra no cartão via hx-post e devolve fragmentos OOB (hx-swap-oob)."""
    cartao = obter_ou_criar_cartao_padrao(db)
    valor_float = _parse_valor_form(valor)
    centavos = reais_para_centavos(valor_float)

    cat_id: Optional[int] = int(categoria_id) if (categoria_id and categoria_id.isdigit()) else None
    nome_limpo = nome.strip()
    if cat_id is None:
        cat_id = Classificador(db).categoria_para(nome_limpo, SAIDA)
    if not nome_limpo:
        cat_obj = db.get(Categoria, cat_id) if cat_id else None
        nome_limpo = cat_obj.nome if cat_obj else "Compra no Cartão"

    if data:
        try:
            data_compra = datetime.strptime(data.strip(), "%Y-%m-%d").date()
        except ValueError as exc:
            raise HTTPException(422, "Data inválida. Use AAAA-MM-DD.") from exc
    else:
        data_compra = date.today()

    nova = Transacao(
        tipo=SAIDA,
        valor_centavos=centavos,
        nome=nome_limpo[:120],
        categoria_id=cat_id,
        data=data_compra,
        origem="manual",
        metodo_pagamento="Cartão de Crédito",
        credit_card_id=cartao.id,
    )
    db.add(nova)
    db.commit()

    resumo = obter_resumo_cartao(db, mes=mes_atual)
    html_oob = _renderizar_fragmentos(resumo, oob=True)

    triggers = {
        "showToast": {
            "message": f"Compra '{nome_limpo}' ({_jinja_env.filters['brl'](valor_float)}) lançada no cartão!",
            "type": "success",
        },
        "closeCreditModal": True,
    }
    return HTMLResponse(
        content=html_oob,
        headers={"HX-Trigger": json.dumps(triggers)},
    )


@credit_card_router.delete("/htmx/transactions/{transacao_id}", response_class=HTMLResponse)
def htmx_apagar_transacao_cartao(
    transacao_id: int,
    mes: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Remove uma transação do cartão via hx-delete e atualiza a tela via hx-swap-oob."""
    t = db.get(Transacao, transacao_id)
    if t is None:
        raise HTTPException(404, "Transação não encontrada.")
    nome_removido = t.nome
    db.delete(t)
    db.commit()

    resumo = obter_resumo_cartao(db, mes=mes)
    html_oob = _renderizar_fragmentos(resumo, oob=True)
    triggers = {
        "showToast": {
            "message": f"Lançamento '{nome_removido}' removido do cartão.",
            "type": "success",
        }
    }
    return HTMLResponse(
        content=html_oob,
        headers={"HX-Trigger": json.dumps(triggers)},
    )


@credit_card_router.post("/htmx/config", response_class=HTMLResponse)
def htmx_atualizar_config_cartao(
    nome: str = Form("Cartão Principal"),
    limite_total: str = Form(...),
    dia_fechamento: int = Form(...),
    dia_vencimento: int = Form(...),
    mes_atual: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Atualiza limite e datas do cartão via modal HTMX e retorna fragmentos OOB atualizados."""
    if not (1 <= dia_fechamento <= 31 and 1 <= dia_vencimento <= 31):
        raise HTTPException(422, "Os dias de fechamento e vencimento devem estar entre 1 e 31.")

    limite_float = _parse_valor_form(limite_total)
    cartao = obter_ou_criar_cartao_padrao(db)
    cartao.nome = nome.strip() or "Cartão Principal"
    cartao.limite_total_centavos = reais_para_centavos(limite_float)
    cartao.dia_fechamento = dia_fechamento
    cartao.dia_vencimento = dia_vencimento
    db.commit()

    resumo = obter_resumo_cartao(db, mes=mes_atual)
    html_oob = _renderizar_fragmentos(resumo, oob=True)
    triggers = {
        "showToast": {
            "message": "Configurações do cartão atualizadas!",
            "type": "success",
        },
        "closeConfigModal": True,
    }
    return HTMLResponse(
        content=html_oob,
        headers={"HX-Trigger": json.dumps(triggers)},
    )
