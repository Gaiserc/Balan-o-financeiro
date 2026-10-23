// Balanço Pessoal — frontend (JS puro + Tailwind + Estética Steam Glassmorphism). Sem build.
const $app = document.getElementById("app");
const state = {
  view: "dashboard",
  mes: mesAtual(),
  categorias: [],
  tipo: null,
  catId: null,
  metodo: "Pix/Débito",
  recorrente: false,
  settings: window.__INITIAL_SETTINGS__ || {
    nome_exibicao: "Erick",
    titulo_perfil: "Nível 42 · Controle Financeiro",
    avatar_url: "/icon.svg",
    background_gif_url: "",
    button_color: "#10b981",
  },
};

// ------------------------------ utilidades ---------------------------------
function mesAtual() { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; }
function mudarMes(mes, delta) {
  const [a, m] = mes.split("-").map(Number);
  const d = new Date(a, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}
const MESES = ["Janeiro","Fevereiro","Março","Abril","Maio","Junho","Julho","Agosto","Setembro","Outubro","Novembro","Dezembro"];
const nomeMes = (mes) => { const [a, m] = mes.split("-"); return `${MESES[m - 1]} ${a}`; };
const brl = (n) => n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const dataCurta = (iso) => iso.split("-").reverse().slice(0, 2).join("/");
const $ = (sel, root = document) => root.querySelector(sel);

// Glassmorphism padrão (Efeito Vidro estilo Steam)
const GLASS = "bg-gray-900/60 backdrop-blur-md border border-white/10 text-white";

function aplicarTemaSteam(s) {
  if (!s) return;
  state.settings = { ...state.settings, ...s };
  const cor = state.settings.button_color || "#10b981";
  document.documentElement.style.setProperty("--btn-color", cor);
  document.body.style.backgroundImage = state.settings.background_gif_url
    ? `url('${state.settings.background_gif_url}')`
    : "none";
  const $av = $("#steam-avatar");
  const $nm = $("#steam-name");
  const $tt = $("#steam-title");
  if ($av) $av.src = state.settings.avatar_url || "/icon.svg";
  if ($nm) $nm.textContent = state.settings.nome_exibicao || "Erick";
  if ($tt) $tt.textContent = state.settings.titulo_perfil || "Nível 42 · Controle Financeiro";
}

// aceita "12,50", "1.234,56" e "12.50"
function lerValor(txt) {
  let s = String(txt).trim().replace(/[^\d.,]/g, "");
  if (s.includes(",")) s = s.replace(/\./g, "").replace(",", ".");
  const n = parseFloat(s);
  return Number.isFinite(n) ? n : NaN;
}

const TOKEN_KEY = "balanco_token";
class SessaoExpirada extends Error {
  constructor() { super("Sessão expirada. Entre novamente."); }
}

async function api(path, opts = {}) {
  const token = localStorage.getItem(TOKEN_KEY);
  const headers = { ...(opts.headers || {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) };
  const res = await fetch(path, { ...opts, headers });
  if (res.status === 401) {
    localStorage.removeItem(TOKEN_KEY);
    throw new SessaoExpirada();
  }
  if (res.status === 204) return null;
  const corpo = await res.json().catch(() => ({}));
  if (!res.ok) {
    const det = corpo.detail;
    throw new Error(typeof det === "string" ? det : "Algo deu errado. Confira os dados.");
  }
  return corpo;
}
const post = (path, body, method = "POST") =>
  api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

let toastTimer;
function toast(msg, erro = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.className = `fixed left-1/2 -translate-x-1/2 bottom-24 z-50 px-5 py-3 rounded-full text-sm font-medium shadow-lg ${erro ? "bg-red-600" : "btn-dynamic"} text-white`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2800);
}

// ------------------------------ navegação ----------------------------------
function ir(view) {
  state.view = view;
  if (view === "lancar") { state.tipo = null; state.recorrente = false; }
  document.querySelectorAll("[data-nav]").forEach((b) => {
    const ativo = b.dataset.nav === view;
    b.classList.toggle("font-bold", ativo);
    b.classList.toggle("text-slate-300", !ativo);
    b.style.color = ativo ? (state.settings.button_color || "#10b981") : "";
  });
  return render();
}
document.querySelectorAll("[data-nav]").forEach((b) => b.addEventListener("click", () => ir(b.dataset.nav)));
if ($("#btn-fixas-top")) $("#btn-fixas-top").onclick = () => ir("fixas");

async function render() {
  try {
    if (!state.categorias.length) {
      const [cats, tema] = await Promise.all([
        api("/api/categorias"),
        fetch("/api/v1/settings/theme").then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ]);
      state.categorias = cats;
      if (tema) aplicarTemaSteam(tema);
    }
    await ({ dashboard: telaDashboard, lancar: telaLancar, auto: telaAuto, fixas: telaFixas }[state.view])();
  } catch (e) {
    if (e instanceof SessaoExpirada) return telaLogin("Sessão expirada. Entre novamente.");
    $app.innerHTML = `<p class="mt-20 text-center text-red-400">${esc(e.message)}</p>
      <button id="retry" class="mt-4 mx-auto block px-4 py-2 ${GLASS} rounded-lg">Tentar de novo</button>`;
    $("#retry").onclick = render;
  }
}

// ------------------------------ DASHBOARD ----------------------------------
async function telaDashboard() {
  const [d, cc] = await Promise.all([
    api(`/api/dashboard?mes=${state.mes}`),
    api(`/api/v1/credit-card/summary?mes=${state.mes}`),
  ]);
  const ok = d.status === "positivo";
  const ehMesAtual = state.mes === mesAtual();
  const larguraLimite = Math.min(100, Math.max(0, cc.percentual_utilizado));
  const corBarra = cc.alerta_limite ? "bg-red-500" : (cc.percentual_utilizado > 50 ? "bg-amber-500" : "bg-emerald-500");

  $app.innerHTML = `
    <header class="flex items-center justify-between py-3">
      <button id="mes-ant" class="w-10 h-10 rounded-full ${GLASS} text-xl">‹</button>
      <h1 class="font-bold tracking-wide">${nomeMes(d.mes)}</h1>
      <button id="mes-prox" class="w-10 h-10 rounded-full ${GLASS} text-xl ${ehMesAtual ? "opacity-30" : ""}">›</button>
    </header>

    <section class="rounded-3xl p-6 ${GLASS} shadow-2xl" style="border-color: ${ok ? "rgba(16,185,129,0.4)" : "rgba(239,68,68,0.4)"}">
      <p class="text-xs uppercase tracking-wider text-slate-300">O que tenho</p>
      <p class="text-4xl font-extrabold mt-1 ${ok ? "text-emerald-400" : "text-red-400"}">${brl(d.o_que_tenho)}</p>
      <p class="text-xs text-slate-300 mt-2">Saldo das contas ${brl(d.saldo_contas)} + entradas do mês ${brl(d.entradas_mes)}</p>
      <div class="mt-4 flex flex-wrap items-center gap-2">
        <div class="inline-flex items-center gap-2 bg-black/40 border border-white/10 rounded-full px-4 py-2 text-xs font-semibold">
          ${ok ? `✅ Sobram ${brl(d.sobra)}` : `⚠️ Faltam ${brl(Math.abs(d.sobra))}`}
        </div>
        <a href="/stats.html?ano=${d.mes.split("-")[0]}&mes=${Number(d.mes.split("-")[1])}"
           class="inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-bold text-white shadow"
           style="background-color: var(--btn-color)">
          📈 Insights do mês
        </a>
      </div>
    </section>

    <!-- Seção Protagonista: Cartão de Crédito (Glassmorphism) -->
    <section class="mt-5 rounded-3xl ${GLASS} p-5 shadow-xl">
      <div class="flex items-center justify-between mb-3">
        <div>
          <span class="text-xs uppercase tracking-wider font-bold text-rose-400">💳 ${esc(cc.nome_cartao)}</span>
          <p class="text-xs text-slate-300">
            ${cc.fatura_fechada_manualmente ? "🔒 Fatura fechada manualmente" : `Fecha em ${cc.dias_para_fechamento}d (dia ${cc.dia_fechamento})`} · Vence dia ${cc.dia_vencimento}
          </p>
        </div>
        <a href="/credit_card.html" class="text-xs font-bold px-3 py-1.5 rounded-full bg-white/10 border border-white/10 hover:bg-white/20">
          Gerenciar →
        </a>
      </div>

      <div class="grid grid-cols-2 gap-3 mb-3">
        <div class="rounded-2xl bg-black/35 p-3 border border-white/10">
          <span class="text-[11px] uppercase tracking-wider text-slate-300">Fatura Atual</span>
          <p class="text-xl font-extrabold text-rose-400 mt-0.5">${brl(cc.fatura_atual)}</p>
        </div>
        <div class="rounded-2xl bg-black/35 p-3 border border-white/10">
          <span class="text-[11px] uppercase tracking-wider text-slate-300">Próxima Fatura</span>
          <p class="text-xl font-extrabold text-amber-400 mt-0.5">${brl(cc.fatura_proxima)}</p>
        </div>
      </div>

      <div class="flex justify-between text-xs mb-1">
        <span class="${cc.alerta_limite ? "text-red-400 font-bold" : "text-slate-300"}">
          Limite usado: ${brl(cc.limite_utilizado)} (${cc.percentual_utilizado}%)
        </span>
        <span class="text-emerald-400 font-semibold">Disp: ${brl(cc.limite_disponivel)}</span>
      </div>
      <div class="h-3 bg-black/50 rounded-full overflow-hidden border border-white/10 p-0.5">
        <div class="h-full rounded-full ${corBarra}" style="width:${larguraLimite}%"></div>
      </div>

      <div class="mt-3 flex gap-2">
        <button id="btn-rapido-cartao" type="button"
          class="flex-1 py-2.5 rounded-2xl text-xs font-bold text-white shadow"
          style="background-color: var(--btn-color)">
          + Despesa no Cartão
        </button>
        <a href="/credit_card.html"
          class="px-4 py-2.5 rounded-2xl bg-white/10 hover:bg-white/20 border border-white/10 text-xs font-semibold text-white">
          Fatura / Pagar
        </a>
      </div>
    </section>

    <section class="mt-5 rounded-3xl ${GLASS} p-5 shadow-xl">
      <div class="flex items-baseline justify-between">
        <h2 class="text-sm uppercase tracking-wide text-slate-300">Com o que gastei</h2>
        <p class="text-xl font-bold text-red-400">${brl(d.gasto_total)}</p>
      </div>
      ${d.por_categoria.length ? `<ul class="mt-4 space-y-3">${d.por_categoria.map((c) => `
        <li>
          <div class="flex justify-between text-sm"><span>${esc(c.categoria)}</span>
            <span class="text-slate-200">${brl(c.total)} · ${c.percentual.toFixed(0)}%</span></div>
          <div class="h-2 bg-black/50 rounded-full mt-1 overflow-hidden">
            <div class="h-full rounded-full" style="width:${c.percentual}%;background:${esc(c.cor)}"></div></div>
        </li>`).join("")}</ul>`
        : `<p class="mt-4 text-slate-400 text-sm">Nenhuma saída neste mês.</p>`}
    </section>

    <section class="mt-5 rounded-3xl ${GLASS} p-5 shadow-xl">
      <h2 class="text-sm uppercase tracking-wide text-slate-300 mb-2">Últimos lançamentos</h2>
      ${d.ultimas.length ? `<ul class="divide-y divide-white/10">${d.ultimas.map((t) => `
        <li class="py-3 flex items-center gap-3 cursor-pointer" data-del="${t.id}" data-nome="${esc(t.nome)}">
          <span class="w-2 h-8 rounded-full" style="background:${esc(t.cor || "#64748b")}"></span>
          <div class="flex-1 min-w-0">
            <p class="truncate">${esc(t.nome)}</p>
            <p class="text-xs text-slate-300">${dataCurta(t.data)} · ${esc(t.categoria || "Sem categoria")}${t.origem !== "manual" ? " · " + t.origem : ""}</p>
          </div>
          <span class="font-semibold ${t.tipo === "entrada" ? "text-emerald-400" : "text-red-400"}">${t.tipo === "entrada" ? "+" : "−"}${brl(t.valor)}</span>
        </li>`).join("")}</ul><p class="text-xs text-slate-400 mt-2">Toque em um lançamento para apagar.</p>`
        : `<p class="text-slate-400 text-sm">Nada por aqui ainda.</p>`}
    </section>`;

  $("#mes-ant").onclick = () => { state.mes = mudarMes(state.mes, -1); render(); };
  $("#mes-prox").onclick = () => { if (!ehMesAtual) { state.mes = mudarMes(state.mes, 1); render(); } };
  $("#btn-rapido-cartao").onclick = () => {
    state.view = "lancar";
    state.tipo = "saida";
    state.catId = null;
    state.metodo = "Cartão de Crédito";
    render();
  };
  document.querySelectorAll("[data-del]").forEach((li) => li.onclick = async () => {
    if (!confirm(`Apagar "${li.dataset.nome}"?`)) return;
    await api(`/api/transacoes/${li.dataset.del}`, { method: "DELETE" });
    toast("Apagado"); render();
  });
}

// ------------------------------ LANÇAR -------------------------------------
async function telaLancar() {
  if (!state.tipo) {
    $app.innerHTML = `
      <div class="min-h-[68vh] flex flex-col justify-center gap-5 pt-4">
        <button id="b-entrada" class="h-40 rounded-3xl ${GLASS} text-4xl font-extrabold shadow-xl" style="background-color: var(--btn-color)">+ Entrada</button>
        <button id="b-saida" class="h-40 rounded-3xl bg-red-600/80 backdrop-blur-md border border-white/10 text-white text-4xl font-extrabold shadow-xl">− Saída</button>
      </div>`;
    $("#b-entrada").onclick = () => abrirForm("entrada");
    $("#b-saida").onclick = () => abrirForm("saida");
    return;
  }

  const cats = state.categorias.filter((c) => c.tipo === state.tipo);
  if (!cats.some((c) => c.id === state.catId)) state.catId = cats[0]?.id ?? null;
  const cor = state.tipo === "entrada" ? "emerald" : "red";

  $app.innerHTML = `
    <form id="form" class="pt-4 flex flex-col gap-4">
      <div class="flex items-center justify-between">
        <button type="button" id="voltar" class="text-slate-300 py-2">← Voltar</button>
        <h1 class="text-xl font-bold text-${cor}-400">${state.tipo === "entrada" ? "+ Entrada" : "− Saída"}</h1>
        <span class="w-16"></span>
      </div>
      <div class="rounded-3xl ${GLASS} p-5 text-center">
        <label class="text-xs uppercase tracking-wide text-slate-300">Valor</label>
        <div class="flex items-center justify-center gap-2 mt-1">
          <span class="text-2xl text-slate-300">R$</span>
          <input id="valor" inputmode="decimal" autocomplete="off" placeholder="0,00" required
            class="w-48 bg-transparent text-5xl font-extrabold text-center outline-none select-text placeholder-slate-500">
        </div>
      </div>
      <input id="nome" maxlength="120" autocomplete="off" placeholder="Nome (opcional)"
        class="rounded-2xl ${GLASS} px-4 py-4 outline-none select-text">
      <div>
        <p class="text-xs uppercase tracking-wide text-slate-300 mb-2">Categoria</p>
        <div class="flex flex-wrap gap-2">${cats.map((c) => `
          <button type="button" data-cat="${c.id}" class="px-4 py-2 rounded-full border text-sm
            ${c.id === state.catId ? "btn-dynamic border-white/30 font-bold" : `${GLASS}`}">${esc(c.nome)}</button>`).join("")}
        </div>
      </div>
      ${state.tipo === "saida" ? `
      <div>
        <p class="text-xs uppercase tracking-wide text-slate-300 mb-2">Método de Pagamento</p>
        <div class="flex flex-wrap gap-2">${["Pix/Débito", "Cartão de Crédito", "Dinheiro"].map((m) => `
          <button type="button" data-metodo="${m}" class="px-4 py-2 rounded-full border text-sm
            ${m === state.metodo ? "btn-dynamic border-white/30 font-bold" : `${GLASS}`}">${m === "Cartão de Crédito" ? "💳 " + m : m}</button>`).join("")}
        </div>
      </div>` : ""}
      <label class="flex items-center gap-3 ${GLASS} rounded-2xl px-4 py-4">
        <input id="rec" type="checkbox" class="w-5 h-5 accent-emerald-500" ${state.recorrente ? "checked" : ""}>
        <span>🔁 Repetir todo mês</span>
      </label>
      <button class="h-16 rounded-2xl text-xl font-bold text-white shadow-lg" style="background-color: var(--btn-color)">Salvar</button>
    </form>`;

  $("#valor").focus();
  $("#voltar").onclick = () => { state.tipo = null; render(); };
  document.querySelectorAll("[data-cat]").forEach((b) => b.onclick = () => {
    state.catId = +b.dataset.cat;
    state.recorrente = $("#rec").checked;
    const v = $("#valor").value, n = $("#nome").value;
    render().then(() => { $("#valor").value = v; $("#nome").value = n; });
  });
  document.querySelectorAll("[data-metodo]").forEach((b) => b.onclick = () => {
    state.metodo = b.dataset.metodo;
    state.recorrente = $("#rec").checked;
    const v = $("#valor").value, n = $("#nome").value;
    render().then(() => { $("#valor").value = v; $("#nome").value = n; });
  });
  $("#form").onsubmit = async (ev) => {
    ev.preventDefault();
    const valor = lerValor($("#valor").value);
    if (!(valor > 0)) return toast("Digite um valor válido", true);
    try {
      await post("/api/transacoes", {
        tipo: state.tipo, valor, nome: $("#nome").value.trim() || null,
        categoria_id: state.catId,
        metodo_pagamento: state.tipo === "saida" ? state.metodo : "Pix/Débito",
        recorrente: $("#rec").checked,
      });
      toast("Salvo ✓");
      state.tipo = null; state.recorrente = false; state.metodo = "Pix/Débito";
      ir("dashboard");
    } catch (e) { toast(e.message, true); }
  };
}
function abrirForm(tipo) { state.tipo = tipo; state.catId = null; state.metodo = "Pix/Débito"; render(); }

// ------------------------------ AUTOMÁTICO ---------------------------------
async function telaAuto() {
  $app.innerHTML = `
    <h1 class="text-xl font-bold py-4">⚡ Automático</h1>

    <section class="rounded-3xl ${GLASS} p-5">
      <h2 class="font-semibold">Colar Pix / SMS do cartão</h2>
      <p class="text-sm text-slate-300 mt-1">Cole o comprovante: eu leio valor, destino e data.</p>
      <button id="colar" class="mt-4 w-full h-14 rounded-2xl font-bold text-white" style="background-color: var(--btn-color)">📋 Colar e registrar</button>
      <textarea id="texto" rows="3" placeholder="…ou cole o texto aqui"
        class="mt-3 w-full rounded-2xl bg-black/40 border border-white/10 p-3 text-sm outline-none select-text"></textarea>
      <button id="enviar-texto" class="mt-2 w-full h-12 rounded-2xl bg-white/10 border border-white/10 font-semibold">Registrar texto</button>
      <div id="resultado-texto" class="mt-3"></div>
    </section>

    <section class="mt-5 rounded-3xl ${GLASS} p-5">
      <h2 class="font-semibold">Importar extrato (OFX / CSV)</h2>
      <p class="text-sm text-slate-300 mt-1">Classifico as despesas em lote. Importar o mesmo arquivo de novo não duplica.</p>
      <label class="flex items-center gap-2 mt-3 text-sm"><input id="cartao" type="checkbox" class="accent-emerald-500">
        É fatura de cartão (valores positivos são gastos)</label>
      <input id="arquivo" type="file" accept=".ofx,.qfx,.csv,.txt" class="hidden">
      <button id="escolher" class="mt-3 w-full h-14 rounded-2xl font-bold text-white" style="background-color: var(--btn-color)">📄 Escolher arquivo</button>
      <div id="resultado-import" class="mt-3 text-sm"></div>
    </section>`;

  $("#colar").onclick = async () => {
    try {
      const txt = await navigator.clipboard.readText();
      if (!txt.trim()) return toast("Área de transferência vazia", true);
      $("#texto").value = txt;
      await registrarTexto(txt);
    } catch { toast("Sem permissão para colar. Cole na caixa abaixo.", true); }
  };
  $("#enviar-texto").onclick = () => registrarTexto($("#texto").value);
  $("#escolher").onclick = () => $("#arquivo").click();
  $("#arquivo").onchange = async (ev) => {
    const f = ev.target.files[0];
    if (!f) return;
    const box = $("#resultado-import");
    box.textContent = "Importando…";
    const fd = new FormData(); fd.append("arquivo", f);
    try {
      const r = await api(`/api/automacao/importar?cartao=${$("#cartao").checked}`, { method: "POST", body: fd });
      box.innerHTML = `<p class="text-emerald-400 font-semibold">✓ ${r.importadas} lançamentos importados</p>
        <p class="text-slate-200">Entradas ${brl(r.total_entradas)} · Saídas ${brl(r.total_saidas)}</p>
        <p class="text-slate-300">${r.duplicadas} já existiam · ${r.ignoradas} ignorados · ${r.sem_categoria} em “Outros”</p>`;
    } catch (e) {
      if (e instanceof SessaoExpirada) throw e;
      box.innerHTML = `<p class="text-red-400">${esc(e.message)}</p>`;
    }
  };
}

async function registrarTexto(texto) {
  const box = $("#resultado-texto");
  if (!texto.trim()) return toast("Cole um texto primeiro", true);
  try {
    const r = await post("/api/automacao/texto", { texto, registrar: true });
    const t = r.transacao;
    box.innerHTML = `
      <div class="rounded-2xl bg-black/40 border border-white/10 p-4">
        <p class="text-emerald-400 font-semibold">✓ Registrado</p>
        <p class="mt-1 text-lg font-bold ${t.tipo === "entrada" ? "text-emerald-400" : "text-red-400"}">
          ${t.tipo === "entrada" ? "+" : "−"}${brl(t.valor)}</p>
        <p>${esc(t.nome)} · ${dataCurta(t.data)} · ${esc(t.categoria || "")}</p>
        ${r.avisos.map((a) => `<p class="text-xs text-amber-400 mt-1">⚠ ${esc(a)}</p>`).join("")}
        <button id="desfazer" class="mt-3 text-sm underline text-slate-300">Desfazer</button>
      </div>`;
    $("#texto").value = "";
    $("#desfazer").onclick = async () => {
      await api(`/api/transacoes/${t.id}`, { method: "DELETE" });
      box.innerHTML = `<p class="text-slate-300 text-sm">Lançamento desfeito.</p>`;
    };
  } catch (e) {
    if (e instanceof SessaoExpirada) throw e;
    box.innerHTML = `<p class="text-red-400 text-sm">${esc(e.message)}</p>`;
  }
}

// ------------------------------ FIXAS --------------------------------------
async function telaFixas() {
  const [recs, conta] = await Promise.all([api("/api/recorrencias"), api("/api/conta")]);
  const cats = state.categorias.filter((c) => c.tipo === "saida");
  $app.innerHTML = `
    <h1 class="text-xl font-bold py-4">🔁 Contas fixas</h1>
    <section class="rounded-3xl ${GLASS} p-5">
      ${recs.length ? `<ul class="divide-y divide-white/10">${recs.map((r) => `
        <li class="py-3 flex items-center gap-3 ${r.ativa ? "" : "opacity-50"}">
          <div class="flex-1 min-w-0"><p class="truncate">${esc(r.nome)}</p>
            <p class="text-xs text-slate-300">todo dia ${r.dia_do_mes} · ${esc(r.categoria || "")}</p></div>
          <span class="font-semibold ${r.tipo === "entrada" ? "text-emerald-400" : "text-red-400"}">${brl(r.valor)}</span>
          <button data-pausar="${r.id}" data-ativa="${r.ativa}" class="text-lg" title="Pausar/retomar">${r.ativa ? "⏸" : "▶️"}</button>
          <button data-apagar="${r.id}" class="text-lg" title="Remover">🗑</button>
        </li>`).join("")}</ul>` : `<p class="text-slate-400 text-sm">Nenhuma conta fixa ainda.</p>`}
    </section>

    <form id="nova-fixa" class="mt-5 rounded-3xl ${GLASS} p-5 flex flex-col gap-3">
      <h2 class="font-semibold">Nova conta fixa</h2>
      <input id="f-nome" placeholder="Nome (ex: Netflix)" required class="rounded-xl bg-black/40 border border-white/10 px-4 py-3 outline-none select-text">
      <div class="flex gap-3">
        <input id="f-valor" inputmode="decimal" placeholder="Valor" required class="w-1/2 rounded-xl bg-black/40 border border-white/10 px-4 py-3 outline-none select-text">
        <input id="f-dia" type="number" min="1" max="31" placeholder="Dia" required class="w-1/2 rounded-xl bg-black/40 border border-white/10 px-4 py-3 outline-none select-text">
      </div>
      <select id="f-cat" class="rounded-xl bg-black/40 border border-white/10 px-4 py-3 outline-none">
        <option value="">Categoria automática</option>
        ${cats.map((c) => `<option value="${c.id}">${esc(c.nome)}</option>`).join("")}
      </select>
      <button class="h-12 rounded-xl font-bold text-white" style="background-color: var(--btn-color)">Adicionar</button>
    </form>

    <form id="saldo" class="mt-5 rounded-3xl ${GLASS} p-5 flex flex-col gap-3">
      <h2 class="font-semibold">Saldo inicial das contas</h2>
      <p class="text-sm text-slate-300">Quanto você tinha nas contas quando começou a usar o app.</p>
      <input id="s-valor" inputmode="decimal" value="${conta.saldo_inicial.toFixed(2).replace(".", ",")}" class="rounded-xl bg-black/40 border border-white/10 px-4 py-3 outline-none select-text">
      <button class="h-12 rounded-xl font-bold text-white" style="background-color: var(--btn-color)">Salvar saldo</button>
    </form>

    <section class="mt-5 rounded-3xl ${GLASS} p-5 flex flex-col gap-3">
      <h2 class="font-semibold">Conta &amp; Customização</h2>
      <a href="/settings.html" class="h-12 rounded-xl flex items-center justify-center font-bold text-white" style="background-color: var(--btn-color)">⚙️ Abrir Configurações Steam</a>
      <button id="backup" class="h-12 rounded-xl bg-white/10 border border-white/10 font-bold">💾 Baixar backup dos dados</button>
      <button id="sair" class="h-12 rounded-xl bg-black/50 border border-white/10 text-red-400 font-bold">Sair</button>
    </section>`;

  $("#backup").onclick = baixarBackup;
  $("#sair").onclick = sair;

  document.querySelectorAll("[data-pausar]").forEach((b) => b.onclick = async () => {
    await post(`/api/recorrencias/${b.dataset.pausar}`, { ativa: b.dataset.ativa !== "true" }, "PATCH");
    render();
  });
  document.querySelectorAll("[data-apagar]").forEach((b) => b.onclick = async () => {
    if (!confirm("Remover esta conta fixa? Os lançamentos já feitos continuam.")) return;
    await api(`/api/recorrencias/${b.dataset.apagar}`, { method: "DELETE" });
    render();
  });
  $("#nova-fixa").onsubmit = async (ev) => {
    ev.preventDefault();
    const valor = lerValor($("#f-valor").value);
    if (!(valor > 0)) return toast("Valor inválido", true);
    try {
      await post("/api/recorrencias", {
        nome: $("#f-nome").value.trim(), valor, dia_do_mes: +$("#f-dia").value,
        tipo: "saida", categoria_id: $("#f-cat").value ? +$("#f-cat").value : null,
      });
      toast("Conta fixa criada ✓"); render();
    } catch (e) { toast(e.message, true); }
  };
  $("#saldo").onsubmit = async (ev) => {
    ev.preventDefault();
    const v = lerValor($("#s-valor").value);
    if (Number.isNaN(v)) return toast("Valor inválido", true);
    await post("/api/conta", { saldo_inicial: v }, "PUT");
    toast("Saldo salvo ✓");
  };
}

// ------------------------------ login / sessão -----------------------------
function telaLogin(erro = "") {
  $("#nav").classList.add("hidden");
  if ($("#steam-header")) $("#steam-header").classList.add("hidden");
  $app.innerHTML = `
    <form id="login" class="min-h-[85vh] flex flex-col justify-center gap-4">
      <div class="text-center mb-4">
        <div class="text-6xl">💰</div>
        <h1 class="text-2xl font-extrabold mt-2">Balanço</h1>
        <p class="text-slate-300 text-sm">Entre para ver suas finanças</p>
      </div>
      <input id="l-usuario" autocomplete="username" autocapitalize="none" placeholder="Usuário" required
        class="rounded-2xl ${GLASS} px-4 py-4 outline-none select-text">
      <input id="l-senha" type="password" autocomplete="current-password" placeholder="Senha" required
        class="rounded-2xl ${GLASS} px-4 py-4 outline-none select-text">
      <p id="l-erro" class="text-red-400 text-sm text-center min-h-5">${esc(erro)}</p>
      <button class="h-14 rounded-2xl text-lg font-bold text-white shadow-lg" style="background-color: var(--btn-color)">Entrar</button>
    </form>`;
  $("#l-usuario").focus();
  $("#login").onsubmit = async (ev) => {
    ev.preventDefault();
    const btn = $("#login button");
    btn.disabled = true; btn.textContent = "Entrando…";
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usuario: $("#l-usuario").value.trim(), senha: $("#l-senha").value }),
      });
      const corpo = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof corpo.detail === "string" ? corpo.detail : "Não foi possível entrar.");
      localStorage.setItem(TOKEN_KEY, corpo.access_token);
      state.categorias = [];
      await iniciar();
    } catch (e) {
      btn.disabled = false; btn.textContent = "Entrar";
      $("#l-erro").textContent = e.message;
    }
  };
}

function sair() {
  localStorage.removeItem(TOKEN_KEY);
  state.categorias = [];
  telaLogin();
}

// token vencido em qualquer chamada -> volta para o login
window.addEventListener("unhandledrejection", (ev) => {
  if (ev.reason instanceof SessaoExpirada) { ev.preventDefault(); telaLogin("Sessão expirada. Entre novamente."); }
});

async function baixarBackup() {
  try {
    const res = await fetch("/api/backup", { headers: { Authorization: `Bearer ${localStorage.getItem(TOKEN_KEY)}` } });
    if (res.status === 401) throw new SessaoExpirada();
    if (!res.ok) throw new Error("Não foi possível gerar o backup.");
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: `banco-${new Date().toISOString().slice(0, 10)}.db` });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  } catch (e) { if (e instanceof SessaoExpirada) throw e; toast(e.message, true); }
}

// ------------------------------ início -------------------------------------
function textoCompartilhado(p) {
  const partes = [];
  for (const campo of ["title", "text", "url"]) {
    const v = (p.get(campo) || "").trim();
    if (v && !partes.some((x) => x.includes(v))) partes.push(v);
  }
  return partes.join("\n");
}

async function iniciar() {
  aplicarTemaSteam(state.settings);
  const p = new URLSearchParams(location.search);
  if (p.size) {
    sessionStorage.setItem("pendente", JSON.stringify({ texto: textoCompartilhado(p), novo: p.get("novo") }));
    history.replaceState({}, "", "/");
  }
  if (!localStorage.getItem(TOKEN_KEY)) return telaLogin();

  $("#nav").classList.remove("hidden");
  if ($("#steam-header")) $("#steam-header").classList.remove("hidden");
  const pendente = JSON.parse(sessionStorage.getItem("pendente") || "null");

  if (pendente?.novo === "entrada" || pendente?.novo === "saida") {
    await ir("lancar");
    if (!$("#b-entrada")) return;
    sessionStorage.removeItem("pendente");
    abrirForm(pendente.novo);
  } else if (pendente?.texto) {
    await ir("auto");
    if (!$("#texto")) return;
    sessionStorage.removeItem("pendente");
    $("#texto").value = pendente.texto;
    await registrarTexto(pendente.texto);
  } else {
    sessionStorage.removeItem("pendente");
    const hashView = location.hash.replace("#", "");
    if (["dashboard", "lancar", "auto", "fixas"].includes(hashView)) {
      history.replaceState({}, "", "/");
      await ir(hashView);
    } else {
      await ir("dashboard");
    }
  }
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").then((reg) => reg.update()).catch(() => {});
  let recarregando = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!recarregando) { recarregando = true; location.reload(); }
  });
}
iniciar();
