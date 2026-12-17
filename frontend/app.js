// Balanço Pessoal — frontend (JS puro + Tailwind + Estética Steam Glassmorphism + Sistema de XP 0–1001). Sem build.
const $app = document.getElementById("app");
const state = {
  view: "dashboard",
  mes: mesAtual(),
  categorias: [],
  tipo: null,
  catId: null,
  metodo: "Pix/Débito",
  recorrente: false,
  xp: null,
  xpTab: "missoes",
  xpCatalogo: null,
  settings: window.__INITIAL_SETTINGS__ || {
    nome_exibicao: "Erick",
    titulo_perfil: "Jornada Rumo ao Nível 1001",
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
const fmtInt = (n) => Number(n || 0).toLocaleString("pt-BR");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const dataCurta = (iso) => String(iso || "").slice(0, 10).split("-").reverse().slice(0, 2).join("/");
const dataHoraBr = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" });
};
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
  if ($tt) $tt.textContent = state.settings.titulo_perfil || "";
}

function atualizarHeaderXp(p) {
  if (!p) return;
  state.xp = { ...(state.xp || {}), ...p };
  const cor = p.cor || "#10b981";
  document.documentElement.style.setProperty("--xp-color", cor);

  const $badge = $("#xp-badge-avatar");
  const $cls = $("#xp-header-class");
  const $strk = $("#xp-header-streak");
  const $tit = $("#xp-header-title");
  const $bar = $("#xp-header-bar");
  const $prog = $("#xp-header-progress-txt");
  const $hoje = $("#xp-header-today-txt");

  if ($badge) {
    $badge.textContent = String(p.nivel ?? 0);
    $badge.style.backgroundColor = cor;
  }
  if ($cls) {
    $cls.textContent = `${p.emoji || "⚔️"} Nv. ${p.nivel ?? 0} · ${p.classe || "Plebeu"}`;
    $cls.style.borderColor = `${cor}66`;
  }
  if ($strk) {
    if ((p.streak_atual || 0) > 0) {
      $strk.textContent = `🔥 ${p.streak_atual}d`;
      $strk.classList.remove("hidden");
    } else {
      $strk.classList.add("hidden");
    }
  }
  if ($tit) $tit.textContent = p.titulo || "Mendigo de Moedas Soltas";
  if ($bar) {
    $bar.style.width = `${Math.min(100, Math.max(0, p.progresso_pct ?? 0))}%`;
    $bar.style.backgroundColor = cor;
  }
  if ($prog) {
    if (p.xp_proximo_nivel == null) {
      $prog.textContent = `👑 Nível Máximo 1001 · ${fmtInt(p.xp_total)} XP`;
    } else {
      const faixa = p.xp_faixa_nivel || (p.xp_proximo_nivel - (p.xp_base_nivel || 0));
      $prog.textContent = `${fmtInt(p.xp_no_nivel)} / ${fmtInt(faixa)} XP (${p.progresso_pct}%)`;
    }
  }
  if ($hoje) {
    const ganhoHoje = p.xp_hoje || 0;
    $hoje.textContent = ganhoHoje > 0 ? `+${fmtInt(ganhoHoje)} XP hoje · Grimório →` : "Ver classes & missões →";
  }
}

let xpGainTimer;
function mostrarGanhoXp(aviso) {
  const box = $("#xp-gain-popup");
  if (!box || !aviso || !(aviso.xp > 0)) return;
  const cor = aviso.perfil?.cor || "#10b981";
  const itens = (aviso.ganhos || []).map((g) => `+${g.pontos} ${esc(g.descricao)}`).join(" · ");
  box.style.borderColor = `${cor}88`;
  box.innerHTML = `
    <div class="flex items-center gap-3">
      <span class="text-2xl">${esc(aviso.perfil?.emoji || "✨")}</span>
      <div class="min-w-0 flex-1">
        <p class="text-sm font-black tracking-wide" style="color:${esc(cor)}">+${fmtInt(aviso.xp)} XP conquistados!</p>
        <p class="text-[11px] text-slate-300 truncate">${itens}</p>
      </div>
    </div>`;
  box.classList.remove("hidden");
  clearTimeout(xpGainTimer);
  xpGainTimer = setTimeout(() => box.classList.add("hidden"), 4200);
}

function mostrarLevelUp(aviso) {
  const modal = $("#xp-levelup-modal");
  if (!modal || !aviso?.niveis?.length) return;
  const topo = aviso.niveis[aviso.niveis.length - 1];
  const mudouClasse = aviso.niveis.some((n) => n.nova_classe);
  const cor = topo.cor || "#10b981";
  document.documentElement.style.setProperty("--xp-color", cor);
  $("#xp-levelup-card").style.borderColor = cor;
  $("#xp-lu-emoji").textContent = topo.emoji || "⚔️";
  $("#xp-lu-era").textContent = `${topo.tema || "Era"} · ${aviso.total_niveis > 1 ? `+${aviso.total_niveis} níveis!` : "Level Up!"}`;
  $("#xp-lu-nivel").textContent = `NÍVEL ${topo.nivel}`;
  $("#xp-lu-nivel").style.color = cor;
  $("#xp-lu-classe").textContent = topo.classe;
  $("#xp-lu-titulo").textContent = `« ${topo.titulo} »`;
  $("#xp-lu-fechar").style.backgroundColor = cor;
  $("#xp-lu-newclass").classList.toggle("hidden", !mudouClasse);
  modal.classList.remove("hidden");
}

function configurarModalLevelUp() {
  const modal = $("#xp-levelup-modal");
  if (!modal) return;
  $("#xp-lu-fechar").onclick = () => modal.classList.add("hidden");
  $("#xp-lu-ver").onclick = () => {
    modal.classList.add("hidden");
    state.xpTab = "catalogo";
    ir("xp");
  };
  modal.addEventListener("click", (ev) => {
    if (ev.target === modal) modal.classList.add("hidden");
  });
}
configurarModalLevelUp();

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
  const rawXp = res.headers.get("X-XP");
  if (rawXp) {
    try {
      const aviso = JSON.parse(rawXp);
      if (aviso?.perfil) atualizarHeaderXp(aviso.perfil);
      if (aviso?.xp > 0) mostrarGanhoXp(aviso);
      if (aviso?.niveis?.length) mostrarLevelUp(aviso);
    } catch (_) {}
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
if ($("#btn-xp-top")) $("#btn-xp-top").onclick = () => ir("xp");
if ($("#xp-header-open")) $("#xp-header-open").onclick = () => ir("xp");
if ($("#xp-bar-open")) $("#xp-bar-open").onclick = () => ir("xp");

async function render() {
  try {
    if (!state.categorias.length) {
      const [cats, tema, xpInicial] = await Promise.all([
        api("/api/categorias"),
        fetch("/api/v1/settings/theme").then((r) => (r.ok ? r.json() : null)).catch(() => null),
        api("/api/v1/xp/perfil").catch(() => null),
      ]);
      state.categorias = cats;
      if (tema) aplicarTemaSteam(tema);
      if (xpInicial) atualizarHeaderXp(xpInicial);
    }
    await ({ dashboard: telaDashboard, lancar: telaLancar, fixas: telaFixas, xp: telaXp }[state.view])();
  } catch (e) {
    if (e instanceof SessaoExpirada) return telaLogin("Sessão expirada. Entre novamente.");
    $app.innerHTML = `<p class="mt-20 text-center text-red-400">${esc(e.message)}</p>
      <button id="retry" class="mt-4 mx-auto block px-4 py-2 ${GLASS} rounded-lg">Tentar de novo</button>`;
    $("#retry").onclick = render;
  }
}

// ------------------------------ DASHBOARD ----------------------------------
async function telaDashboard() {
  const [d, cc, xpP] = await Promise.all([
    api(`/api/dashboard?mes=${state.mes}`),
    api(`/api/v1/credit-card/summary?mes=${state.mes}`),
    api("/api/v1/xp/perfil").catch(() => state.xp),
  ]);
  if (xpP) atualizarHeaderXp(xpP);

  const ok = d.status === "positivo";
  const ehMesAtual = state.mes === mesAtual();
  const larguraLimite = Math.min(100, Math.max(0, cc.percentual_utilizado));
  const corBarra = cc.alerta_limite ? "bg-red-500" : (cc.percentual_utilizado > 50 ? "bg-amber-500" : "bg-emerald-500");

  const pendentes = (xpP?.missoes_hoje || []).filter((m) => !m.concluida && m.id !== "fatura");
  const proxMissao = pendentes[0];

  $app.innerHTML = `
    <header class="flex items-center justify-between py-3">
      <button id="mes-ant" class="w-10 h-10 rounded-full ${GLASS} text-xl">‹</button>
      <h1 class="font-bold tracking-wide">${nomeMes(d.mes)}</h1>
      <button id="mes-prox" class="w-10 h-10 rounded-full ${GLASS} text-xl ${ehMesAtual ? "opacity-30" : ""}">›</button>
    </header>

    ${xpP ? `
    <section id="card-xp-dash" class="mb-4 rounded-3xl ${GLASS} px-4 py-3.5 shadow-xl cursor-pointer hover:bg-gray-900/75 transition-colors"
             style="border-color: ${esc(xpP.cor || "#10b981")}44">
      <div class="flex items-center justify-between gap-2">
        <div class="min-w-0">
          <p class="text-[11px] uppercase tracking-wider font-extrabold" style="color:${esc(xpP.cor || "#10b981")}">
            ${esc(xpP.emoji)} ${esc(xpP.tema)} · ${xpP.lancamentos_restantes_hoje}/${xpP.limite_lancamentos_dia} bônus restantes hoje
          </p>
          <p class="text-xs text-slate-200 mt-0.5 truncate">
            ${proxMissao
              ? `🎯 Próximo bônus: <strong>${esc(proxMissao.titulo)}</strong> (+${proxMissao.xp} XP · ${esc(proxMissao.progresso)})`
              : `✅ Todas as metas diárias concluídas! (+${fmtInt(xpP.xp_hoje)} XP hoje)`}
          </p>
        </div>
        <span class="shrink-0 text-xs font-bold px-2.5 py-1 rounded-full bg-white/10 border border-white/15">
          🏆 Nv. ${xpP.nivel}
        </span>
      </div>
    </section>` : ""}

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
        </li>`).join("")}</ul><p class="text-xs text-slate-400 mt-2">Toque em um lançamento para apagar (seu XP conquistado nunca é perdido).</p>`
        : `<p class="text-slate-400 text-sm">Nada por aqui ainda.</p>`}
    </section>`;

  $("#mes-ant").onclick = () => { state.mes = mudarMes(state.mes, -1); render(); };
  $("#mes-prox").onclick = () => { if (!ehMesAtual) { state.mes = mudarMes(state.mes, 1); render(); } };
  if ($("#card-xp-dash")) $("#card-xp-dash").onclick = () => ir("xp");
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
  const xpP = state.xp;
  const comboMissao = xpP?.missoes_hoje?.find((m) => m.id === "combo_es");
  const dicaCombo = comboMissao && !comboMissao.concluida
    ? `<div class="rounded-2xl ${GLASS} px-4 py-2.5 text-xs text-center text-slate-200">
         ⚡ <strong>Fluxo Completo (+35 XP)</strong>: registre hoje tanto uma <strong>Entrada</strong> quanto uma <strong>Saída</strong> (${esc(comboMissao.progresso)})
       </div>`
    : "";

  if (!state.tipo) {
    $app.innerHTML = `
      <div class="min-h-[68vh] flex flex-col justify-center gap-4 pt-4">
        ${dicaCombo}
        <button id="b-entrada" class="h-40 rounded-3xl ${GLASS} flex flex-col items-center justify-center gap-1 shadow-xl" style="background-color: var(--btn-color)">
          <span class="text-4xl font-extrabold">+ Entrada</span>
          <span class="text-xs font-semibold text-white/90">+25 XP (+5 XP com nome)</span>
        </button>
        <button id="b-saida" class="h-40 rounded-3xl bg-red-600/80 backdrop-blur-md border border-white/10 text-white flex flex-col items-center justify-center gap-1 shadow-xl">
          <span class="text-4xl font-extrabold">− Saída</span>
          <span class="text-xs font-semibold text-white/90">+20 XP (+5 XP com nome)</span>
        </button>
      </div>`;
    $("#b-entrada").onclick = () => abrirForm("entrada");
    $("#b-saida").onclick = () => abrirForm("saida");
    return;
  }

  const cats = state.categorias.filter((c) => c.tipo === state.tipo);
  if (!cats.some((c) => c.id === state.catId)) state.catId = cats[0]?.id ?? null;
  const cor = state.tipo === "entrada" ? "emerald" : "red";
  const xpBase = state.tipo === "entrada" ? 25 : 20;

  $app.innerHTML = `
    <form id="form" class="pt-4 flex flex-col gap-4">
      <div class="flex items-center justify-between">
        <button type="button" id="voltar" class="text-slate-300 py-2">← Voltar</button>
        <h1 class="text-xl font-bold text-${cor}-400">${state.tipo === "entrada" ? "+ Entrada" : "− Saída"}</h1>
        <span class="text-[11px] font-bold px-2.5 py-1 rounded-full bg-white/10 border border-white/10 text-emerald-300">
          +${xpBase} a +${xpBase + 5} XP
        </span>
      </div>
      <div class="rounded-3xl ${GLASS} p-5 text-center">
        <label class="text-xs uppercase tracking-wide text-slate-300">Valor</label>
        <div class="flex items-center justify-center gap-2 mt-1">
          <span class="text-2xl text-slate-300">R$</span>
          <input id="valor" inputmode="decimal" autocomplete="off" placeholder="0,00" required
            class="w-48 bg-transparent text-5xl font-extrabold text-center outline-none select-text placeholder-slate-500">
        </div>
      </div>
      <input id="nome" maxlength="120" autocomplete="off" placeholder="Descrição (+5 XP de organização)"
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

// ------------------------------ JORNADA & XP (0–1001) ----------------------
async function telaXp() {
  const requisicoes = [api("/api/v1/xp/perfil")];
  if (state.xpTab === "historico") {
    requisicoes.push(api("/api/v1/xp/niveis"), api("/api/v1/xp/eventos?limite=30"));
  } else if (state.xpTab === "catalogo") {
    requisicoes.push(state.xpCatalogo ? Promise.resolve(state.xpCatalogo) : api("/api/v1/xp/catalogo"));
  }

  const resultados = await Promise.all(requisicoes);
  const p = resultados[0];
  atualizarHeaderXp(p);
  const cor = p.cor || "#10b981";
  const faixa = p.xp_faixa_nivel || (p.xp_proximo_nivel ? p.xp_proximo_nivel - p.xp_base_nivel : 1);

  let corpoAba = "";
  if (state.xpTab === "missoes") {
    const missoes = p.missoes_hoje || [];
    const r = p.regras_xp || {};
    corpoAba = `
      <section class="rounded-3xl ${GLASS} p-5 shadow-xl">
        <div class="flex items-center justify-between mb-3">
          <h2 class="text-sm uppercase tracking-wider font-extrabold text-slate-200">🎯 Missões de Hoje</h2>
          <span class="text-xs font-bold px-2.5 py-1 rounded-full bg-white/10 border border-white/10">
            ${p.lancamentos_com_xp_hoje}/${p.limite_lancamentos_dia} lançamentos c/ XP
          </span>
        </div>
        <ul class="space-y-2.5">
          ${missoes.map((m) => `
            <li class="rounded-2xl p-3.5 border flex items-center justify-between gap-3 ${
              m.concluida
                ? "bg-emerald-500/15 border-emerald-400/35"
                : "bg-black/35 border-white/10"
            }">
              <div class="min-w-0">
                <p class="text-xs font-extrabold flex items-center gap-1.5">
                  <span>${m.concluida ? "✅" : "⏳"}</span>
                  <span>${esc(m.titulo)}</span>
                </p>
                <p class="text-[11px] text-slate-300 mt-0.5">${esc(m.detalhe)}</p>
              </div>
              <div class="text-right shrink-0">
                <span class="text-xs font-black px-2.5 py-1 rounded-full ${
                  m.concluida ? "bg-emerald-500/25 text-emerald-300" : "bg-white/10 text-amber-300"
                }">+${m.xp} XP</span>
                <p class="text-[10px] text-slate-400 mt-1">${esc(m.progresso)}</p>
              </div>
            </li>
          `).join("")}
        </ul>
        <div class="grid grid-cols-2 gap-2.5 mt-4">
          <button type="button" id="xp-atalho-entrada"
                  class="py-3 rounded-2xl text-xs font-extrabold text-white shadow"
                  style="background-color: var(--btn-color)">
            + Registrar Entrada
          </button>
          <button type="button" id="xp-atalho-saida"
                  class="py-3 rounded-2xl bg-red-600/80 border border-white/15 text-xs font-extrabold text-white shadow">
            − Registrar Saída
          </button>
        </div>
      </section>

      <section class="mt-4 rounded-3xl ${GLASS} p-5 shadow-xl text-xs space-y-2">
        <h2 class="text-sm uppercase tracking-wider font-extrabold text-slate-200 mb-2">⚡ Como Funciona o Ganho Inteligente</h2>
        <div class="grid grid-cols-2 gap-2">
          <div class="rounded-2xl bg-black/35 border border-white/10 p-3">
            <p class="text-slate-400 text-[11px]">Registrar Entrada</p>
            <p class="text-base font-black text-emerald-400">+${r.entrada || 25} XP</p>
          </div>
          <div class="rounded-2xl bg-black/35 border border-white/10 p-3">
            <p class="text-slate-400 text-[11px]">Registrar Gasto</p>
            <p class="text-base font-black text-rose-400">+${r.gasto || 20} XP</p>
          </div>
          <div class="rounded-2xl bg-black/35 border border-white/10 p-3">
            <p class="text-slate-400 text-[11px]">Bônus Descrição Real</p>
            <p class="text-base font-black text-sky-400">+${r.bonus_detalhe || 5} XP</p>
          </div>
          <div class="rounded-2xl bg-black/35 border border-white/10 p-3">
            <p class="text-slate-400 text-[11px]">Pagar Fatura Cartão</p>
            <p class="text-base font-black text-amber-400">+${r.fatura_paga || 50} XP</p>
          </div>
        </div>
        <p class="text-slate-300 pt-1">
          🔥 <strong>Marcos de Sequência:</strong> 3d (+50) · 7d (+120) · 14d (+250) · 30d (+500) · 60d (+1.000) · 100d (+2.000) · 365d (+10.000 XP).
        </p>
        <p class="text-slate-400 text-[11px]">
          🛡️ Até ${r.limite_dia || 8} lançamentos por dia rendem XP (evita spam artificial). Apagar um lançamento errado nunca retira o XP nem rebaixa seu nível.
        </p>
      </section>`;
  } else if (state.xpTab === "historico") {
    const niveis = resultados[1] || [];
    const eventos = resultados[2] || [];
    corpoAba = `
      <section class="rounded-3xl ${GLASS} p-5 shadow-xl">
        <div class="flex items-center justify-between gap-2">
          <div>
            <p class="text-xs font-extrabold ${p.integridade_ok ? "text-emerald-400" : "text-red-400"}">
              ${p.integridade_ok ? "🛡️ Livro-Razão Imutável & Íntegro" : "⚠️ Inconsistência Detectada"}
            </p>
            <p class="text-[11px] text-slate-300 mt-0.5">
              ${fmtInt(p.eventos_registrados)} eventos protegidos por triggers SQLite + cadeia SHA-256
            </p>
          </div>
          <button type="button" id="xp-btn-verificar"
                  class="shrink-0 px-3 py-2 rounded-2xl bg-white/10 hover:bg-white/20 border border-white/15 text-xs font-bold">
            🔍 Auditar
          </button>
        </div>
        <p id="xp-audit-msg" class="hidden mt-2 text-xs text-emerald-300 font-semibold"></p>
      </section>

      <section class="mt-4 rounded-3xl ${GLASS} p-5 shadow-xl">
        <h2 class="text-sm uppercase tracking-wider font-extrabold text-slate-200 mb-3">
          👑 Histórico Permanente de Níveis (${niveis.length})
        </h2>
        <ul class="space-y-3 max-h-96 overflow-y-auto pr-1">
          ${niveis.map((n) => `
            <li class="rounded-2xl bg-black/40 border p-3.5" style="border-color:${esc(n.cor)}44">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-black px-2.5 py-0.5 rounded-full text-slate-950"
                      style="background-color:${esc(n.cor)}">
                  ${esc(n.emoji)} Nível ${n.nivel}
                </span>
                <span class="text-[10px] text-slate-400">${esc(dataHoraBr(n.alcancado_em))} · ${fmtInt(n.xp_total)} XP</span>
              </div>
              <p class="text-sm font-extrabold mt-1.5 text-white">${esc(n.classe)} <span class="text-xs font-normal text-slate-400">(${esc(n.tema)})</span></p>
              <p class="text-xs italic text-slate-300 mt-1 leading-relaxed">« ${esc(n.titulo)} »</p>
            </li>
          `).join("")}
        </ul>
      </section>

      <section class="mt-4 rounded-3xl ${GLASS} p-5 shadow-xl">
        <h2 class="text-sm uppercase tracking-wider font-extrabold text-slate-200 mb-3">⚡ Últimos Ganhos no Livro-Razão</h2>
        ${eventos.length ? `<ul class="divide-y divide-white/10 text-xs">
          ${eventos.map((e) => `
            <li class="py-2.5 flex items-center justify-between gap-2">
              <div class="min-w-0">
                <p class="font-semibold text-slate-100 truncate">${esc(e.descricao)}</p>
                <p class="text-[10px] text-slate-400">${dataCurta(e.dia)} · Nv. ${e.nivel_apos}</p>
              </div>
              <span class="shrink-0 font-black text-emerald-400">+${e.pontos} XP</span>
            </li>
          `).join("")}
        </ul>` : `<p class="text-xs text-slate-400">Nenhum evento de XP ainda. Faça seu primeiro lançamento!</p>`}
      </section>`;
  } else {
    const cata = resultados[1];
    state.xpCatalogo = cata;
    const temas = cata?.temas || [];
    corpoAba = `
      <section class="space-y-4">
        ${temas.map((tm) => {
          const desbloqueado = p.nivel >= tm.nivel_min;
          const eraAtual = p.nivel >= tm.nivel_min && p.nivel <= tm.nivel_max;
          return `
            <article class="rounded-3xl ${GLASS} p-5 shadow-xl border ${desbloqueado ? "" : "opacity-75"}"
                     style="border-color: ${eraAtual ? esc(tm.cor) : "rgba(255,255,255,0.1)"}">
              <div class="flex items-center justify-between gap-2">
                <h3 class="text-sm font-black flex items-center gap-1.5" style="color:${esc(tm.cor)}">
                  <span class="text-lg">${esc(tm.emoji)}</span>
                  <span>${esc(tm.nome)}</span>
                </h3>
                <span class="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-black/45 border border-white/10 text-slate-300">
                  Nv. ${tm.nivel_min} – ${tm.nivel_max}
                </span>
              </div>
              <ul class="mt-3 space-y-2">
                ${tm.classes.map((cl) => {
                  const clAtiva = p.nivel >= cl.nivel_min && p.nivel <= cl.nivel_max;
                  const clOk = p.nivel >= cl.nivel_min;
                  return `
                    <li class="rounded-2xl p-3 border ${
                      clAtiva
                        ? "bg-white/15 border-white/40"
                        : clOk
                          ? "bg-black/35 border-white/10"
                          : "bg-black/25 border-white/5"
                    }">
                      <div class="flex items-center justify-between gap-2">
                        <span class="text-xs font-extrabold ${clOk ? "text-white" : "text-slate-400"}">
                          ${clOk ? "✦" : "🔒"} ${esc(cl.nome)}
                          ${clAtiva ? `<span class="ml-1.5 text-[10px] px-2 py-0.5 rounded-full font-black text-slate-950" style="background-color:${esc(tm.cor)}">ATUAL</span>` : ""}
                        </span>
                        <span class="text-[10px] font-mono text-slate-400">Nv. ${cl.nivel_min}–${cl.nivel_max}</span>
                      </div>
                      ${cl.titulo_exemplo ? `<p class="text-[11px] italic text-slate-300/90 mt-1 leading-snug">Ex.: « ${esc(cl.titulo_exemplo)} »</p>` : ""}
                    </li>`;
                }).join("")}
              </ul>
            </article>`;
        }).join("")}
      </section>`;
  }

  $app.innerHTML = `
    <div class="pt-3 flex items-center justify-between">
      <button type="button" id="xp-voltar" class="text-xs font-semibold text-slate-300 hover:text-white px-3 py-1.5 rounded-full ${GLASS}">
        ← Voltar ao Início
      </button>
      <span class="text-xs uppercase tracking-widest font-extrabold text-slate-300">🏆 Grimório de Evolução</span>
    </div>

    <!-- Card Principal do Personagem -->
    <section class="mt-3 rounded-3xl ${GLASS} p-5 shadow-2xl border-2" style="border-color:${esc(cor)}88">
      <div class="flex items-start justify-between gap-3">
        <div>
          <span class="text-[11px] uppercase tracking-widest font-black" style="color:${esc(cor)}">
            ${esc(p.emoji)} Era: ${esc(p.tema)}
          </span>
          <h1 class="text-3xl font-black tracking-tight mt-0.5">
            Nível ${p.nivel} <span class="text-sm font-semibold text-slate-400">/ ${p.nivel_max}</span>
          </h1>
          <p class="text-lg font-extrabold text-white mt-0.5">${esc(p.classe)}</p>
        </div>
        <div class="text-right shrink-0 rounded-2xl bg-black/45 border border-white/10 px-3.5 py-2">
          <p class="text-[10px] uppercase tracking-wider text-slate-400">XP Total</p>
          <p class="text-base font-black" style="color:${esc(cor)}">${fmtInt(p.xp_total)}</p>
        </div>
      </div>

      <div class="mt-3 rounded-2xl bg-black/45 border border-white/10 p-3.5">
        <p class="text-[10px] uppercase tracking-widest text-slate-400">Título Outorgado</p>
        <p class="text-xs sm:text-sm font-bold italic text-slate-100 mt-1 leading-relaxed">
          « ${esc(p.titulo)} »
        </p>
      </div>

      <div class="mt-4">
        <div class="flex justify-between text-xs mb-1">
          <span class="font-semibold text-slate-200">
            ${p.xp_proximo_nivel == null
              ? "👑 Topo Absoluto Alcançado!"
              : `${fmtInt(p.xp_no_nivel)} / ${fmtInt(faixa)} XP (${p.progresso_pct}%)`}
          </span>
          ${p.xp_proximo_nivel != null ? `<span class="text-slate-300">Faltam <strong>${fmtInt(p.xp_faltando)} XP</strong></span>` : ""}
        </div>
        <div class="h-3.5 rounded-full bg-black/60 border border-white/10 overflow-hidden p-0.5">
          <div class="h-full rounded-full transition-all duration-500"
               style="width:${Math.min(100, Math.max(0, p.progresso_pct))}%; background-color:${esc(cor)}"></div>
        </div>
      </div>

      <div class="grid grid-cols-3 gap-2 mt-4 text-center">
        <div class="rounded-2xl bg-black/35 border border-white/10 p-2.5">
          <p class="text-[10px] text-slate-400 uppercase">Sequência</p>
          <p class="text-sm font-black text-amber-300">🔥 ${p.streak_atual}d</p>
          <p class="text-[10px] text-slate-400">Rec: ${p.melhor_streak}d</p>
        </div>
        <div class="rounded-2xl bg-black/35 border border-white/10 p-2.5">
          <p class="text-[10px] text-slate-400 uppercase">Ganho Hoje</p>
          <p class="text-sm font-black text-emerald-400">+${fmtInt(p.xp_hoje)} XP</p>
          <p class="text-[10px] text-slate-400">${p.checkin_hoje ? "Check-in ✓" : "Pendente"}</p>
        </div>
        <div class="rounded-2xl bg-black/35 border border-white/10 p-2.5">
          <p class="text-[10px] text-slate-400 uppercase">Próx. Classe</p>
          <p class="text-xs font-extrabold text-slate-100 truncate">
            ${p.proxima_classe ? `${esc(p.proxima_classe.emoji)} Nv. ${p.proxima_classe.nivel}` : "👑 Topo"}
          </p>
          <p class="text-[10px] text-slate-400 truncate">${p.proxima_classe ? esc(p.proxima_classe.classe) : "1001"}</p>
        </div>
      </div>

      ${p.proximo_titulo ? `
      <p class="mt-3 text-[11px] text-slate-300 leading-snug">
        🔮 <strong>Próximo título (Nv. ${p.nivel + 1}):</strong> <span class="italic text-slate-200">« ${esc(p.proximo_titulo)} »</span>
      </p>` : ""}
    </section>

    <!-- Abas da Tela de XP -->
    <div class="mt-4 grid grid-cols-3 gap-1.5 p-1.5 rounded-2xl ${GLASS}">
      ${[
        ["missoes", "🎯 Missões"],
        ["historico", "📜 Histórico"],
        ["catalogo", "🌌 Classes"],
      ].map(([id, rotulo]) => `
        <button type="button" data-xptab="${id}"
                class="py-2.5 rounded-xl text-xs font-extrabold transition-all ${state.xpTab === id ? "text-slate-950 shadow" : "text-slate-300 hover:text-white"}"
                style="${state.xpTab === id ? `background-color:${esc(cor)}` : ""}">
          ${rotulo}
        </button>
      `).join("")}
    </div>

    <div class="mt-4">${corpoAba}</div>`;

  $("#xp-voltar").onclick = () => ir("dashboard");
  document.querySelectorAll("[data-xptab]").forEach((b) => {
    b.onclick = () => { state.xpTab = b.dataset.xptab; render(); };
  });
  if ($("#xp-atalho-entrada")) {
    $("#xp-atalho-entrada").onclick = () => { state.view = "lancar"; abrirForm("entrada"); };
  }
  if ($("#xp-atalho-saida")) {
    $("#xp-atalho-saida").onclick = () => { state.view = "lancar"; abrirForm("saida"); };
  }
  if ($("#xp-btn-verificar")) {
    $("#xp-btn-verificar").onclick = async () => {
      const btn = $("#xp-btn-verificar");
      const msg = $("#xp-audit-msg");
      btn.disabled = true;
      btn.textContent = "Auditando…";
      try {
        const rel = await post("/api/v1/xp/verificar", {});
        msg.classList.remove("hidden");
        if (rel.ok) {
          msg.className = "mt-2 text-xs text-emerald-300 font-semibold";
          msg.textContent = `✓ Cadeia SHA-256 verificada: ${rel.eventos} eventos íntegros · ${fmtInt(rel.xp_total)} XP · Nível ${rel.nivel}.`;
        } else {
          msg.className = "mt-2 text-xs text-red-400 font-semibold";
          msg.textContent = `⚠ Divergência detectada no evento #${rel.primeiro_erro_id}.`;
        }
      } catch (e) {
        toast(e.message, true);
      } finally {
        btn.disabled = false;
        btn.textContent = "🔍 Auditar";
      }
    };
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
      <button type="button" id="abrir-xp-conta" class="h-12 rounded-xl bg-white/10 border border-white/10 font-bold">🏆 Ver Nível, Classes &amp; Histórico de XP</button>
      <a href="/settings.html" class="h-12 rounded-xl flex items-center justify-center font-bold text-white" style="background-color: var(--btn-color)">⚙️ Abrir Configurações Steam</a>
      <button id="backup" class="h-12 rounded-xl bg-white/10 border border-white/10 font-bold">💾 Baixar backup dos dados</button>
      <button id="sair" class="h-12 rounded-xl bg-black/50 border border-white/10 text-red-400 font-bold">Sair</button>
    </section>`;

  $("#abrir-xp-conta").onclick = () => ir("xp");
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
      state.xp = null;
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
  state.xp = null;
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
async function iniciar() {
  aplicarTemaSteam(state.settings);
  const p = new URLSearchParams(location.search);
  if (p.size) {
    sessionStorage.setItem("pendente", JSON.stringify({ novo: p.get("novo") }));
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
  } else {
    sessionStorage.removeItem("pendente");
    const hashView = location.hash.replace("#", "");
    if (["dashboard", "lancar", "fixas", "xp"].includes(hashView)) {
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
