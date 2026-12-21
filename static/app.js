"use strict";

const COLUNAS = [
  ["salva", "Salvas"],
  ["aplicada", "Candidatura enviada"],
  ["entrevista", "Em entrevistas"],
  ["oferta", "Oferta"],
  ["encerrada", "Encerradas"],
  ["excluida", "Excluídas"],
];
const ETAPAS = ["Triagem com RH", "Entrevista técnica", "Teste / case", "Entrevista com gestor", "Entrevista cultural", "Entrevista final", "Outra"];

const estado = { app: null, vagas: [], entrevistas: [], perfis: [], semPerfil: 0, mes: new Date(), busca: null, pagina: 0, aberta: null, abaG: "vaga" };

// ---------- utilidades ----------
const $ = (s, el = document) => el.querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const urlSegura = (u) => (/^https?:\/\//i.test(u || "") ? esc(u) : "#");

async function api(caminho, opcoes = {}) {
  const r = await fetch(caminho, {
    ...opcoes,
    headers: { "Content-Type": "application/json", ...(opcoes.headers || {}) },
    body: opcoes.body && typeof opcoes.body !== "string" ? JSON.stringify(opcoes.body) : opcoes.body,
  });
  const dados = await r.json().catch(() => ({}));
  if (r.status === 428 && dados.sem_localizacao) exigirLocal();
  if (!r.ok) throw Object.assign(new Error(dados.detail || `Erro ${r.status}`), { status: r.status });
  return dados;
}

// ---------- localização (obrigatória) ----------
// Na primeira abertura o app explica e pede a localização aproximada. Negada ou indisponível, o app fica
// bloqueado: é dela que saem as vagas do seu estado e as distâncias. O servidor guarda só a cidade mais próxima.
const PORTAO = {
  pedir: {
    titulo: "Vagas perto de você",
    texto: "O Radar mostra as vagas do seu estado e a distância até cada uma. Para isso, precisa da sua localização aproximada.",
    botao: "Permitir localização",
  },
  negado: {
    titulo: "Sem localização, o Radar não abre",
    texto: "Você não permitiu a localização. Sem ela, o app não consegue buscar vagas da sua região nem calcular a distância até cada uma.",
    passos: ["Clique no ícone ao lado do endereço do site, na barra do navegador.", "Em Localização, escolha Permitir.", "Volte aqui e clique em Tentar de novo."],
    botao: "Tentar de novo",
    ainda: "O navegador ainda está bloqueando a localização.",
  },
  indisponivel: {
    titulo: "Não deu para achar sua localização",
    texto: "O navegador não informou onde você está. O Radar precisa disso para buscar vagas da sua região.",
    passos: ["Confira se a localização do computador está ligada (no Windows: Configurações, Privacidade e segurança, Localização).", "Clique em Tentar de novo."],
    botao: "Tentar de novo",
    ainda: "A localização continua indisponível.",
  },
  fora: { titulo: "O Radar só busca vagas no Brasil", botao: "Tentar de novo", ainda: "A localização continua fora do Brasil." },
  erro: { titulo: "Não deu para guardar a localização", botao: "Tentar de novo", ainda: "Ainda não deu. Confira se o app está aberto no terminal." },
};
let permissaoLocal = null;

function mostrarPortao(tipo, detalhe = "") {
  const p = PORTAO[tipo];
  const portao = $("#portao");
  const repetiu = !portao.hidden && portao.dataset.tipo === tipo && tipo !== "pedir";
  portao.dataset.tipo = tipo;
  portao.classList.toggle("bloqueio", tipo !== "pedir");
  $(".portao-selo use", portao).setAttribute("href", tipo === "pedir" ? "#i-local" : "#i-local-off");
  $("#portao-titulo").textContent = p.titulo;
  $("#portao-texto").textContent = detalhe || p.texto || "";
  const passos = $("#portao-passos");
  passos.hidden = !p.passos;
  passos.innerHTML = (p.passos || []).map((t) => `<li>${esc(t)}</li>`).join("");
  const botao = $("#portao-botao");
  botao.textContent = p.botao;
  botao.disabled = false;
  $("#portao-status").textContent = repetiu ? p.ainda : "";
  const abrindo = portao.hidden;
  portao.hidden = false;
  $("#casca").inert = true;
  document.body.classList.add("sem-local");
  if (abrindo || document.activeElement === document.body) botao.focus();
}

function fecharPortao() {
  $("#portao").hidden = true;
  $("#casca").inert = false;
  document.body.classList.remove("sem-local");
}

function pedirLocal() {
  if (!("geolocation" in navigator)) return mostrarPortao("indisponivel");
  const botao = $("#portao-botao");
  botao.disabled = true;
  botao.textContent = "Esperando o navegador…";
  const arredondar = (n) => Math.round(n * 100) / 100; // cerca de 1 km: basta para achar a cidade
  navigator.geolocation.getCurrentPosition(async (pos) => {
    try {
      await api("/api/localizacao", { method: "POST", body: { lat: arredondar(pos.coords.latitude), lon: arredondar(pos.coords.longitude) } });
      // a localização tinha sumido com o app aberto: recarrega para não sobrar distância da cidade antiga
      if (estado.app?.casa) return location.reload();
      fecharPortao();
      iniciar();
    } catch (e) {
      mostrarPortao(e.status === 422 ? "fora" : "erro", e.message);
    }
  }, (erro) => mostrarPortao(erro.code === erro.PERMISSION_DENIED ? "negado" : "indisponivel"),
  { enableHighAccuracy: false, timeout: 20000, maximumAge: 3600000 });
}
$("#portao-botao").addEventListener("click", pedirLocal);

async function exigirLocal() {
  if (!$("#portao").hidden) return;
  if (!("geolocation" in navigator)) return mostrarPortao("indisponivel");
  try {
    permissaoLocal ||= await navigator.permissions?.query({ name: "geolocation" });
    // a pessoa liberou pelo ícone do navegador depois de negar: segue sem precisar clicar
    if (permissaoLocal) permissaoLocal.onchange = () => {
      if (permissaoLocal.state === "granted" && !$("#portao").hidden && $("#portao").dataset.tipo === "negado") pedirLocal();
    };
  } catch { /* navegador sem a API de permissões: o pedido normal resolve */ }
  // Mesmo com o navegador já liberado, o app pede de novo: sem data/localizacao.json (primeira vez ou
  // arquivo apagado), a pessoa decide outra vez se o Radar usa a localização.
  mostrarPortao(permissaoLocal?.state === "denied" ? "negado" : "pedir");
}

const icone = (n, c = "") => `<svg class="ic ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;

async function tentar(fn) {
  try {
    await fn();
    return true;
  } catch (e) {
    if (e.status !== 428) avisar(e.message, true); // sem localização: a tela de localização já explica
    return false;
  }
}

let timerAviso;
function avisar(msg, ruim = false, acao = null) {
  const el = $("#aviso");
  clearTimeout(timerAviso);
  el.setAttribute("role", ruim ? "alert" : "status");
  el.innerHTML = icone(ruim ? "alerta" : "check") + `<span>${esc(msg)}</span>`;
  el.classList.remove("escondido");
  let restante = acao ? 8000 : ruim ? 7000 : 3500;
  let inicio;
  const esconder = () => {
    clearTimeout(timerAviso);
    el.classList.add("escondido");
    el.replaceChildren();
  };
  const pausar = () => {
    if (inicio == null) return;
    clearTimeout(timerAviso);
    restante -= performance.now() - inicio;
    inicio = null;
  };
  const continuar = () => {
    if (inicio != null || el.matches(":hover, :focus-within")) return;
    inicio = performance.now();
    timerAviso = setTimeout(esconder, restante);
  };
  if (acao) {
    const b = document.createElement("button");
    b.textContent = acao.rotulo;
    b.setAttribute("aria-keyshortcuts", "Control+z Meta+z");
    b.title = "Desfazer (Ctrl+Z)";
    const origem = document.activeElement;
    b.onclick = () => {
      if (document.activeElement === b && origem.isConnected) origem.focus();
      esconder();
      acao.fn();
    };
    el.append(b);
  }
  el.onmouseenter = el.onfocusin = pausar;
  el.onmouseleave = el.onfocusout = continuar;
  continuar();
}

document.addEventListener("keydown", (e) => {
  if (e.defaultPrevented || e.shiftKey || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "z") return;
  if ($("#dialogo").open || $("#menu-mover").matches(":popover-open") ||
      e.target.closest("input, textarea, [contenteditable]")) return;
  const b = $("#aviso button");
  if (b) { e.preventDefault(); b.click(); }
});

function manterFoco(raiz, desenhar) {
  const foco = document.activeElement;
  const chave = raiz.contains(foco) && foco.dataset.foco;
  const linha = chave ? foco.closest(".vaga") : null;
  const indice = linha ? [...raiz.querySelectorAll(".vaga")].indexOf(linha) : -1;
  const grupo = linha?.closest("section")?.dataset.status;
  desenhar();
  if (!chave) return;
  const mesmo = $(`[data-foco="${CSS.escape(chave)}"]`, raiz);
  const proximo = raiz.querySelectorAll(".vaga .titulo")[indice];
  const titulo = grupo && $(`section[data-status="${grupo}"] h3`, raiz);
  (mesmo || proximo || titulo || $("h3, h2", raiz) || raiz).focus();
}

function selecionarAba(lista, ativa) {
  lista.querySelectorAll('[role="tab"]').forEach((b) => {
    b.classList.toggle("ativa", b === ativa);
    b.setAttribute("aria-selected", b === ativa);
    b.tabIndex = b === ativa ? 0 : -1;
  });
  if (lista.scrollWidth > lista.clientWidth) {
    const caixa = lista.getBoundingClientRect(), aba = ativa.getBoundingClientRect();
    if (aba.left < caixa.left) lista.scrollLeft += aba.left - caixa.left;
    if (aba.right > caixa.right) lista.scrollLeft += aba.right - caixa.right;
  }
}

function abasTeclado(lista, aoEscolher) {
  lista.addEventListener("click", (e) => {
    const b = e.target.closest('[role="tab"]');
    if (b) aoEscolher(b);
  });
  lista.addEventListener("keydown", (e) => {
    const abas = [...lista.querySelectorAll('[role="tab"]')];
    const i = abas.indexOf(e.target);
    if (i < 0) return;
    const anterior = (i + abas.length - 1) % abas.length, proxima = (i + 1) % abas.length;
    const pos = { ArrowLeft: anterior, ArrowUp: anterior, ArrowRight: proxima, ArrowDown: proxima, Home: 0, End: abas.length - 1 };
    const b = abas[pos[e.key]];
    if (!b) return;
    e.preventDefault();
    b.focus({ preventScroll: true });
    aoEscolher(b);
  });
}

function esqueleto(n, tipo, mensagem = "Carregando…") {
  return `<span class="sr" role="status">${esc(mensagem)}</span>` +
    `<div class="esqueleto ${tipo}" aria-hidden="true"></div>`.repeat(n);
}

function vazio({ icone: simbolo, titulo, texto, acao }) {
  const el = document.createElement("div");
  el.className = "vazio";
  el.innerHTML = icone(simbolo) + `<h3 tabindex="-1">${esc(titulo)}</h3>` +
    (texto ? `<p>${esc(texto)}</p>` : "");
  if (acao) {
    const b = document.createElement("button");
    b.className = "btn";
    b.textContent = acao.rotulo;
    b.onclick = acao.fn;
    el.append(b);
  }
  return el;
}

function erroBloco(msg, tentarDeNovo) {
  const el = vazio({ icone: "alerta", titulo: msg, acao: { rotulo: "Tentar de novo", fn: tentarDeNovo } });
  el.classList.add("erro");
  el.setAttribute("role", "alert");
  return el;
}

function dataHora(iso, curto = false) {
  if (!iso) return "";
  const d = new Date(iso);
  const opc = curto
    ? { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }
    : { weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" };
  return d.toLocaleString("pt-BR", opc).replace(".", "");
}
const isoLocal = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
const mesmoDia = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

async function comBotao(botao, texto, fn) {
  const original = botao.innerHTML;
  botao.disabled = true;
  botao.textContent = texto;
  try { return await fn(); } finally { botao.disabled = false; botao.innerHTML = original; }
}

// ---------- navegação ----------
function irPara(tela) {
  const aba = $("#aba-" + tela);
  selecionarAba($(".abas"), aba);
  document.querySelectorAll(".tela").forEach((t) => t.classList.toggle("ativa", t.id === "tela-" + tela));
  if (tela !== "habilidades") {
    clearTimeout(timerColeta);
    pedidoHabilidades++;
  }
  if (tela === "calendario") desenharCalendario();
  if (tela === "habilidades") carregarHabilidades();
  if (tela === "perfis") desenharPerfis();
  if (tela === "buscar") desenharBuscaPerfil();
  if (tela === "meuli") carregarMeuLinkedin();
  if (tela === "quadro" && $("#etapas .ativa")) selecionarAba($("#etapas"), $("#etapas .ativa"));
  aba.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}
abasTeclado($(".abas"), (b) => irPara(b.dataset.tela));

const entrevistasAtivas = () => estado.entrevistas
  .filter((e) => !["encerrada", "excluida"].includes(e.vaga_status))
  .sort((a, b) => new Date(a.inicio) - new Date(b.inicio));
const porAderencia = (a, b) => (b.aderencia ?? -1) - (a.aderencia ?? -1);

function proximoPasso(entrevistas = entrevistasAtivas(), hoje = new Date()) {
  const proxima = entrevistas.find((e) => new Date(e.inicio) >= hoje - 3600e3);
  if (proxima) {
    const inicio = new Date(proxima.inicio);
    const dia = (n) => new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate() + n);
    return {
      texto: `${dataHora(proxima.inicio)} · ${proxima.vaga_empresa || proxima.vaga_titulo}`,
      detalhe: "Preparar a conversa",
      acao: () => abrirVaga(proxima.vaga_id, "preparo"),
      naSemana: inicio >= dia(0) && inicio < dia(7),
    };
  }
  const passo = (texto, v, aba, detalhe = "") => ({
    texto, detalhe, acao: () => abrirVaga(v.id, aba), naSemana: false,
  });
  const passada = entrevistas.findLast((e) => !e.resultado?.trim() && new Date(e.inicio) >= hoje - 14 * 86400e3);
  if (passada) return passo(`Como foi a conversa com ${passada.vaga_empresa || passada.vaga_titulo}?`, { id: passada.vaga_id }, "entrevistas");
  const oferta = estado.vagas.find((v) => v.status === "oferta");
  if (oferta) return passo(`Responder a oferta de ${oferta.empresa || oferta.titulo}`, oferta, "vaga");
  const salvas = estado.vagas.filter((v) => v.status === "salva");
  const melhor = salvas.filter((v) => !v.tem_curriculo).sort(porAderencia)[0];
  if (melhor) return passo(`Gerar currículo para ${melhor.empresa || melhor.titulo}`, melhor, "curriculo",
    melhor.aderencia == null ? "" : `${melhor.aderencia}% de aderência`);
  if (salvas.length) return passo(`Enviar candidatura para ${salvas[0].empresa || salvas[0].titulo}`, salvas[0], "vaga");
  return { texto: "Buscar vagas", detalhe: "", acao: () => irPara("buscar"), naSemana: false };
}

function desenharSemana() {
  const hoje = new Date(), entrevistas = entrevistasAtivas();
  const passo = proximoPasso(entrevistas, hoje);
  const proxima = entrevistas.find((e) => new Date(e.inicio) >= hoje - 3600e3);
  const lista = $("#semana-dias");
  lista.replaceChildren();
  let total = 0;
  for (let i = 0; i < 7; i++) {
    const d = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate() + i);
    const dia = d.toLocaleDateString("pt-BR", { weekday: "short" }).replace(".", "");
    const eventos = entrevistas.filter((e) => mesmoDia(new Date(e.inicio), d));
    total += eventos.length;
    const li = document.createElement("li");
    if (!i) li.className = "hoje";
    li.innerHTML = `<span class="data-dia">${i ? dia : "hoje"} ${d.getDate()}</span>
      <button class="dia-curto${eventos.length ? " ocupado" : ""}">${dia}<b>${d.getDate()}</b></button>`;
    const calendario = () => { estado.mes = d; irPara("calendario"); };
    const curto = $(".dia-curto", li);
    curto.ariaLabel = `Abrir calendário em ${d.toLocaleDateString("pt-BR")} · ${eventos.length} entrevista(s)`;
    curto.onclick = calendario;
    // Mesmo após duas conversas no dia, mantenha a próxima à vista.
    const visiveis = eventos.slice(0, 2);
    if (eventos.indexOf(proxima) >= 2) visiveis[1] = proxima;
    for (const e of visiveis) {
      const b = document.createElement("button");
      b.className = "conversa" + (e === proxima ? " destaque" : "");
      const hora = new Date(e.inicio).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
      b.textContent = `${hora} ${e.vaga_empresa || e.vaga_titulo}`;
      b.title = `${b.textContent} · ${e.etapa}`;
      b.onclick = () => abrirVaga(e.vaga_id, "entrevistas");
      li.append(b);
    }
    if (eventos.length > 2) {
      const mais = document.createElement("button");
      mais.className = "conversa";
      mais.textContent = "+" + (eventos.length - 2);
      mais.onclick = calendario;
      li.append(mais);
    }
    lista.append(li);
  }
  $("#semana-vazia").hidden = total > 0;
  const alvo = $("#proximo-passo");
  alvo.classList.toggle("na-semana", passo.naSemana);
  alvo.innerHTML = `<h2>Próximo passo</h2><button class="destaque"><span>${esc(passo.texto)}</span>${passo.detalhe ? `<small>${esc(passo.detalhe)}</small>` : ""}</button>`;
  const b = $("button", alvo);
  b.title = [passo.texto, passo.detalhe].filter(Boolean).join(" · ");
  b.onclick = passo.acao;
}

// ---------- habilidades (raio-X do mercado + trilha) ----------
const STATUS_TRILHA = [["a_fazer", "A fazer"], ["fazendo", "Fazendo"], ["feito", "Feito"]];

let timerColeta, pedidoHabilidades = 0;

function desenharColeta(c, acompanhar = true) {
  if (c.rodando || estado.coletando) estado.habTermos = null;
  estado.coletando = c.rodando;
  const botao = $("#form-coleta button");
  if (botao.disabled !== c.rodando) {
    botao.disabled = c.rodando;
    botao.textContent = c.rodando ? "Coletando…" : "Coletar vagas de novo";
  }
  $("#coleta-status").innerHTML = c.rodando
    ? `<p class="carregando">Lendo vagas do LinkedIn (${esc(c.mensagem)}). Leva uns 3 minutos; pode usar o resto do app.</p>`
    : c.erro ? `<p class="erro">A última coleta falhou: ${esc(c.erro)}</p>` : "";
  clearTimeout(timerColeta);
  if (acompanhar && c.rodando) timerColeta = setTimeout(() => carregarHabilidades(true), 5000);
}

async function coletarVagas(ev) {
  ev.preventDefault();
  const f = new FormData(ev.currentTarget);
  const consultas = String(f.get("consultas")).split(";").map((x) => x.trim()).filter(Boolean);
  const pedido = ++pedidoHabilidades;
  desenharColeta({ rodando: true, mensagem: "começando…" }, false);
  try {
    const body = { consultas, por_consulta: Number(f.get("por_consulta")) };
    const c = await api("/api/habilidades/coletar", { method: "POST", body });
    if (pedido !== pedidoHabilidades) return;
    if (c.rodando) desenharColeta(c);
    else carregarHabilidades(true);
  } catch (err) {
    if (pedido === pedidoHabilidades) desenharColeta({ rodando: false, erro: err.message });
  }
}

async function carregarHabilidades(atualizando = false) {
  clearTimeout(timerColeta);
  const pedido = ++pedidoHabilidades;
  const alvo = $("#habilidades");
  if (!atualizando) alvo.innerHTML = esqueleto(3, "linha-vaga");
  let h;
  try { h = await api("/api/habilidades"); } catch (e) {
    if (pedido !== pedidoHabilidades) return;
    if (atualizando) {
      $("#coleta-status").replaceChildren(erroBloco(e.message, () => carregarHabilidades(true)));
    } else alvo.replaceChildren(erroBloco(e.message, () => carregarHabilidades()));
    return;
  }
  if (pedido !== pedidoHabilidades) return;
  if (!atualizando) {
    const consultas = h.amostra.consultas?.length ? h.amostra.consultas : h.consultas_padrao;
    alvo.innerHTML = `
      <header class="bloco">
        <h2>Raio-X do mercado</h2>
        <p id="amostra" class="dica"></p>
        <form id="form-coleta">
          <label>Buscas (separe com ponto e vírgula)<input name="consultas" value="${esc(consultas.join("; "))}"></label>
          <label>Vagas por busca
            <select name="por_consulta"><option>10</option><option selected>15</option><option>25</option></select>
          </label>
          <button class="btn" type="submit">Coletar vagas de novo</button>
        </form>
        <div id="coleta-status" role="status"></div>
        <div id="amostra-erros" class="erro"></div>
      </header>
      <div id="ranking"></div>
      <section class="bloco">
        <h3>Trilha: aprender fazendo no próprio Radar</h3>
        <p class="dica">Cada etapa é uma parte nova deste projeto que exercita o que falta. A ordem segue o quanto cada uma ajuda nas vagas acima. Quando terminar uma etapa, registre em <code>perfil/experiencias.md</code> o que você fez de verdade. Aí o currículo passa a mostrar.</p>
        <ol id="trilha"></ol>
      </section>`;
    $("#form-coleta").onsubmit = coletarVagas;
    desenharTrilha(h);
  }
  desenharColeta(h.coleta);
  if (!atualizando || !h.coleta.rodando) desenharRanking(h);
}

function linhaHabilidade(t, i) {
  const largura = Math.max(0, Math.min(100, Number(t.pct) || 0));
  const requisito = Math.max(0, Math.min(100, 100 * t.requisito / t.vagas || 0));
  const exemplos = (t.exemplos || []).slice(0, 5).map((ex) => {
    const url = typeof ex === "string" ? ex : ex.url;
    const nome = [ex.titulo, ex.empresa].filter(Boolean).join(" · ") || url;
    return `<li><a href="${urlSegura(url)}" target="_blank" rel="noopener">${esc(nome)}</a></li>`;
  });
  return `<details class="hab-linha" ${i >= 12 ? "hidden" : ""}>
    <summary>
      <span class="hab-nome">${icone("baixo")}<span>${t.tenho ? `<mark class="marca">${esc(t.termo)}</mark>` : esc(t.termo)}</span></span>
      <span class="hab-barra" aria-hidden="true"><span style="width:${largura}%"><span style="width:${requisito}%"></span></span></span>
      <b>${esc(t.pct)}%</b>
      <span class="sub">${esc(t.vagas)} ${t.vagas === 1 ? "vaga" : "vagas"}<span class="sr">, ${esc(t.requisito)} como requisito</span></span>
    </summary>
    <p>${t.tenho ? `Prova no seu perfil: ${esc(t.evidencia)}` :
      "Sem prova no seu perfil. Se você tem experiência, registre em <code>perfil/experiencias.md</code>."}</p>
    ${exemplos.length ? `<ul>${exemplos.join("")}</ul>` : ""}
  </details>`;
}

function desenharRanking(h) {
  const a = h.amostra;
  $("#amostra").textContent = a.total
    ? `${a.total} vagas públicas do LinkedIn (${a.local || "Brasil"}), coletadas em ${(a.criado_em || "").replace("T", " ").slice(0, 16)}. Buscas: ${(a.consultas || []).map((x) => `"${x}"`).join(", ")}.`
    : "Ainda sem amostra do mercado. Colete vagas para ver o que elas mais pedem.";
  $("#amostra-erros").textContent = a.erros?.length ? `Algumas vagas não abriram: ${a.erros.slice(0, 3).join(" | ")}` : "";
  const alvo = $("#ranking");
  if (!a.total) return alvo.replaceChildren();
  const coluna = (nome, itens, mensagem) => `
    <section>
      <h3>${nome} <span class="n">(${itens.length})</span></h3>
      ${itens.map(linhaHabilidade).join("") || `<p class="sub">${mensagem}</p>`}
      ${itens.length > 12 ? `<button class="btn sec">Mostrar todas as ${itens.length}</button>` : ""}
    </section>`;
  alvo.innerHTML = `<p class="dica">Azul escuro: pedida como requisito. Azul claro: só citada.</p>
    <div class="hab-colunas">
      ${coluna("O que falta", a.ranking.filter((t) => !t.tenho && t.vagas >= 2), "Nada pendente nesta amostra.")}
      ${coluna("O que você já tem", a.ranking.filter((t) => t.tenho), "Nenhuma habilidade comprovada ainda.")}
    </div>`;
  alvo.querySelectorAll("button").forEach((b) => b.onclick = () => {
    const linhas = b.parentElement.querySelectorAll("details[hidden]");
    linhas.forEach((linha) => linha.hidden = false);
    $("summary", linhas[0]).focus({ preventScroll: true });
    b.remove();
  });
}

function desenharTrilha(h) {
  const alvo = $("#trilha");
  const proxima = h.trilha.some((e) => e.status === "fazendo") ? null : h.trilha.find((e) => e.status === "a_fazer");
  alvo.innerHTML = h.trilha.map((e, i) => `
    <li class="etapa">
      <details ${e.status === "fazendo" || e === proxima ? "open" : ""}>
        <summary>${icone("baixo")}<span>${i + 1}. ${esc(e.titulo)}</span></summary>
        <p class="sub">${e.lacunas.length ? "Cobre: " + e.lacunas.map((l) => `${esc(l.termo)} (${esc(l.pct)}%)`).join(", ") : "Não cobre lacunas desta amostra."}</p>
        <ol>${e.passos.map((p) => `<li>${esc(p).replace(/`([^`]+)`/g, "<code>$1</code>")}</li>`).join("")}</ol>
        <p class="sub">Prova para o currículo: ${esc(e.prova)}</p>
        <label>Anotações<textarea class="etapa-notas" data-etapa="${esc(e.id)}" rows="2" placeholder="Links, o que aprendeu, dúvidas">${esc(e.notas)}</textarea></label>
      </details>
      <select class="etapa-status" data-etapa="${esc(e.id)}" aria-label="Status de ${esc(e.titulo)}">
        ${STATUS_TRILHA.map(([v, r]) => `<option value="${v}" ${e.status === v ? "selected" : ""}>${r}</option>`).join("")}
      </select>
    </li>`).join("");
  alvo.querySelectorAll(".etapa").forEach((el, i) => {
    const etapa = h.trilha[i], status = $(".etapa-status", el), notas = $(".etapa-notas", el);
    const salvar = (body) => salvarCampo("trilha-" + etapa.id, () =>
      api(`/api/trilha/${encodeURIComponent(etapa.id)}`, { method: "PATCH", body }));
    el.dataset.status = etapa.status;
    status.onchange = async () => {
      const valor = status.value;
      if (await salvar({ status: valor })) {
        etapa.status = valor;
        if (valor === "feito") avisar("Boa! Agora registre o que fez em perfil/experiencias.md.");
      }
      // Atualize só a etapa alterada, sem fechar as demais nem trocar o foco.
      el.dataset.status = etapa.status;
      if (status.value === valor) status.value = etapa.status;
    };
    notas.onchange = async () => {
      if (await salvar({ notas: notas.value })) avisar("Anotação salva");
    };
  });
}

// ---------- carregar ----------
function erroQuadro() {
  $("#kanban").replaceChildren(erroBloco("Não foi possível carregar o quadro.", iniciar));
}

async function carregar() {
  try {
    [estado.vagas, estado.entrevistas] = await Promise.all([api("/api/vagas"), api("/api/entrevistas"), carregarPerfis()]);
  } catch {
    erroQuadro();
    return false;
  }
  desenharKanban();
  desenharCalendario();
  desenharBuscaPerfil();
  desenharSemana();
  if (estado.vaga) desenharTopoVaga();
  return true;
}

// ---------- perfis de busca ----------
// Um perfil = um tipo de vaga que você procura (ex.: desenvolvedor, analista de sistemas), com as buscas dele
// e um currículo base. Cada vaga do quadro pode ficar ligada a um perfil.
estado.perfilQuadro = localStorage.getItem("perfilQuadro") || "todos"; // "todos", "sem" ou o número do perfil
estado.perfilBusca = localStorage.getItem("perfilBusca"); // null = ainda não escolheu; "" = sem perfil
const perfilPorId = (id) => estado.perfis.find((p) => String(p.id) === String(id));
const nomePerfil = (id) => perfilPorId(id)?.nome || "";
const testePerfil = (v) => estado.perfilQuadro === "todos" || (estado.perfilQuadro === "sem" ? !v.perfil_id : String(v.perfil_id) === estado.perfilQuadro);

async function carregarPerfis() {
  const r = await api("/api/perfis");
  estado.perfis = r.perfis;
  estado.semPerfil = r.sem_perfil;
  if (!["todos", "sem"].includes(estado.perfilQuadro) && !perfilPorId(estado.perfilQuadro)) estado.perfilQuadro = "todos";
  if (estado.perfilBusca === null || (estado.perfilBusca && !perfilPorId(estado.perfilBusca))) {
    estado.perfilBusca = estado.perfis[0] ? String(estado.perfis[0].id) : "";
  }
}

function escolherPerfilQuadro(id) {
  estado.perfilQuadro = String(id);
  localStorage.setItem("perfilQuadro", estado.perfilQuadro);
  desenharKanban();
}

function escolherPerfilBusca(id) {
  estado.perfilBusca = String(id ?? "");
  localStorage.setItem("perfilBusca", estado.perfilBusca);
  desenharBuscaPerfil();
}

const rotuloOpcao = (campo, valor) => [...$("#form-busca").elements[campo].options].find((o) => o.value === valor)?.textContent || "";
const rotuloBusca = (b) => [b.q, b.local, ...["modalidade", "periodo", "nivel"].map((c) => (b[c] ? rotuloOpcao(c, b[c]) : ""))].filter(Boolean).join(" · ");

// Preenche o formulário com uma busca salva e roda.
function rodarBusca(b) {
  const f = $("#form-busca");
  f.elements.q.value = b.q;
  f.elements.local.value = b.local || "Brasil";
  for (const c of ["modalidade", "periodo", "nivel"]) f.elements[c].value = b[c] || "";
  f.requestSubmit(f.querySelector("[type=submit]"));
}

function desenharBuscaPerfil() {
  const alvo = $("#busca-perfil");
  if (!estado.perfis.length) {
    alvo.innerHTML = `<p class="dica">Procura mais de um tipo de vaga? Crie perfis na aba Perfis: cada um guarda as próprias buscas e um currículo base.</p>`;
    return;
  }
  const p = perfilPorId(estado.perfilBusca);
  const chip = (id, nome) => {
    const ativo = estado.perfilBusca === String(id);
    return `<button type="button" class="filtro${ativo ? " ativo" : ""}" data-perfil="${esc(id)}" aria-pressed="${ativo}">${esc(nome)}</button>`;
  };
  alvo.innerHTML = `
    <div class="filtro-quadro"><span class="rotulo">Buscar para o perfil:</span>${estado.perfis.map((x) => chip(x.id, x.nome)).join("")}${chip("", "Sem perfil")}</div>
    ${p ? `<div class="filtro-quadro"><span class="rotulo">Buscas salvas de ${esc(p.nome)}:</span>
      ${p.buscas.map((b, i) => `<button type="button" class="filtro busca-salva" data-i="${i}" title="Buscar agora no LinkedIn">${icone("busca")} ${esc(rotuloBusca(b))}</button>`).join("") || `<span class="sub">nenhuma ainda</span>`}
      <button type="button" class="filtro tracejado" id="salvar-busca" title="Guarda neste perfil o que está nos campos abaixo">${icone("mais")} Salvar a busca atual</button></div>
      <p class="dica">As vagas que você salvar daqui entram no quadro marcadas como ${esc(p.nome)}.</p>` : ""}`;
  alvo.querySelectorAll("[data-perfil]").forEach((b) => b.addEventListener("click", () => {
    escolherPerfilBusca(b.dataset.perfil);
    $('[aria-pressed="true"]', alvo).focus();
  }));
  alvo.querySelectorAll(".busca-salva").forEach((b) => b.addEventListener("click", () => rodarBusca(p.buscas[Number(b.dataset.i)])));
  $("#salvar-busca")?.addEventListener("click", async () => {
    const atual = Object.fromEntries(new FormData($("#form-busca")));
    if (!String(atual.q || "").trim()) return avisar("Escreva o cargo ou as palavras-chave antes de salvar a busca.", true);
    try {
      const novo = await api(`/api/perfis/${p.id}`, { method: "PATCH", body: { buscas: [...p.buscas, atual] } });
      avisar(novo.buscas.length > p.buscas.length ? `Busca salva em ${p.nome}` : "Essa busca já estava salva neste perfil");
      await carregarPerfis();
      desenharBuscaPerfil();
    } catch (err) { avisar(err.message, true); }
  });
}

function dialogoPerfil(p) {
  dialogo(`
    <h3>${p ? "Editar perfil" : "Novo perfil"}</h3>
    <label>Nome do perfil<input name="nome" required maxlength="60" value="${esc(p?.nome || "")}" placeholder="Ex.: Analista de Sistemas"></label>
    <label>Título no topo do currículo<input name="titulo" maxlength="80" value="${esc(p?.titulo || "")}" placeholder="Se ficar vazio, usa o nome do perfil"></label>
    <label>Foco do currículo base (palavras-chave separadas por vírgula)<textarea name="foco" rows="3" placeholder="Ex.: levantamento de requisitos, ERP, SQL, integrações">${esc(p?.foco || "")}</textarea></label>
    <p class="sub">O foco diz o que entra primeiro no currículo base. Só aparece o que já está no seu perfil de experiências; nada é inventado.</p>
    <label>Buscas no LinkedIn (uma por linha)<textarea name="buscas" rows="4" placeholder="Analista de Sistemas&#10;Analista de Sistemas ERP">${esc((p?.buscas || []).map((b) => b.q).filter((q, i, qs) => qs.indexOf(q) === i).join("\n"))}</textarea></label>`,
    async (f) => {
      // Cada linha vira uma busca; as que já existiam mantêm os filtros (local, modalidade, data, nível).
      const antigas = p?.buscas || [];
      const buscas = String(f.buscas).split("\n").map((l) => l.trim()).filter(Boolean).flatMap((q) => {
        const iguais = antigas.filter((b) => b.q.toLowerCase() === q.toLowerCase());
        return iguais.length ? iguais : [{ q }];
      });
      const corpo = { nome: f.nome, titulo: f.titulo, foco: f.foco, buscas };
      await api(p ? `/api/perfis/${p.id}` : "/api/perfis", { method: p ? "PATCH" : "POST", body: corpo });
      await carregar();
      await desenharPerfis();
      avisar(p ? "Perfil atualizado" : "Perfil criado");
    });
}

function cartaoPerfil(p, info) {
  const gerar = !p.tem_curriculo || p.desatualizado;
  const url = `/perfis/${esc(p.id)}/curriculo`;
  const quando = (p.curriculo_em || "").slice(0, 16).replace(/^(\d{4})-(\d{2})-(\d{2})[T ]/, "$3/$2/$1 ");
  const imprimir = p.tem_curriculo
    ? `<a class="btn${gerar ? " sec" : ""}" href="${url}" target="_blank" rel="noopener">${icone("imprimir")}Abrir para imprimir</a>` : "";
  return `
    <article class="cartao-perfil" data-id="${esc(p.id)}">
      <header class="perfil-topo">
        <h3>${esc(p.nome)}</h3>
        <button class="pf-quadro" title="Ver só estas vagas no quadro">${esc(p.vagas)} ${p.vagas === 1 ? "vaga" : "vagas"} no quadro</button>
      </header>
      <dl>
        <dt>Título no currículo</dt>
        <dd>${esc(p.titulo || p.nome)}</dd>
        <dt>Buscas</dt>
        <dd class="filtro-quadro">${p.buscas.map((b, i) => `
          <button class="filtro pf-busca" data-i="${i}" title="Buscar agora no LinkedIn">${icone("busca")} ${esc(rotuloBusca(b))}</button>`).join("") ||
          `<span class="sub">Nenhuma busca salva. Use "Editar perfil" ou salve uma busca na aba Buscar vagas.</span>`}</dd>
        <dt>Foco</dt>
        <dd>${esc(p.foco) || `<span class="sub">Sem foco: o currículo base sai sem prioridade.</span>`}</dd>
        <dt>Currículo base</dt>
        <dd>
          <div class="sub">${p.tem_curriculo ? `${icone("check")} Gerado em ${esc(quando)}` : `${icone("curriculo")} Ainda não gerado`}</div>
          ${p.desatualizado ? `<div class="erro">${icone("alerta")} Suas experiências mudaram depois disso. Gere de novo.</div>` : ""}
          <div class="acoes-linha">
            ${gerar ? "" : imprimir}
            <button class="btn pf-gerar${gerar ? "" : " sec"}">${gerar ? "Gerar currículo base" : "Gerar de novo"}</button>
            ${gerar ? imprimir : ""}
            ${p.tem_curriculo && p.tem_pdf ? `<a class="btn sec" href="${url}.pdf">${icone("baixar")}Baixar PDF</a>` : ""}
            ${p.tem_curriculo ? `<button class="btn sec pf-texto">${icone("editar")}Editar texto</button>` : ""}
          </div>
          <div class="pf-info">${info[p.id] || ""}</div>
        </dd>
      </dl>
      <footer class="acoes-linha perfil-pe">
        <button class="btn sec pf-editar">Editar perfil</button>
        <button class="btn perigo pf-apagar">Apagar perfil</button>
      </footer>
    </article>`;
}

async function desenharPerfis(info = {}) {
  const alvo = $("#perfis");
  alvo.innerHTML = `<div class="perfis">${esqueleto(2, "esqueleto-perfil")}</div>`;
  try { await carregarPerfis(); } catch (e) {
    alvo.replaceChildren(erroBloco(e.message, () => desenharPerfis(info)));
    return;
  }
  alvo.innerHTML = `
    <header class="bloco">
      <h2>Perfis de busca</h2>
      <p class="dica">Um perfil é um tipo de vaga que você procura. Cada um tem as próprias buscas no LinkedIn e um currículo base pronto, com o mesmo histórico contado com outro foco. Suas experiências continuam em um lugar só (<code>perfil/experiencias.md</code>); o perfil só escolhe o que aparece primeiro. Para uma vaga específica, o currículo sob medida continua na ficha da vaga.</p>
      <div class="acoes-linha">
        <button class="btn" id="pf-novo">Novo perfil</button>
        ${estado.semPerfil && estado.perfis.length ? `<button class="btn sec" id="pf-distribuir" title="Pelo título de cada vaga. Você pode trocar depois na ficha da vaga.">Sugerir perfil para ${esc(estado.semPerfil)} ${estado.semPerfil === 1 ? "vaga" : "vagas"} sem perfil</button>` : ""}
      </div>
    </header>
    <div class="perfis">${estado.perfis.map((p) => cartaoPerfil(p, info)).join("")}</div>`;
  if (!estado.perfis.length) $(".perfis", alvo).append(vazio({
    icone: "perfil", titulo: "Nenhum perfil ainda",
    texto: "Crie um perfil para cada tipo de vaga que você procura. Ele guarda as buscas e um currículo base.",
    acao: { rotulo: "Criar perfil", fn: () => dialogoPerfil(null) },
  }));
  $("#pf-novo").addEventListener("click", () => dialogoPerfil(null));
  $("#pf-distribuir")?.addEventListener("click", (e) => comBotao(e.currentTarget, "Distribuindo…", async () => {
    try {
      const r = await api("/api/perfis/distribuir", { method: "POST" });
      await carregar();
      await desenharPerfis();
      avisar(`${r.distribuidas} vaga(s) ganharam perfil${r.sem_perfil ? `; ${r.sem_perfil} ficaram sem, porque o título não diz qual` : ""}.`);
    } catch (err) { avisar(err.message, true); }
  }));
  alvo.querySelectorAll(".cartao-perfil").forEach((el) => {
    const p = perfilPorId(el.dataset.id);
    $(".pf-quadro", el).addEventListener("click", () => { escolherPerfilQuadro(p.id); irPara("quadro"); });
    el.querySelectorAll(".pf-busca").forEach((b) => b.addEventListener("click", () => {
      escolherPerfilBusca(p.id);
      irPara("buscar");
      rodarBusca(p.buscas[Number(b.dataset.i)]);
    }));
    $(".pf-editar", el).addEventListener("click", () => dialogoPerfil(p));
    $(".pf-gerar", el).addEventListener("click", (e) => comBotao(e.currentTarget, "Gerando…", async () => {
      try {
        const r = await api(`/api/perfis/${p.id}/curriculo`, { method: "POST" });
        const partes = [];
        if (r.lacunas?.length) partes.push(`<p class="sub">Termos do foco sem evidência nas suas experiências (ficaram de fora):</p><div class="chips">${r.lacunas.map((l) => `<span class="chip">${esc(l)}</span>`).join("")}</div>`);
        if (r.ignorados?.length) partes.push(`<p class="sub">Termos do foco que o Radar não reconhece (não mudaram a ordem do currículo):</p><div class="chips">${r.ignorados.map((l) => `<span class="chip">${esc(l)}</span>`).join("")}</div>`);
        if (!r.pdf) partes.push(`<p class="dica">PDF automático indisponível: use "Abrir para imprimir" e salve como PDF.</p>`);
        partes.push(`<p class="sub">Arquivo: ${esc(r.arquivo)}</p>`);
        await desenharPerfis({ [p.id]: partes.join("") });
        avisar(`Currículo base de ${p.nome} gerado`);
      } catch (err) { avisar(err.message, true); }
    }));
    $(".pf-texto", el)?.addEventListener("click", async () => {
      try {
        const cv = await api(`/api/perfis/${p.id}/curriculo`);
        dialogo(`<h3>Editar currículo base (Markdown)</h3><textarea aria-label="Currículo base em Markdown" name="markdown" rows="22">${esc(cv.markdown)}</textarea>`,
          async (f) => { await api(`/api/perfis/${p.id}/curriculo`, { method: "PUT", body: f }); await desenharPerfis(); avisar("Currículo base salvo"); });
      } catch (err) { avisar(err.message, true); }
    });
    $(".pf-apagar", el).addEventListener("click", () => dialogo(`<h3>Apagar o perfil ${esc(p.nome)}?</h3><p>${p.vagas ? `As ${esc(p.vagas)} vaga(s) dele continuam no quadro, sem perfil. ` : ""}As buscas salvas somem. Os arquivos do currículo base continuam na pasta <code>carreira/curriculos</code>.</p>`,
      async () => { await api(`/api/perfis/${p.id}`, { method: "DELETE" }); await carregar(); await desenharPerfis(); avisar("Perfil apagado"); }, "Apagar perfil", { perigo: true, ocupado: "Apagando…" }));
  });
}

async function iniciar() {
  const quadro = $("#kanban");
  const repetindo = quadro.contains(document.activeElement);
  quadro.innerHTML = esqueleto(8, "linha-vaga");
  if (repetindo) quadro.focus();
  try {
    estado.app = await api("/api/estado");
    if (!estado.app.casa) {
      quadro.innerHTML = "";
      return exigirLocal();
    }
    const partes = [estado.app.ia ? `IA: ${estado.app.ia}` : "Gerador local (sem IA)"];
    partes.push(estado.app.perfil ? "perfil carregado" : "perfil não encontrado");
    partes.push(`perto de ${estado.app.casa}`);
    $("#estado-app").textContent = partes.join(" · ");
  } catch {
    $("#estado-app").textContent = "Servidor indisponível";
    erroQuadro();
    return;
  }
  await carregar();
}

// ---------- quadro ----------
const ANDAMENTO = ["oferta", "entrevista", "aplicada", "salva"];
const ETAPAS_QUADRO = [["andamento", "Em andamento"], ...COLUNAS];
const DICAS_ETAPA = {
  salva: ["Gere o currículo e se candidate.", "Nenhuma vaga salva. Cole um link acima ou busque vagas."],
  aplicada: ["Acompanhe o retorno.", "Quando você se candidatar, mova a vaga para cá."],
  entrevista: ["Prepare a próxima conversa.", "Vagas com entrevista marcada aparecem aqui."],
  oferta: ["Compare e responda.", "Nenhuma oferta ainda."],
  encerrada: ["Anote o que aprendeu.", "Nenhuma vaga encerrada."],
  excluida: ["Restaure se mudar de ideia.", "Nenhuma vaga excluída."],
};
// "casa": a vaga é do estado da sua localização (o servidor confere pelo local do anúncio).
const FILTROS_QUADRO = [
  ["todas", "Todas", () => true],
  ["perto", "Perto de você", (v) => v.regiao === "casa" && ["presencial", "híbrido"].includes(v.modelo)],
  ["presencial", "Presencial", (v) => v.modelo === "presencial"],
  ["hibrido", "Híbrida", (v) => v.modelo === "híbrido"],
  ["remotas", "Remota", (v) => v.modelo === "remoto"],
  ["sem-modelo", "Modelo não informado", (v) => !v.modelo],
];

const MODELOS = {
  "presencial": ["presencial", "presencial", "Presencial"],
  "híbrido": ["hibrido", "hibrida", "Híbrida"],
  "remoto": ["remoto", "remota", "Remota"],
};
function tagModelo(modelo) {
  const [classe, simbolo, nome] = MODELOS[modelo] || ["nao-diz", "sem-modelo", "Modelo não informado"];
  const dica = modelo ? `Modelo de trabalho: ${nome.toLowerCase()} (lido do texto da vaga)` : "O anúncio não diz se é presencial, híbrido ou remoto";
  return `<span class="tag-modelo ${classe}" title="${esc(dica)}">${icone(simbolo)} ${esc(nome)}</span>`;
}
// Só na híbrida: quantos dias por semana são presenciais.
const textoDias = (n) => `${n} ${n === 1 ? "dia presencial" : "dias presenciais"}`;
function tagDias(v) {
  if (v.modelo !== "híbrido") return "";
  if (!v.dias_presencial) return `<span class="tag-modelo nao-diz" title="O anúncio não diz quantos dias são presenciais. Quando souber, marque na ficha da vaga.">Dias não informados</span>`;
  return `<span class="tag-modelo hibrido" title="Por semana (${v.dias_manual ? "marcado por você" : "lido do texto da vaga"})">${esc(textoDias(v.dias_presencial))}</span>`;
}

// ---------- filtros de tecnologia, modelo de trabalho e distância ----------
// Valem no quadro, na busca e no "Meu LinkedIn"; cada tela guarda a sua escolha.
// Distância: em linha reta da sua cidade. Vaga remota passa sempre; vaga sem cidade some quando o filtro está ligado.
const DISTANCIAS = [20, 50, 100, 200];
const MODELOS_FX = [["presencial", "Presencial"], ["híbrido", "Híbrida"], ["remoto", "Remota"], ["", "Não informado"]];
const TEC_VISIVEIS = 12;
const fxVazio = () => ({ tec: [], todas: false, modelos: [], km: 0 });
function lerFx(tela) {
  try { return { ...fxVazio(), ...JSON.parse(localStorage.getItem(`fx-${tela}`) || "{}") }; } catch { return fxVazio(); }
}
estado.fx = { quadro: lerFx("quadro"), buscar: lerFx("buscar"), meuli: lerFx("meuli") };
estado.fxMais = {};
const temTec = (v, t) => (v.tecnologias || []).includes(t);
const fxTec = (f, v) => !f.tec.length || (f.todas ? f.tec.every((t) => temTec(v, t)) : f.tec.some((t) => temTec(v, t)));
const fxModelo = (f, v) => !f.modelos.length || f.modelos.includes(v.modelo || "");
const fxKm = (f, v, km = f.km) => !km || v.modelo === "remoto" || (v.distancia_km != null && v.distancia_km <= km);
const passaFx = (tela, v) => { const f = estado.fx[tela]; return fxTec(f, v) && fxModelo(f, v) && fxKm(f, v); };
const fxLigado = (tela) => { const f = estado.fx[tela]; return !!(f.tec.length || f.modelos.length || f.km); };
const nomeCasa = () => estado.app?.casa || "sua cidade";
const textoKm = (km) => km < 5 ? "menos de 5 km" : `${km} km`;
// "Itajaí, SC · 13 km" (a distância some na remota: lá ela não importa)
function localComKm(v) {
  if (v.distancia_km == null || v.modelo === "remoto") return esc(v.local || "");
  return `${esc(v.local || "")} <span class="km" title="Em linha reta de ${esc(nomeCasa())}">· ${textoKm(v.distancia_km)}</span>`;
}
// Tecnologias da vaga; as que você filtrou vêm primeiro e em destaque.
function selosTec(v, tela, max = 6) {
  const escolhidas = estado.fx[tela].tec;
  const lista = [...(v.tecnologias || [])].sort((a, b) => escolhidas.includes(b) - escolhidas.includes(a));
  const sobra = lista.length - max;
  return lista.slice(0, max).map((t) => `<span class="selo tec ${escolhidas.includes(t) ? "achada" : ""}">${esc(t)}</span>`).join("")
    + (sobra > 0 ? `<span class="selo tec mais" title="${esc(lista.slice(max).join(", "))}">+${sobra}</span>` : "");
}

// itens: as vagas da tela já com os outros filtros. aviso: texto curto (ex.: leitura em andamento).
function desenharFx(alvo, tela, itens, aoMudar, { comModelo = true, aviso = "" } = {}) {
  const f = estado.fx[tela];
  if (!itens.length && !fxLigado(tela) && !aviso) { alvo.innerHTML = ""; return; }
  // Cada contagem considera os outros dois filtros, para o número bater com o que aparece ao clicar.
  const contagem = new Map();
  for (const v of itens) if (fxModelo(f, v) && fxKm(f, v)) for (const t of v.tecnologias || []) contagem.set(t, (contagem.get(t) || 0) + 1);
  let tecs = [...contagem].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "pt-BR"));
  for (const t of f.tec) if (!contagem.has(t)) tecs.push([t, 0]);
  const aberto = estado.fxMais[tela];
  const fora = Math.max(0, tecs.length - TEC_VISIVEIS);
  if (!aberto) tecs = tecs.filter(([t], i) => i < TEC_VISIVEIS || f.tec.includes(t));
  const chip = (tipo, valor, nome, ativo, n) =>
    `<button type="button" class="filtro${ativo ? " ativo" : ""}" data-fx="${tipo}" data-v="${esc(valor)}" data-foco="fx-${tipo}-${esc(valor)}" aria-pressed="${ativo}">${esc(nome)}<span class="n">${n}</span></button>`;
  const linhas = [];
  if (tecs.length) {
    linhas.push(`<div class="filtro-quadro"><span class="rotulo">Tecnologia</span>${tecs.map(([t, n]) => chip("tec", t, t, f.tec.includes(t), n)).join("")}`
      + (fora ? `<button type="button" class="filtro tracejado" data-fx="mais" data-foco="fx-mais">${aberto ? "Mostrar menos" : `Mais ${fora}`}</button>` : "")
      + (f.tec.length > 1 ? `<span class="segmento" role="group" aria-label="Como combinar as tecnologias">${[[false, "Qualquer uma"], [true, "Todas"]].map(([v, nome]) =>
        `<button type="button" class="${f.todas === v ? "ativo" : ""}" data-fx="todas" data-v="${v}" data-foco="fx-todas-${v}" aria-pressed="${f.todas === v}">${nome}</button>`).join("")}</span>` : "")
      + `</div>`);
  }
  if (comModelo) {
    const base = itens.filter((v) => fxTec(f, v) && fxKm(f, v));
    linhas.push(`<div class="filtro-quadro"><span class="rotulo">Modelo</span>${MODELOS_FX.map(([m, nome]) =>
      chip("modelo", m, nome, f.modelos.includes(m), base.filter((v) => (v.modelo || "") === m).length)).join("")}</div>`);
  }
  const base = itens.filter((v) => fxTec(f, v) && fxModelo(f, v));
  const semCidade = base.filter((v) => v.modelo !== "remoto" && v.distancia_km == null).length;
  linhas.push(`<div class="filtro-quadro"><span class="rotulo">Distância</span>${chip("km", 0, "Qualquer", !f.km, base.length)}${DISTANCIAS.map((km) =>
    chip("km", km, `Até ${km} km`, f.km === km, base.filter((v) => fxKm(f, v, km)).length)).join("")}`
    + `<span class="fx-nota">em linha reta de ${esc(nomeCasa())}; remotas sempre aparecem${f.km && semCidade ? `; ${semCidade} sem cidade no anúncio ficam de fora` : ""}</span></div>`);
  const ligado = fxLigado(tela);
  if (ligado || aviso) linhas.push(`<div class="fx-pe">${aviso ? `<span class="fx-aviso" role="status"><span class="pulso" aria-hidden="true"></span>${esc(aviso)}</span>` : ""}${ligado ? `<button type="button" class="link" data-fx="limpar">Limpar estes filtros</button>` : ""}</div>`);
  alvo.innerHTML = linhas.join("");
  alvo.onclick = (e) => {
    const b = e.target.closest("[data-fx]");
    if (!b) return;
    const v = b.dataset.v;
    if (b.dataset.fx === "tec") f.tec = f.tec.includes(v) ? f.tec.filter((t) => t !== v) : [...f.tec, v];
    else if (b.dataset.fx === "modelo") f.modelos = f.modelos.includes(v) ? f.modelos.filter((m) => m !== v) : [...f.modelos, v];
    else if (b.dataset.fx === "km") f.km = Number(v);
    else if (b.dataset.fx === "todas") f.todas = v === "true";
    else if (b.dataset.fx === "mais") { estado.fxMais[tela] = !aberto; return manterFoco(alvo, aoMudar); }
    else if (b.dataset.fx === "limpar") Object.assign(f, fxVazio());
    localStorage.setItem(`fx-${tela}`, JSON.stringify(f));
    manterFoco(alvo, aoMudar);
  };
}

estado.filtroQuadro = localStorage.getItem("filtroQuadro") || "todas";
estado.etapaQuadro = localStorage.getItem("etapaQuadro") || "andamento";
if (!FILTROS_QUADRO.some(([k]) => k === estado.filtroQuadro)) estado.filtroQuadro = "todas";
if (!ETAPAS_QUADRO.some(([k]) => k === estado.etapaQuadro)) estado.etapaQuadro = "andamento";

const nomeEtapa = (chave) => ETAPAS_QUADRO.find(([k]) => k === chave)[1];
const naEtapa = (v, chave) => chave === "andamento" ? ANDAMENTO.includes(v.status) : v.status === chave;
const chipEtapa = (k) => `<span class="etapa-vaga ${k}">${icone(k === "andamento" ? "quadro" : k)}</span>`;

abasTeclado($("#etapas"), (b) => {
  estado.etapaQuadro = b.dataset.status;
  localStorage.setItem("etapaQuadro", estado.etapaQuadro);
  desenharKanban();
});

function desenharEtapas(filtradas) {
  const lista = $("#etapas");
  if (!lista.children.length) {
    for (const [k, nome] of ETAPAS_QUADRO) {
      const b = document.createElement("button");
      b.id = "etapa-" + k;
      b.dataset.status = k;
      b.setAttribute("role", "tab");
      b.setAttribute("aria-controls", "kanban");
      b.innerHTML = `${chipEtapa(k)}${nome}<span class="n"></span>`;
      if (k !== "andamento") aceitarVaga(b, k);
      lista.append(b);
    }
  }
  for (const b of lista.children) $(".n", b).textContent = filtradas.filter((v) => naEtapa(v, b.dataset.status)).length;
  const ativa = $("#etapa-" + estado.etapaQuadro);
  selecionarAba(lista, ativa);
  $("#kanban").setAttribute("aria-labelledby", ativa.id);
}

function limparFiltros() {
  estado.filtroQuadro = "todas";
  localStorage.setItem("filtroQuadro", "todas");
  Object.assign(estado.fx.quadro, fxVazio());
  localStorage.setItem("fx-quadro", JSON.stringify(estado.fx.quadro));
  escolherPerfilQuadro("todos");
  $("#etapas .ativa").focus();
}
$("#limpar-filtros").onclick = limparFiltros;

function filtro(tipo, id, nome, n, ativo) {
  const dica = id === "perto" ? `No seu estado${estado.app?.uf ? ` (${estado.app.uf})` : ""}, presencial ou híbrida` : "";
  return `<button class="filtro${ativo ? " ativo" : ""}" data-${tipo}="${esc(id)}" data-foco="${tipo}-${esc(id)}"
    aria-pressed="${ativo}" ${dica ? `title="${dica}"` : ""}>${esc(nome)}${dica ? `<span class="sr">${dica}</span>` : ""}<span class="n">${n}</span></button>`;
}

function desenharFiltros(vagas, testeModelo) {
  const porModelo = vagas.filter(testeModelo);
  const perfis = [["todos", "Todos", porModelo.length], ...estado.perfis.map((p) =>
    [String(p.id), p.nome, porModelo.filter((v) => v.perfil_id === p.id).length])];
  const sem = porModelo.filter((v) => !v.perfil_id).length;
  if (sem || estado.perfilQuadro === "sem") perfis.push(["sem", "Sem perfil", sem]);
  const perfil = $("#filtro-perfil");
  perfil.innerHTML = `<span class="rotulo">Perfil</span>` + perfis.map(([id, nome, n]) =>
    filtro("perfil", id, nome, n, id === estado.perfilQuadro)).join("");
  perfil.querySelectorAll("button").forEach((b) => b.onclick = () => escolherPerfilQuadro(b.dataset.perfil));

  const porPerfil = vagas.filter(testePerfil);
  const modelo = $("#filtro-quadro");
  modelo.innerHTML = `<span class="rotulo">Modelo</span>` + FILTROS_QUADRO.map(([id, nome, teste]) =>
    filtro("filtro", id, nome, porPerfil.filter(teste).length, id === estado.filtroQuadro)).join("");
  modelo.querySelectorAll("button").forEach((b) => b.onclick = () => {
    estado.filtroQuadro = b.dataset.filtro;
    localStorage.setItem("filtroQuadro", estado.filtroQuadro);
    desenharKanban();
  });
}

function desenharKanban() {
  const etapa = estado.etapaQuadro;
  const teste = FILTROS_QUADRO.find(([id]) => id === estado.filtroQuadro)[2];
  const filtradas = estado.vagas.filter((v) => teste(v) && testePerfil(v) && passaFx("quadro", v));
  const visiveis = filtradas.filter((v) => naEtapa(v, etapa));
  const comFiltro = estado.filtroQuadro !== "todas" || estado.perfilQuadro !== "todos" || fxLigado("quadro");
  desenharEtapas(filtradas);
  manterFoco($(".filtros"), () => {
    desenharFiltros(estado.vagas.filter((v) => naEtapa(v, etapa) && passaFx("quadro", v)), teste);
    $("#limpar-filtros").hidden = !comFiltro || !visiveis.length || visiveis.length >= 10;
  });
  desenharFx($("#fx-quadro"), "quadro", estado.vagas.filter((v) => naEtapa(v, etapa) && teste(v) && testePerfil(v)),
    desenharKanban, { comModelo: false });

  const quadro = $("#kanban");
  const buscar = { rotulo: "Buscar vagas", fn: () => irPara("buscar") };
  manterFoco(quadro, () => {
    quadro.replaceChildren();
    if (!estado.vagas.length) {
      quadro.append(vazio({ icone: "quadro", titulo: "Seu quadro está vazio",
        texto: "Salve uma vaga do LinkedIn para começar. O Radar mostra quanto ela combina com o seu perfil.", acao: buscar }));
      return;
    }
    const semResultados = !visiveis.length && comFiltro;
    const semFiltro = { icone: "busca", titulo: "Nenhuma vaga com estes filtros.",
      acao: { rotulo: "Limpar filtros", fn: limparFiltros } };
    if (etapa === "andamento" && !visiveis.length) {
      quadro.append(vazio(semResultados ? semFiltro : { icone: "quadro", titulo: "Nenhuma vaga em andamento.", acao: buscar }));
      return;
    }
    for (const chave of etapa === "andamento" ? ANDAMENTO : [etapa]) {
      const vagas = visiveis.filter((v) => v.status === chave);
      if (!vagas.length && etapa === "andamento") continue;
      if (chave === "salva") vagas.sort(porAderencia);
      if (chave === "entrevista") vagas.sort((a, b) =>
        (a.proxima_entrevista || "9999").localeCompare(b.proxima_entrevista || "9999"));
      const [dica, mensagem] = DICAS_ETAPA[chave];
      const grupo = document.createElement("section");
      grupo.dataset.status = chave;
      grupo.innerHTML = `<header><h3 tabindex="-1">${chipEtapa(chave)}${nomeEtapa(chave)}<span class="n">${vagas.length}</span></h3>
        <span class="sub">${dica}</span></header>`;
      aceitarVaga(grupo, chave);
      if (vagas.length) {
        const lista = document.createElement("ul");
        vagas.forEach((v, i) => lista.append(cartao(v, chave === "entrevista" && i === 0)));
        grupo.append(lista);
      } else {
        grupo.append(vazio(semResultados ? semFiltro : { icone: chave, titulo: mensagem, acao: chave === "salva" && buscar }));
      }
      quadro.append(grupo);
    }
  });
}

function aceitarVaga(alvo, chave) {
  alvo.addEventListener("dragover", (e) => {
    if (!$(".vaga.arrastando")) return;
    e.preventDefault();
    alvo.classList.add("alvo");
  });
  alvo.addEventListener("dragleave", (e) => {
    if (!alvo.contains(e.relatedTarget)) alvo.classList.remove("alvo");
  });
  alvo.addEventListener("drop", (e) => {
    e.preventDefault();
    alvo.classList.remove("alvo");
    const id = Number(e.dataTransfer.getData("text/plain"));
    const v = estado.vagas.find((x) => x.id === id);
    if (v && $(".vaga.arrastando")) moverVaga(v, chave);
  });
}

async function moverVaga(v, chave) {
  v = estado.vagas.find((x) => x.id === v.id) || v;
  const anterior = v.status;
  if (anterior === chave) return false;
  const mover = () => api(`/api/vagas/${v.id}`, { method: "PATCH", body: { status: chave } });
  if (chave === "excluida" && v.proxima_entrevista) {
    const confirmou = await dialogo(`<h3>Excluir esta vaga?</h3><p>Ela tem entrevista marcada em ${esc(dataHora(v.proxima_entrevista))}. A entrevista sai do calendário e volta se você tirar a vaga de Excluídas.</p>`,
      mover, "Excluir", { perigo: true, ocupado: "Excluindo…" });
    if (!confirmou) return false;
  } else if (!await tentar(mover)) return false;

  v.status = chave;
  if (estado.vaga?.id === v.id) estado.vaga.status = chave;
  if (!await carregar() && estado.vaga?.id === v.id) desenharTopoVaga();
  avisar(`Vaga movida para ${nomeEtapa(chave)}.`, false, { rotulo: "Desfazer", fn: () => moverVaga(v, anterior) });
  return true;
}

function abrirMenuMover(botao, v) {
  const menu = $("#menu-mover");
  menu.innerHTML = `<h3 id="mover-titulo">Mover para</h3>` + COLUNAS.map(([k, nome]) =>
    `<button data-status="${k}" ${v.status === k ? 'aria-current="true" disabled' : ""}>
      ${chipEtapa(k)}${nome}${v.status === k ? icone("check") : ""}</button>`).join("");
  const itens = [...menu.querySelectorAll("button:enabled")];
  const fechar = () => { menu.hidePopover(); botao.focus(); };
  itens.forEach((b) => b.onclick = () => { fechar(); moverVaga(v, b.dataset.status); });
  menu.onkeydown = (e) => {
    if (e.key === "Escape" || e.key === "Tab") {
      e.preventDefault();
      fechar();
      return;
    }
    const i = itens.indexOf(e.target), n = itens.length;
    const pos = { ArrowUp: (i + n - 1) % n, ArrowDown: (i + 1) % n, Home: 0, End: n - 1 };
    if (itens[pos[e.key]]) {
      e.preventDefault();
      itens[pos[e.key]].focus();
    }
  };
  menu.showPopover();
  const r = botao.getBoundingClientRect();
  const x = r.left + menu.offsetWidth > innerWidth - 8 ? r.right - menu.offsetWidth : r.left;
  const y = r.bottom + menu.offsetHeight > innerHeight - 8 ? r.top - menu.offsetHeight : r.bottom;
  menu.style.left = Math.max(8, x) + "px";
  menu.style.top = Math.max(8, y) + "px";
  itens[0].focus();
}

function proximaAcao(v, abrir = (aba) => abrirVaga(v.id, aba)) {
  switch (v.status) {
    case "salva": return v.tem_curriculo
      ? ["Já me candidatei", () => moverVaga(v, "aplicada")]
      : ["Gerar currículo", () => abrir("curriculo")];
    case "aplicada": return ["Marcar entrevista", () => novaEntrevista(v.id)];
    case "entrevista": return v.proxima_entrevista
      ? ["Preparar", () => abrir("preparo"), dataHora(v.proxima_entrevista, true)]
      : ["Marcar entrevista", () => novaEntrevista(v.id)];
    case "oferta": return ["Abrir oferta", () => abrir("vaga")];
    case "encerrada": return ["Ver anotações", () => abrir("vaga")];
    case "excluida": return ["Voltar para Salvas", () => moverVaga(v, "salva")];
  }
}

function cartao(v, primeiraData) {
  const el = document.createElement("li");
  el.className = "vaga";
  el.draggable = true;
  el.dataset.vaga = v.id;
  const id = esc(v.id), titulo = esc(v.titulo), perfil = nomePerfil(v.perfil_id);
  const [rotulo, acao, data] = proximaAcao(v);
  const marca = (tem, nome, texto) => tem
    ? `<span title="${texto}">${icone(nome)}<span class="sr">${texto}</span></span>` : "<span></span>";
  const dias = v.modelo === "híbrido"
    ? ` · ${v.dias_presencial ? esc(v.dias_presencial) + (v.dias_presencial === 1 ? " dia" : " dias") : "Dias não informados"}` : "";
  // Selos que ajudam a decidir: o que o LinkedIn disse e as tecnologias que você está filtrando.
  const tecs = estado.fx.quadro.tec.filter((t) => temTec(v, t));
  const selos = [...selosLinkedinQuadro(v.sinais), ...tecs.map((t) => `<span class="selo tec achada">${esc(t)}</span>`)];
  el.innerHTML = `
    <div class="ader">${v.aderencia == null ? '<span class="sem-dado">Sem dado</span>' :
      `<span class="${v.aderencia >= 75 ? "marca" : ""}">${esc(v.aderencia)}%</span>`}<span class="sr"> de aderência</span></div>
    <div class="dados-vaga">
      <div class="cargo">
        <button class="titulo" data-foco="vaga-${id}" title="${titulo}">${titulo}</button>
        <div class="sub">${esc(v.empresa)}</div>
        ${selos.length ? `<div class="selos">${selos.join("")}</div>` : ""}
      </div>
      <div class="modelo-local"><div>${tagModelo(v.modelo)}${dias}</div>
        <div class="sub" title="${esc(v.local)}">${localComKm(v)}</div></div>
    </div>
    <div class="perfil-vaga" title="${esc(perfil)}">${perfil.split(/\s+/).map((p) => `<span>${esc(p)}</span>`).join(" ")}</div>
    <div class="marcas">${marca(v.tem_curriculo, "curriculo", "Currículo gerado")}${marca(v.tem_pesquisa, "pesquisa", "Empresa pesquisada")}</div>
    <div class="acao">${data ? `<div class="sub"><span class="${primeiraData ? "marca" : ""}">${esc(data)}</span></div>` : ""}
      <button class="btn sec" data-foco="acao-${id}">${rotulo}</button></div>
    <button class="botao-icone mover" data-foco="mover-${id}" title="Mover para" aria-label="Mover ${titulo} para outra etapa">${icone("mover")}</button>
    ${v.status === "excluida" ? "" : `<button class="botao-icone tirar" data-foco="excluir-${id}" title="Mover para Excluídas" aria-label="Excluir vaga ${titulo}">${icone("excluida")}</button>`}`;
  el.addEventListener("dragstart", (e) => {
    e.dataTransfer.setData("text/plain", v.id);
    el.classList.add("arrastando");
  });
  el.addEventListener("dragend", () => {
    el.classList.remove("arrastando");
    document.querySelectorAll(".alvo").forEach((x) => x.classList.remove("alvo"));
  });
  const abrir = () => { $(".titulo", el).focus({ preventScroll: true }); abrirVaga(v.id, "vaga"); };
  el.onclick = abrir;
  el.querySelectorAll("button").forEach((b) => b.addEventListener("click", (e) => e.stopPropagation()));
  $(".titulo", el).onclick = abrir;
  $(".acao button", el).onclick = acao;
  $(".mover", el).onclick = (e) => abrirMenuMover(e.currentTarget, v);
  const excluir = $(".tirar", el);
  if (excluir) excluir.onclick = () => moverVaga(v, "excluida");
  return el;
}

$("#form-link").addEventListener("submit", async (e) => {
  e.preventDefault();
  const url = $("#link-vaga").value.trim();
  if (!url) return;
  await comBotao(e.submitter, "Buscando…", async () => {
    try {
      const v = await api("/api/vagas", { method: "POST", body: { url } });
      $("#link-vaga").value = "";
      await carregar();
      avisar(v.status === "excluida" ? "Você já tinha excluído esta vaga. Ela continua em Excluídas." : "Vaga adicionada ao quadro");
      abrirVaga(v.id);
    } catch (err) { avisar(err.message, true); }
  });
});

$("#btn-manual").addEventListener("click", async () => {
  let nova;
  const confirmou = await dialogo(`
    <h3>Vaga de fora do LinkedIn</h3>
    <label>Cargo<input name="titulo" required></label>
    <label>Empresa<input name="empresa" required></label>
    <label>Local<input name="local"></label>
    <label>Link da vaga<input name="url" type="url"></label>
    <label>Descrição (cole o texto da vaga)<textarea name="descricao" rows="8"></textarea></label>`,
    async (f) => {
      nova = await api("/api/vagas", { method: "POST", body: f });
      await carregar();
    });
  if (confirmou) abrirVaga(nova.id);
});

// ---------- busca ----------
let pedidoBusca = 0;
const resultados = $("#resultados"), maisResultados = $("#mais");
const enviarBusca = $('#form-busca [type="submit"]');
resultados.append(vazio({
  icone: "busca", titulo: "Busque vagas sem sair do Radar",
  texto: "Escolha uma busca salva ou escreva um cargo. O que você salvar entra no quadro com a aderência ao seu perfil.",
}));

$("#form-busca").addEventListener("submit", (e) => {
  e.preventDefault();
  estado.busca = Object.fromEntries(new FormData(e.currentTarget));
  estado.pagina = 0;
  estado.resultados = [];
  estado.contagemBusca = "";
  estado.rodadaBusca = (estado.rodadaBusca || 0) + 1; // para a leitura dos textos da busca anterior
  $("#fx-buscar").innerHTML = "";
  buscar(0);
});
maisResultados.onclick = () => buscar(estado.pagina + 1);
estado.resultados = [];

async function buscar(pagina) {
  const pedido = ++pedidoBusca;
  const params = new URLSearchParams({ ...estado.busca, pagina });
  const botao = pagina ? maisResultados : enviarBusca;
  botao.disabled = true;
  botao.textContent = "Buscando e lendo os anúncios…";
  maisResultados.classList.toggle("escondido", !pagina);
  if (!pagina) resultados.replaceChildren();
  $(".erro", resultados)?.remove();
  const parcial = document.createElement("div");
  parcial.innerHTML = `<p class="contagem" aria-live="polite"></p><div>${esqueleto(pagina ? 3 : 6, "linha-vaga")}</div>`;
  resultados.append(parcial);
  try {
    const { vagas, escondidas, escondidas_de_fora: deFora, aviso } = await api(`/api/buscar?${params}`);
    if (pedido !== pedidoBusca) return;
    const motivo = deFora ? (deFora === escondidas ? "de outro estado e sem dizer que são remotas" : "de outro estado sem ser remotas, ou de outra modalidade") : "por outra modalidade";
    const ja = new Set(estado.resultados.map((v) => v.linkedin_id));
    estado.resultados.push(...vagas.filter((v) => !ja.has(v.linkedin_id)));
    estado.escondidasBusca = (pagina ? estado.escondidasBusca || 0 : 0) + (escondidas || 0);
    estado.motivoBusca = motivo;
    estado.semResultado = !estado.resultados.length
      ? `Nenhuma vaga encontrada${escondidas ? ` (${escondidas} escondidas, ${motivo})` : ""}.` : "";
    estado.pagina = pagina;
    desenharResultados();
    if (aviso) avisar(aviso, true);
    else if (escondidas && vagas.length) avisar(`${escondidas} vaga(s) escondida(s), ${motivo}.`);
    maisResultados.classList.toggle("escondido", vagas.length + (escondidas || 0) < 5);
    lerTextosBusca();
  } catch (err) {
    if (pedido !== pedidoBusca) return;
    parcial.replaceWith(erroBloco(err.message, () => buscar(pagina)));
    maisResultados.classList.add("escondido");
  } finally {
    if (pedido === pedidoBusca) {
      enviarBusca.disabled = maisResultados.disabled = false;
      enviarBusca.textContent = "Buscar no LinkedIn";
      maisResultados.textContent = "Mais resultados";
    }
  }
}

// Junta as páginas já buscadas, aplica os filtros de tecnologia, modelo e distância e redesenha a lista.
// soBarra: só atualiza os filtros (as contagens mudam enquanto os textos são lidos).
function desenharResultados(soBarra = false) {
  const todas = estado.resultados;
  const faltam = todas.filter((v) => !v.texto_lido && !v.sem_texto).length;
  const aviso = faltam ? `Lendo o texto das vagas para achar tecnologias e modelo: ${todas.length - faltam} de ${todas.length}` : "";
  desenharFx($("#fx-buscar"), "buscar", todas, () => desenharResultados(), { aviso });
  if (soBarra === true) return;
  const visiveis = todas.filter((v) => passaFx("buscar", v));
  const contagem = document.createElement("p");
  contagem.className = "contagem";
  contagem.setAttribute("aria-live", "polite");
  const ocultas = estado.escondidasBusca;
  contagem.textContent = (fxLigado("buscar") ? `${visiveis.length} de ${todas.length} vagas passam nos filtros` : `${todas.length} ${todas.length === 1 ? "vaga" : "vagas"}`) +
    (ocultas ? ` · ${ocultas} ${ocultas === 1 ? "escondida" : "escondidas"} ${estado.motivoBusca}` : "");
  const itens = [contagem];
  if (estado.semResultado) itens.push(vazio({ icone: "busca", titulo: estado.semResultado, texto: "Tente outras palavras ou tire filtros." }));
  else if (!visiveis.length) itens.push(vazio({ icone: "busca", titulo: `Nenhuma das ${todas.length} vagas passa nestes filtros${faltam ? " (ainda lendo o texto de algumas)" : ""}.`,
    acao: { rotulo: "Limpar estes filtros", fn: () => { Object.assign(estado.fx.buscar, fxVazio()); localStorage.setItem("fx-buscar", JSON.stringify(estado.fx.buscar)); desenharResultados(); } } }));
  else itens.push(...visiveis.map(resultado));
  resultados.replaceChildren(...itens);
}

// Depois de mostrar a busca, lê o texto de cada vaga aos poucos (3 por vez, com o intervalo de sempre entre
// pedidos ao LinkedIn) para preencher tecnologias e modelo. Uma busca nova interrompe a leitura da anterior.
async function lerTextosBusca() {
  if (estado.lendoTextos) return;
  estado.lendoTextos = true;
  const rodada = estado.rodadaBusca;
  try {
    while (rodada === estado.rodadaBusca) {
      const lote = estado.resultados.filter((v) => !v.texto_lido && !v.sem_texto).slice(0, 3);
      if (!lote.length) break;
      let lidas;
      try { lidas = await api("/api/buscar/textos", { method: "POST", body: { vagas: lote.map(({ linkedin_id, titulo }) => ({ linkedin_id, titulo })) } }); }
      catch { lote.forEach((v) => { v.sem_texto = true; }); continue; }
      if (rodada !== estado.rodadaBusca) break;
      for (const v of lote) {
        const l = lidas.find((x) => x.linkedin_id === v.linkedin_id);
        if (l?.texto_lido) Object.assign(v, l);
        else v.sem_texto = true; // o LinkedIn não entregou o texto: fica só com o título
      }
      if (fxLigado("buscar")) desenharResultados();
      else { // sem filtro ligado: só troca os cartões lidos, sem mexer na rolagem
        desenharResultados(true);
        for (const v of lote) $(`#resultados [data-jid="${CSS.escape(v.linkedin_id)}"]`)?.replaceWith(resultado(v));
      }
    }
  } finally {
    estado.lendoTextos = false;
    if (rodada !== estado.rodadaBusca) lerTextosBusca();
    else desenharResultados(true);
  }
}

function resultado(v) {
  const el = document.createElement("article");
  el.className = "res" + (v.excluida ? " excluida" : "");
  el.dataset.jid = v.linkedin_id;
  const logo = /^https:\/\//i.test(v.logo) ? `<img src="${urlSegura(v.logo)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<div class="sem-logo"></div>`;
  const marcaSalva = `${icone("check")} No quadro`;
  el.innerHTML = `${logo}
    <div>
      <h3>${esc(v.titulo)}</h3>
      <div>${esc(v.empresa)}</div>
      <div class="sub situacao">${v.excluida ? "Você excluiu esta vaga" : v.salva_id ? marcaSalva : ""}</div>
    </div>
    <div class="meta">
      <div>${v.modelo || v.confirmar || v.texto_lido || estado.busca.modalidade ? tagModelo(v.modelo) : ""} ${"dias_presencial" in v ? tagDias(v) : ""}</div>
      ${localComKm(v)}
      ${(v.tecnologias || []).length ? `<div class="selos">${selosTec(v, "buscar")}</div>` : ""}
    </div>
    <div class="meta">${esc(v.publicada_texto || v.publicada_em)}<div>${esc(v.beneficio)}</div></div>
    <div class="acoes">
      <a class="btn sec" href="${urlSegura(v.url)}" target="_blank" rel="noopener">Ver no LinkedIn</a>
      <button class="btn">${v.salva_id ? "Abrir" : "Salvar no quadro"}</button>
    </div>`;
  $("button", el).addEventListener("click", async (e) => {
    if (v.salva_id) return abrirVaga(v.salva_id);
    const botao = e.currentTarget;
    await comBotao(botao, "Salvando…", async () => {
      try {
        const perfil_id = estado.perfilBusca ? Number(estado.perfilBusca) : null;
        const salva = await api("/api/vagas", { method: "POST", body: { linkedin_id: v.linkedin_id, titulo: v.titulo, empresa: v.empresa, local: v.local, perfil_id } });
        v.salva_id = salva.id;
        $(".situacao", el).innerHTML = marcaSalva;
        await carregar();
        avisar("Vaga salva no quadro" + (nomePerfil(salva.perfil_id) ? `, no perfil ${nomePerfil(salva.perfil_id)}` : ""));
      } catch (err) { avisar(err.message, true); }
    });
    if (v.salva_id) botao.textContent = "Abrir";
  });
  return el;
}

// ---------- calendário ----------
function mostrarMes(data, focar = false) {
  estado.mes = data;
  desenharCalendario();
  if (focar) $('.dia-marcar[tabindex="0"]').focus();
}

function mudarMes(d, passo) {
  const ano = d.getFullYear(), mes = d.getMonth() + passo;
  const ultimo = new Date(ano, mes + 1, 0).getDate();
  return new Date(ano, mes, Math.min(d.getDate(), ultimo));
}

$("#cal-ant").onclick = () => mostrarMes(mudarMes(estado.mes, -1));
$("#cal-prox").onclick = () => mostrarMes(mudarMes(estado.mes, 1));
$("#cal-hoje").onclick = () => mostrarMes(new Date());

function navegarDia(ev, d) {
  const dia = d.getDay();
  const passos = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7, Home: -dia, End: 6 - dia };
  let destino;
  if (Object.hasOwn(passos, ev.key)) {
    destino = new Date(d.getFullYear(), d.getMonth(), d.getDate() + passos[ev.key]);
  } else if (ev.key === "PageUp" || ev.key === "PageDown") {
    destino = mudarMes(d, ev.key === "PageUp" ? -1 : 1);
  } else return;
  ev.preventDefault();
  if (destino.getMonth() !== estado.mes.getMonth()) return mostrarMes(destino, true);
  $(`.dia-marcar[data-dia="${destino.getDate()}"]`).focus();
}

function eventoDia(e, hoje, proxima, classe = "", mais = 0) {
  const b = document.createElement("button");
  const inicio = new Date(e.inicio);
  const hora = inicio.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  const empresa = e.vaga_empresa || e.vaga_titulo;
  const descricao = [hora, e.vaga_empresa, e.etapa, e.vaga_titulo].filter(Boolean).join(" · ");
  b.className = "evento" + classe + (e === proxima ? " destaque" : inicio < hoje ? " passado" : "");
  b.title = b.ariaLabel = mais ? `+${mais} · Abrir ${descricao}` : descricao;
  if (mais) b.textContent = "+" + mais;
  else b.innerHTML = `<b>${esc(hora)}</b><span> ${esc(empresa)}</span>`;
  b.onclick = () => abrirVaga(e.vaga_id, "entrevistas");
  return b;
}

function desenharCalendario() {
  const ano = estado.mes.getFullYear(), mes = estado.mes.getMonth();
  const titulo = estado.mes.toLocaleDateString("pt-BR", { month: "long", year: "numeric" });
  $("#cal-titulo").textContent = titulo[0].toUpperCase() + titulo.slice(1);
  const grade = $("#cal-grade");
  grade.ariaLabel = `Dias de ${titulo}. Use as setas para mudar de dia.`;
  grade.replaceChildren();
  const inicio = 1 - new Date(ano, mes, 1).getDay();
  const hoje = new Date();
  const prox = entrevistasAtivas().filter((e) => new Date(e.inicio) >= hoje - 3600e3).slice(0, 8);
  const entrevistas = [...estado.entrevistas].sort((a, b) => new Date(a.inicio) - new Date(b.inicio));
  for (let i = 0; i < 42; i++) {
    const d = new Date(ano, mes, inicio + i);
    const fora = d.getMonth() !== mes;
    if (i === 35 && fora) break;
    const cel = document.createElement("div");
    const data = d.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" });
    cel.className = "dia" + (fora ? " fora" : "") + (mesmoDia(d, hoje) ? " hoje" : "");
    cel.innerHTML = `<button class="dia-marcar" aria-label="Marcar entrevista em ${esc(data)}">${icone("mais")}</button>
      <span class="num">${d.getDate()}</span>`;
    const marcar = $(".dia-marcar", cel);
    if (mesmoDia(d, hoje)) marcar.setAttribute("aria-current", "date");
    if (!fora) marcar.dataset.dia = d.getDate();
    marcar.tabIndex = mesmoDia(d, estado.mes) ? 0 : -1;
    marcar.onfocus = () => {
      $('.dia-marcar[tabindex="0"]', grade).tabIndex = -1;
      marcar.tabIndex = 0;
      if (!fora) estado.mes = d;
    };
    marcar.onkeydown = (ev) => navegarDia(ev, d);
    marcar.onclick = () => novaEntrevista(null, d);
    const eventos = entrevistas.filter((e) => mesmoDia(new Date(e.inicio), d));
    eventos.slice(0, 3).forEach((e, j) => cel.append(eventoDia(e, hoje, prox[0], j ? " amplo" : "")));
    if (eventos.length > 3) cel.append(eventoDia(eventos[3], hoje, prox[0], " amplo", eventos.length - 3));
    if (eventos.length > 1) cel.append(eventoDia(eventos[1], hoje, prox[0], " compacto", eventos.length - 1));
    grade.append(cel);
  }
  const lista = $("#proximas");
  lista.innerHTML = prox.length ? prox.map((e) => `
    <li><button>
      <span class="quando">${esc(dataHora(e.inicio))}</span>
      <strong>${esc(e.etapa)} · ${esc(e.vaga_empresa)}</strong>
      <span class="onde">${esc([e.vaga_titulo, e.local].filter(Boolean).join(" · "))}</span>
    </button></li>`).join("")
    : `<li class="sub">Nenhuma entrevista marcada. Escolha um dia no calendário para marcar.</li>`;
  lista.querySelectorAll("button").forEach((b, i) => b.onclick = () => abrirVaga(prox[i].vaga_id, "entrevistas"));
}

function novaEntrevista(vagaId, dia) {
  const base = dia ? new Date(dia.getFullYear(), dia.getMonth(), dia.getDate(), 10, 0) : new Date(Date.now() + 86400e3);
  if (!dia) base.setMinutes(0);
  const opcoesVaga = estado.vagas
    .filter((v) => !["encerrada", "excluida"].includes(v.status) || v.id === vagaId)
    .map((v) => `<option value="${esc(v.id)}" ${v.id === vagaId ? "selected" : ""}>${esc(v.titulo)} — ${esc(v.empresa || "")}</option>`).join("");
  if (!opcoesVaga) return avisar("Nenhuma vaga em andamento. Salve uma vaga antes de marcar entrevistas.", true);
  dialogo(`
    <h3>Marcar entrevista</h3>
    <label>Vaga<select name="vaga_id" required>${opcoesVaga}</select></label>
    <div class="grade2">
      <label>Etapa<select name="etapa">${ETAPAS.map((e) => `<option>${e}</option>`).join("")}</select></label>
      <label>Data e hora<input type="datetime-local" name="inicio" value="${isoLocal(base)}" required></label>
      <label>Duração (min)<input type="number" name="duracao_min" value="60" min="10" step="5"></label>
      <label>Local ou link<input name="local" placeholder="Meet, Teams, endereço…"></label>
    </div>
    <label>Com quem<input name="entrevistadores" placeholder="Nomes e cargos"></label>
    <label>Notas<textarea name="notas" rows="3"></textarea></label>`,
    async (f) => {
      f.vaga_id = Number(f.vaga_id);
      f.duracao_min = Number(f.duracao_min || 60);
      await api("/api/entrevistas", { method: "POST", body: f });
      await carregar();
      avisar("Entrevista marcada");
      if (estado.aberta === f.vaga_id) abrirVaga(f.vaga_id, "entrevistas");
    });
}

// ---------- diálogo genérico ----------
function dialogo(html, aoConfirmar, rotulo = "Salvar", { perigo = false, ocupado = "Salvando…" } = {}) {
  const d = $("#dialogo"), f = $("#dialogo-form");
  f.innerHTML = html + `<p class="erro" id="dialogo-erro" role="alert"></p>
    <div class="dialogo-acoes">
      <button type="button" class="btn sec">Cancelar</button>
      <button type="submit" class="btn${perigo ? " destruir" : ""}">${esc(rotulo)}</button>
    </div>`;
  $("h3", f).id = "dialogo-titulo";
  d.setAttribute("aria-labelledby", "dialogo-titulo");
  const cancelar = $('[type="button"]', f), confirmar = $('[type="submit"]', f);
  cancelar.onclick = () => d.close();
  d.oncancel = (e) => { if (confirmar.disabled) e.preventDefault(); };
  let confirmado = false;
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (confirmar.disabled) return;
    const dados = Object.fromEntries(new FormData(f));
    cancelar.disabled = true;
    $("#dialogo-erro").textContent = "";
    try {
      await comBotao(confirmar, ocupado, () => aoConfirmar(dados));
      confirmado = true;
      d.close();
    } catch (err) {
      $("#dialogo-erro").textContent = err.message;
      $("#dialogo-erro").scrollIntoView({ block: "center" });
    } finally { cancelar.disabled = false; }
  };
  d.showModal();
  return new Promise((resolve) => d.addEventListener("close", () => resolve(confirmado), { once: true }));
}

// ---------- gaveta da vaga ----------
let gatilho, vagaOrigem, timerLinkedin, pedidoVaga = 0;
const salvamentos = new Map();
const vagaDoQuadro = (id) => estado.vagas.find((x) => x.id === id);
const etapaVaga = $("#v-status");
etapaVaga.innerHTML = COLUNAS.map(([k, n]) => `<option value="${k}">${n}</option>`).join("");
etapaVaga.onchange = async () => {
  const v = vagaDoQuadro(estado.aberta) || estado.vaga;
  const chave = etapaVaga.value;
  etapaVaga.value = v.status;
  if (etapaVaga.ariaBusy === "true") return;
  etapaVaga.ariaBusy = "true";
  try { await moverVaga(v, chave); }
  finally { etapaVaga.ariaBusy = "false"; }
};

function desenharTopoVaga() {
  const v = estado.vaga, resumo = vagaDoQuadro(v.id) || v;
  v.status = resumo.status;
  $("#g-titulo").textContent = v.titulo;
  $("#g-sub").textContent = [v.empresa, v.local].filter(Boolean).join(" · ");
  $("#g-acoes").hidden = false;
  etapaVaga.value = v.status;
  const [rotulo, acao] = proximaAcao(resumo, (aba) => {
    if (aba !== estado.abaG) mostrarAba(aba);
    $("#g-corpo").scrollTop = 0;
    if (v.status === "encerrada") $("#v-notas")?.focus();
  });
  $("#g-acao").textContent = rotulo;
  $("#g-acao").onclick = acao;
  const ader = $("#g-aderencia");
  ader.hidden = resumo.aderencia == null;
  ader.textContent = ader.hidden ? "" : `${resumo.aderencia}% de aderência`;
  ader.classList.toggle("marca", resumo.aderencia >= 75);
  if ($("#v-acoes")) desenharAcoesVaga(v);
}

// A reabertura espera a gravação iniciada ao sair do campo.
async function salvarCampo(id, gravar) {
  const anterior = salvamentos.get(id);
  const pedido = anterior ? anterior.then(() => tentar(gravar)) : tentar(gravar);
  salvamentos.set(id, pedido);
  const salvo = await pedido;
  if (salvamentos.get(id) === pedido) salvamentos.delete(id);
  return salvo;
}

$("#g-fechar").addEventListener("click", fecharVaga);
$("#fundo").addEventListener("click", fecharVaga);
function tecladoGaveta(e) {
  if (estado.aberta == null || e.defaultPrevented || $("#dialogo").open || $("#menu-mover").matches(":popover-open")) return;
  if (e.key === "Escape") {
    e.preventDefault();
    fecharVaga();
  } else if (e.key === "Tab") {
    const gaveta = $("#gaveta");
    const controles = gaveta.querySelectorAll("button, a[href], input, select, textarea, summary, iframe, [tabindex]");
    const ultimo = [...controles].findLast((el) => el.tabIndex >= 0 && !el.disabled && el.getClientRects().length);
    const foco = document.activeElement;
    if (!gaveta.contains(foco) || (e.shiftKey ? foco === $("#g-fechar") : foco === ultimo)) {
      e.preventDefault();
      (e.shiftKey ? ultimo : $("#g-fechar")).focus();
    }
  }
}
document.addEventListener("keydown", tecladoGaveta);
abasTeclado($(".abas-g"), (b) => {
  if (b.dataset.g !== estado.abaG) mostrarAba(b.dataset.g);
});

function fecharVaga() {
  const id = estado.aberta;
  if ($("#gaveta").contains(document.activeElement)) document.activeElement.blur();
  clearTimeout(timerLinkedin);
  $("#casca").inert = false;
  $(".pular").inert = false;
  $("#gaveta").classList.add("escondido");
  $("#fundo").classList.add("escondido");
  estado.aberta = null;
  estado.vaga = null;
  $("#g-corpo").replaceChildren();
  const titulo = $(`[data-foco="vaga-${CSS.escape(String(vagaOrigem || id))}"]`);
  const origem = [gatilho, titulo].find((el) => el && el !== document.body && !el.disabled && el.getClientRects().length);
  (origem || $("#conteudo")).focus();
}

async function abrirVaga(id, aba = "vaga") {
  const pedido = ++pedidoVaga;
  if (estado.aberta == null) {
    gatilho = document.activeElement;
    vagaOrigem = gatilho.closest("[data-vaga]")?.dataset.vaga;
    $("#casca").inert = true;
    $(".pular").inert = true;
    $("#gaveta").classList.remove("escondido");
    $("#fundo").classList.remove("escondido");
    $("#g-fechar").focus();
  }
  if (estado.aberta !== id || !estado.vaga) {
    if ($("#g-corpo").contains(document.activeElement)) document.activeElement.blur();
    estado.vaga = null;
    $("#g-acoes").hidden = true;
    $("#g-titulo").textContent = vagaDoQuadro(id)?.titulo || "Vaga";
    $("#g-sub").textContent = "";
    $("#g-corpo").innerHTML = esqueleto(3, "linha-vaga");
    $("#g-corpo").scrollTop = 0;
  }
  estado.aberta = id;
  if (aba !== estado.abaG) $("#g-corpo").scrollTop = 0;
  mostrarGuia(aba);
  try {
    if (salvamentos.has(id)) await salvamentos.get(id);
    if (estado.aberta !== id || pedido !== pedidoVaga) return;
    const v = await api(`/api/vagas/${id}`);
    if (estado.aberta !== id || pedido !== pedidoVaga) return;
    estado.vaga = v;
    desenharTopoVaga();
    mostrarAba(estado.abaG);
  } catch {
    if (estado.aberta !== id || pedido !== pedidoVaga) return;
    $("#g-corpo").replaceChildren(erroBloco("Não foi possível abrir esta vaga.", () => abrirVaga(id, estado.abaG)));
  }
}

async function atualizarVaga(id, aba = "vaga") {
  const v = estado.vaga;
  if (estado.aberta !== id || !v) return;
  await tentar(async () => {
    const nova = await api(`/api/vagas/${id}`);
    if (estado.aberta !== id || estado.vaga !== v) return;
    // Uma resposta demorada não deve substituir o que se digita em outra aba.
    if (aba === "curriculo") {
      v.curriculo = nova.curriculo;
      v.pasta = nova.pasta;
    } else if (aba === "empresa") v.pesquisa = nova.pesquisa;
    else if (aba === "entrevistas") v.entrevistas = nova.entrevistas;
    else {
      for (const campo of ["titulo", "empresa", "local", "url", "nivel", "tipo", "candidatos", "descricao",
        "modelo", "modelo_manual", "modelo_texto", "dias_texto", "dias_manual", "dias_presencial"]) v[campo] = nova[campo];
    }
    desenharTopoVaga();
    if (estado.abaG === aba) mostrarAba(aba);
    else if (aba === "curriculo" && estado.abaG === "vaga") desenharCombinacoes(v);
  });
}

function mostrarGuia(nome) {
  clearTimeout(timerLinkedin);
  estado.abaG = nome;
  selecionarAba($(".abas-g"), $("#guia-" + nome));
  $("#g-corpo").setAttribute("aria-labelledby", "guia-" + nome);
}

function mostrarAba(nome) {
  const corpo = $("#g-corpo");
  const foco = document.activeElement;
  const dentro = foco !== corpo && corpo.contains(foco);
  if (dentro) foco.blur();
  if (nome !== estado.abaG) corpo.scrollTop = 0;
  mostrarGuia(nome);
  if (!estado.vaga) return;
  ({ vaga: abaVaga, curriculo: abaCurriculo, empresa: abaEmpresa, entrevistas: abaEntrevistas, preparo: abaPreparo })[nome]();
  if (dentro) {
    const novo = foco.id && document.getElementById(foco.id);
    (novo || $("#guia-" + nome)).focus({ preventScroll: true });
  }
}

// ---------- termos da vaga ----------
const LETRA = "[\\p{L}\\p{N}_]";
const BORDA = `(?:(?<=${LETRA})(?!${LETRA})|(?<!${LETRA})(?=${LETRA}))`;
const compilar = (p) => new RegExp(p.replaceAll("\\b", BORDA).replaceAll("\\w", LETRA), "giu");
const padroes = new Map(Object.entries(TERMOS_PADROES).map(([termo, lista]) => [termo, lista.map(compilar)]));

function padroesDoTermo(termo) {
  if (padroes.has(termo)) return padroes.get(termo);
  const literal = termo.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return [new RegExp(`(?<!${LETRA})${literal}(?!${LETRA})`, "giu")];
}

function nomeDoTermo(grafia) {
  let nome = grafia, tamanho = 0;
  for (const [termo, lista] of padroes) {
    for (const re of lista) {
      const achado = grafia.matchAll(re).next().value;
      if (achado && achado[0].length > tamanho) {
        nome = termo;
        tamanho = achado[0].length;
      }
    }
  }
  return nome;
}

function evidenciasDaVaga(v) {
  const mapa = new Map();
  for (const linha of (v.curriculo?.analise || "").split("\n")) {
    const celulas = linha.trim().match(/^\|\s*([^|]+?)\s*\|\s*(Sim|Não)\s*\|\s*(.*?)\s*\|$/i);
    if (!celulas) continue;
    const [, grafia, resposta, evidencia] = celulas;
    mapa.set(nomeDoTermo(grafia), { tenho: /^sim$/i.test(resposta), evidencia });
  }
  for (const [termo, dados] of estado.habTermos || []) mapa.set(termo, dados);
  return mapa;
}

let pedidoTermos;
async function carregarTermos() {
  if (estado.habTermos) return;
  if (pedidoTermos) return pedidoTermos;
  pedidoTermos = api("/api/habilidades").then((h) => {
    const ranking = h.amostra.ranking.length ? h.amostra.ranking : h.quadro.ranking;
    estado.habTermos = new Map(ranking.map(({ termo, tenho, evidencia }) => [termo, { tenho, evidencia }]));
    estado.coletando = h.coleta.rodando;
  }).catch((e) => {
    if (e.status === 400) estado.habTermos = new Map();
    else avisar(e.message, true);
  }).finally(() => { pedidoTermos = null; });
  return pedidoTermos;
}

function marcarTermos(texto, provados) {
  const trechos = [];
  for (const termo of provados) {
    for (const re of padroesDoTermo(termo)) {
      for (const m of texto.matchAll(re)) trechos.push([m.index, m.index + m[0].length]);
    }
  }
  trechos.sort(([a, fimA], [b, fimB]) => a - b || fimB - fimA);
  let html = "", pos = 0;
  for (const [inicio, fim] of trechos) {
    if (inicio < pos) continue;
    html += esc(texto.slice(pos, inicio)) + `<mark class="marca">${esc(texto.slice(inicio, fim))}</mark>`;
    pos = fim;
  }
  return html + esc(texto.slice(pos));
}

async function desenharCombinacoes(v) {
  const alvo = $("#v-termos");
  if (!v.descricao?.trim()) {
    alvo.textContent = "Cole a descrição para ver o que combina com você.";
    return;
  }
  if (estado.coletando) estado.habTermos = null;
  if (!estado.habTermos) {
    alvo.innerHTML = esqueleto(1, "linha-vaga");
    await carregarTermos();
    if (estado.aberta !== v.id || estado.abaG !== "vaga" || !alvo.isConnected) return;
  }
  const provados = new Set(), faltam = [], porEvidencia = new Map();
  for (const [termo, dados] of evidenciasDaVaga(v)) {
    if (!padroesDoTermo(termo).some((re) => v.descricao.search(re) >= 0)) continue;
    if (dados.tenho) {
      provados.add(termo);
      const prova = dados.evidencia || "";
      if (!porEvidencia.has(prova)) porEvidencia.set(prova, []);
      porEvidencia.get(prova).push(termo);
    } else faltam.push(termo);
  }
  $(".detalhe-vaga").classList.remove("varrer");
  $(".texto-vaga").innerHTML = marcarTermos(v.descricao, provados);
  if (!provados.size && !faltam.length) {
    alvo.innerHTML = `<p>Gere o currículo para conferir os termos desta vaga contra o seu perfil.</p>
      <button class="btn">Gerar currículo</button>`;
    $("button", alvo).onclick = () => mostrarAba("curriculo");
    return;
  }
  const provas = [...porEvidencia].map(([prova, termos]) => {
    const nomes = termos.map((t) => `<mark class="marca">${esc(t)}</mark>`).join(" ");
    return `<li>${nomes} <span class="sub">${esc(prova)}</span></li>`;
  });
  alvo.innerHTML = (provas.length ? `<ul>${provas.join("")}</ul>` : "") +
    (faltam.length ? `<h4>Sem prova no seu perfil</h4><p>${esc(faltam.slice(0, 8).join(", "))}</p>` : "");
  if (faltam.length > 8) {
    const mais = document.createElement("button");
    mais.className = "btn sec";
    mais.textContent = "Mostrar todos";
    mais.onclick = () => {
      const lista = $("p", alvo);
      lista.textContent = faltam.join(", ");
      lista.tabIndex = -1;
      lista.focus({ preventScroll: true });
      mais.remove();
    };
    alvo.append(mais);
  }
  if (!provados.size) return;
  const chave = `marcou-vaga-${v.id}`;
  if (!sessionStorage.getItem(chave)) {
    sessionStorage.setItem(chave, "1");
    $(".detalhe-vaga").classList.add("varrer");
  }
}

function desenharAcoesVaga(v) {
  const alvo = $("#v-acoes");
  const excluida = v.status === "excluida";
  if (alvo.dataset.excluida === String(excluida)) return;
  alvo.dataset.excluida = excluida;
  alvo.innerHTML = excluida
    ? `<button class="btn" id="v-voltar">${icone("restaurar")}Voltar para Salvas</button>
       <button class="btn perigo" id="v-apagar">Apagar de vez</button>`
    : `<button class="btn perigo" id="v-excluir">${icone("excluida")}Excluir vaga</button>`;
  $("#v-excluir")?.addEventListener("click", async () => {
    if (await moverVaga(v, "excluida") && estado.aberta === v.id) fecharVaga();
  });
  $("#v-voltar")?.addEventListener("click", async () => {
    if (await moverVaga(v, "salva") && estado.aberta === v.id) fecharVaga();
  });
  $("#v-apagar")?.addEventListener("click", async () => {
    const apagou = await dialogo(`<h3>Apagar esta vaga de vez?</h3><p>Apaga a vaga, as entrevistas marcadas e o histórico de currículos e pesquisas no app. Os arquivos na pasta carreira continuam lá.</p>`,
      () => api(`/api/vagas/${v.id}`, { method: "DELETE" }), "Apagar de vez", { perigo: true, ocupado: "Apagando…" });
    if (!apagou) return;
    if (estado.aberta === v.id) fecharVaga();
    await carregar();
  });
}

function abaVaga() {
  const v = estado.vaga;
  const fatos = [["Nível", v.nivel], ["Tipo", v.tipo], ["Candidatos", v.candidatos],
    ["Salva em", v.criado_em?.slice(0, 10).split("-").reverse().join("/")]];
  $("#g-corpo").innerHTML = `
    <div class="detalhe-vaga">
      <section class="combina">
        <h3>O que combina com você</h3>
        <div id="v-termos"></div>
      </section>
      <div class="ficha">
        <div>
          <label>Modelo de trabalho
            <select id="v-modelo" aria-describedby="v-ajuda">
              <option value="">Automático: ${esc(MODELOS[v.modelo_texto]?.[2] || "não informado")}</option>
              ${Object.entries(MODELOS).map(([k, [, , nome]]) => `<option value="${k}" ${v.modelo_manual && v.modelo === k ? "selected" : ""}>${nome}</option>`).join("")}
            </select>
          </label>
          <p class="sub" id="v-ajuda">Mude se o anúncio não diz ou diz errado.</p>
        </div>
        <label id="v-dias-rotulo" ${v.modelo === "híbrido" ? "" : "hidden"}>Dias presenciais
          <select id="v-dias">
            <option value="">Automático: ${esc(v.dias_texto || "não informado")}</option>
            ${[1, 2, 3, 4].map((n) => `<option value="${n}" ${v.dias_manual === n ? "selected" : ""}>${n} por semana</option>`).join("")}
          </select>
        </label>
        <label>Perfil
          <select id="v-perfil">
            <option value="">Sem perfil</option>
            ${estado.perfis.map((p) => `<option value="${esc(p.id)}" ${v.perfil_id === p.id ? "selected" : ""}>${esc(p.nome)}</option>`).join("")}
          </select>
        </label>
        <dl class="fatos">${fatos.map(([nome, valor]) => `<dt>${nome}</dt><dd>${esc(valor ?? "—") || "—"}</dd>`).join("")}</dl>
        <label>Anotações<textarea id="v-notas" rows="4" placeholder="Salário, contato do recrutador, como achou a vaga…">${esc(v.notas)}</textarea></label>
        ${v.url ? `<a class="btn sec" href="${urlSegura(v.url)}" target="_blank" rel="noopener">${icone("externo")}Abrir vaga original</a>` : ""}
        ${v.linkedin_id ? `<button class="btn sec" id="v-recarregar">${icone("recarregar")}Recarregar do LinkedIn</button>` : ""}
        <div id="v-acoes"></div>
      </div>
      <section class="descricao-vaga">
        <h3 id="v-desc-titulo">Descrição</h3>
        ${v.descricao?.trim() ? `<div class="texto-vaga">${esc(v.descricao)}</div>` :
          `<textarea id="v-desc" aria-labelledby="v-desc-titulo" rows="8"></textarea>
           <div class="acoes-linha"><button class="btn" id="v-salvar-desc">Salvar descrição</button></div>`}
      </section>
    </div>`;
  desenharAcoesVaga(v);
  desenharCombinacoes(v);
  for (const [id, campo, msg] of [
    ["v-dias", "dias_presencial", "Dias presenciais atualizados"],
    ["v-perfil", "perfil_id", "Perfil da vaga atualizado"],
    ["v-modelo", "modelo", "Modelo de trabalho atualizado"],
  ]) {
    const select = $("#" + id);
    let anterior = select.value;
    select.onchange = async () => {
      const valor = select.value;
      const salvo = await tentar(async () => {
        const nova = await api(`/api/vagas/${v.id}`, { method: "PATCH", body: { [campo]: valor } });
        for (const k of ["perfil_id", "modelo", "modelo_manual", "dias_manual", "dias_presencial", "dias_texto"]) v[k] = nova[k];
      });
      if (!salvo) { select.value = anterior; return; }
      anterior = valor;
      if (estado.vaga === v && estado.abaG === "vaga") {
        $("#v-dias-rotulo").hidden = v.modelo !== "híbrido";
        $("#v-dias").value = v.dias_manual || "";
        $("#v-dias option").textContent = `Automático: ${v.dias_texto || "não informado"}`;
      }
      await carregar();
      avisar(msg);
    };
  }
  $("#v-notas").addEventListener("change", async (e) => {
    const notas = v.notas = e.currentTarget.value;
    if (await salvarCampo(v.id, () => api(`/api/vagas/${v.id}`, { method: "PATCH", body: { notas } }))) avisar("Anotações salvas");
  });
  $("#v-recarregar")?.addEventListener("click", (e) => comBotao(e.currentTarget, "Atualizando…", async () => {
    try {
      await api(`/api/vagas/${v.id}/atualizar-linkedin`, { method: "POST" });
      await atualizarVaga(v.id);
      await carregar();
      avisar("Vaga atualizada");
    } catch (err) { avisar(err.message, true); }
  }));
  $("#v-salvar-desc")?.addEventListener("click", async () => {
    const descricao = $("#v-desc").value;
    if (!await tentar(() => api(`/api/vagas/${v.id}`, { method: "PATCH", body: { descricao } }))) return;
    await atualizarVaga(v.id);
    await carregar();
  });
}

function envolverTabelas() {
  for (const tabela of document.querySelectorAll("#g-corpo .md table")) {
    const caixa = document.createElement("div");
    caixa.className = "tabela-md";
    caixa.tabIndex = 0;
    tabela.before(caixa);
    caixa.append(tabela);
  }
}

const gerandoCV = new Set();

function estadoGeracao(v) {
  const botao = $("#cv-gerar");
  if (estado.aberta !== v.id || !botao) return;
  const ocupado = gerandoCV.has(v.id);
  botao.disabled = ocupado;
  botao.textContent = ocupado ? "Gerando…" : v.curriculo ? "Gerar de novo" : "Gerar currículo para esta vaga";
  $("#cv-espera").innerHTML = ocupado ? esqueleto(1, "folha-cv", "Gerando currículo…") : "";
  $("#cv-previa").hidden = ocupado;
  if ($("#cv-editar")) $("#cv-editar").disabled = ocupado;
}

function abaCurriculo() {
  const v = estado.vaga, cv = v.curriculo;
  const url = `/vagas/${esc(v.id)}/curriculo`;
  $("#g-corpo").innerHTML = `
    ${cv ? "" : `<h3>Currículo para esta vaga</h3>
      <p class="dica">O currículo sai só do seu perfil (<code>perfil/experiencias.md</code>): o perfil guarda todas as experiências e o app escolhe, pela descrição desta vaga, o que entra em até 2 páginas. Nunca acrescenta fatos. O que entrou e o que ficou de fora aparece na análise, no fim desta aba. Os arquivos ficam na pasta da vaga em <code>carreira/vagas</code>.</p>`}
    <div class="acoes-linha">
      ${cv ? `<a class="btn" href="${url}" target="_blank" rel="noopener">${icone("imprimir")}Abrir para imprimir</a>
             <a class="btn sec" href="${url}.pdf">${icone("baixar")}Baixar PDF</a>
             <button class="btn sec" id="cv-editar">${icone("editar")}Editar texto</button>` : ""}
      <button class="btn${cv ? " sec" : ""}" id="cv-gerar"></button>
      ${estado.app?.ia ? `<label class="usar-ia"><input type="checkbox" id="cv-ia" checked> Usar IA (${esc(estado.app.ia)})</label>` : ""}
    </div>
    ${cv ? `<p class="sub">Gerado por: ${esc(cv.gerado_por)} · ${esc(cv.criado_em.replace("T", " ").slice(0, 16))}${v.pasta ? " · Pasta: " + esc(v.pasta) : ""}</p>` : ""}
    <div id="cv-info"></div>
    <div id="cv-espera" role="status"></div>
    <div id="cv-previa">${cv ? `
      <iframe class="cv-frame" src="${url}?t=${Date.now()}" title="Prévia do currículo"></iframe>
      <section class="bloco"><h3>Análise da vaga e do perfil</h3><div class="md">${cv.analise_html}</div></section>` : ""}</div>`;
  estadoGeracao(v);
  envolverTabelas();
  const previa = $(".cv-frame");
  if (previa) previa.onload = () => previa.contentDocument?.addEventListener("keydown", tecladoGaveta);
  $("#cv-gerar").onclick = async () => {
    const usarIa = $("#cv-ia")?.checked || false;
    gerandoCV.add(v.id);
    estadoGeracao(v);
    try {
      const r = await api(`/api/vagas/${v.id}/curriculo?usar_ia=${usarIa}`, { method: "POST" });
      await atualizarVaga(v.id, "curriculo");
      await carregar();
      const partes = [];
      if (r.aderencia != null) partes.push(`<span class="medidor">Aderência estimada: ${esc(r.aderencia)}%</span>`);
      if (r.lacunas?.length) partes.push(`<div class="bloco"><h3>Termos da vaga sem evidência no seu perfil</h3><div class="chips">${r.lacunas.map((l) => `<span class="chip">${esc(l)}</span>`).join("")}</div><p class="dica">Ficaram fora do currículo. Se tiver experiência com algum, registre no perfil e gere de novo.</p></div>`);
      if (r.aviso) partes.push(`<p class="erro">${esc(r.aviso)}</p>`);
      if (!r.pdf) partes.push(`<p class="dica">PDF automático indisponível: use "Abrir para imprimir" e salve como PDF.</p>`);
      const info = $("#cv-info");
      if (estado.aberta === v.id && info) info.innerHTML = partes.join("");
      avisar("Currículo gerado");
    } catch (err) { avisar(err.message, true); }
    finally {
      gerandoCV.delete(v.id);
      if (estado.aberta === v.id && estado.vaga) estadoGeracao(estado.vaga);
    }
  };
  $("#cv-editar")?.addEventListener("click", async () => {
    const salvou = await dialogo(`<h3>Editar currículo (Markdown)</h3><textarea aria-label="Currículo em Markdown" name="markdown" rows="22">${esc(cv.markdown)}</textarea>`,
      (f) => api(`/api/vagas/${v.id}/curriculo`, { method: "PUT", body: f }));
    if (salvou) {
      await atualizarVaga(v.id, "curriculo");
      avisar("Currículo salvo");
    }
  });
}

function abaEmpresa() {
  const v = estado.vaga, p = v.pesquisa;
  const d = p?.dados || {};
  const li = d.linkedin || {};
  const listaLinks = (itens, vazio = "Nada encontrado.") => itens?.length
    ? `<ul class="links">${itens.slice(0, 10).map((r) => `<li><a href="${urlSegura(r.url)}" target="_blank" rel="noopener">${esc(r.titulo)}</a> <span class="site">${esc([r.data, r.site].filter(Boolean).join(" · "))}</span>${r.trecho ? `<div class="trecho">${esc(r.trecho)}</div>` : ""}</li>`).join("")}</ul>`
    : `<p class="vazio">${esc(vazio)}</p>`;
  $("#g-corpo").innerHTML = `
    ${p ? "" : `<h3>Conheça a empresa antes da conversa</h3>
      <p class="dica">Leva de 10 a 60 segundos: LinkedIn da empresa, posts, pessoas, Wikipédia e notícias.</p>`}
    <div class="acoes-linha"><button class="btn" id="p-pesquisar">${icone("pesquisa")}${p ? "Pesquisar de novo" : "Pesquisar empresa"}</button>
      <span class="carregando" id="p-carregando" role="status"></span></div>
    <div class="acoes-linha" id="li-status"><span class="sub">Verificando conexão com o LinkedIn…</span></div>
    ${p ? `
      <p class="sub">Pesquisa de ${esc(p.criado_em.replace("T", " ").slice(0, 16))} · resumo: ${esc(d.resumo_origem || "local")}${li.url ? ` · <a href="${urlSegura(li.url)}" target="_blank" rel="noopener">página no LinkedIn</a>` : ""}</p>
      ${d.erros?.length ? `<details class="erro"><summary>Algumas fontes falharam</summary><ul>${d.erros.map((erro) => `<li>${esc(erro)}</li>`).join("")}</ul></details>` : ""}
      <div class="bloco md">${p.resumo_html}</div>
      <div class="bloco"><h3>Posts recentes no LinkedIn (${(li.posts || []).length})</h3>
        ${li.posts?.length ? li.posts.slice(0, 10).map((x, i) => `
          <article class="post">
            <div class="quando">${esc((x.data || "").slice(0, 10))}${x.curtidas != null ? ` · ${esc(x.curtidas)} curtidas` : ""}${x.comentarios != null ? ` · ${esc(x.comentarios)} comentários` : ""} · <a href="${urlSegura(x.url)}" target="_blank" rel="noopener">abrir</a></div>
            <p id="post-${i}">${esc(x.texto)}</p>
            <button aria-controls="post-${i}" aria-expanded="false">Ler mais</button>
          </article>`).join("")
          : `<p class="vazio">O LinkedIn não mostrou posts públicos desta empresa.</p>`}
      </div>
      <div class="bloco"><h3>Pessoas da empresa no Brasil (${(d.funcionarios || []).length})</h3>
        ${pessoasPorGrupo(d.funcionarios || [])}
        ${d.linkedin_logado ? "" : `<p class="dica">Sem login, o LinkedIn mostra só algumas pessoas. Conecte o LinkedIn acima e pesquise de novo para ver quem é da mesma área, do recrutamento e da liderança técnica.</p>`}
        <p class="dica">Atalhos (abrem no seu navegador, com o seu login):</p>
        ${listaLinks(d.links_pessoas, "")}
      </div>
      ${d.wikipedia ? `<div class="bloco"><h3>Wikipédia</h3><p>${esc(d.wikipedia.texto)}</p><p class="sub"><a href="${urlSegura(d.wikipedia.url)}" target="_blank" rel="noopener">ler o verbete completo</a></p></div>` : ""}
      ${li.website ? `<div class="bloco"><h3>Site oficial</h3><p><a href="${urlSegura(li.website)}" target="_blank" rel="noopener">${esc(li.website)}</a></p></div>` : ""}
      <div class="bloco"><h3>Notícias recentes (Google Notícias)</h3>${listaLinks(d.noticias, "Nenhuma notícia encontrada.")}</div>
      <div class="bloco"><h3>Ambiente de trabalho e reputação</h3>
        ${d.avaliacoes_noticias?.length ? listaLinks(d.avaliacoes_noticias) : ""}
        <p class="dica">Avaliações de funcionários ficam atrás de login nesses sites. Atalhos prontos:</p>
        ${listaLinks(d.links_avaliacoes, "")}
      </div>` : ""}`;
  envolverTabelas();
  document.querySelectorAll(".post button").forEach((botao) => {
    botao.onclick = () => {
      const aberto = botao.closest(".post").classList.toggle("aberto");
      botao.setAttribute("aria-expanded", aberto);
      botao.textContent = aberto ? "Ler menos" : "Ler mais";
    };
  });
  $("#p-pesquisar").addEventListener("click", (e) => comBotao(e.currentTarget, "Pesquisando…", async () => {
    const espera = $("#p-carregando");
    espera.textContent = "Pesquisando a empresa…";
    try {
      await api(`/api/vagas/${v.id}/pesquisa`, { method: "POST" });
      await atualizarVaga(v.id, "empresa");
      await carregar();
      avisar("Pesquisa pronta");
    } catch (err) { avisar(err.message, true); }
    finally { espera.textContent = ""; }
  }));
  statusLinkedin();
}

function pessoasPorGrupo(lista) {
  if (!lista.length) return `<p class="vazio">Ninguém encontrado.</p>`;
  const grupos = new Map();
  for (const x of lista) {
    const g = x.grupo || "Página pública da empresa";
    if (!grupos.has(g)) grupos.set(g, []);
    grupos.get(g).push(x);
  }
  return [...grupos].map(([g, itens]) => `
    <h4 class="grupo">${esc(g)}${itens[0].busca ? ` <span class="site">busca: "${esc(itens[0].busca)}"</span>` : ""} (${itens.length})</h4>
    <ul class="pessoas">${itens.slice(0, 12).map((x) => `
      <li class="pessoa"><a href="${urlSegura(x.perfil)}" target="_blank" rel="noopener">${esc(x.nome)}</a>
        <div class="cargo">${esc(x.cargo || x.trecho || "")}</div>
        <div class="cargo">${esc(x.grau ? `conexão de ${x.grau}º grau` : x.fonte || "")}${x.confirmado_na_empresa === false ? " · vínculo não confirmado" : ""}</div>
      </li>`).join("")}</ul>`).join("");
}

async function statusLinkedin(esperar = false) {
  const alvo = $("#li-status");
  if (!alvo) return;
  let s;
  try { s = await api("/api/navegador/status"); } catch { alvo.innerHTML = ""; return; }
  if (!alvo.isConnected || estado.abaG !== "empresa" || !estado.aberta) return;
  clearTimeout(timerLinkedin);
  if (s.janela) {
    alvo.innerHTML = `<span class="dica">Janela do LinkedIn aberta: entre com sua conta nela. Ela fecha sozinha quando o login terminar.</span>`;
    timerLinkedin = setTimeout(() => statusLinkedin(true), 3000);
    return;
  }
  if (s.linkedin) {
    alvo.innerHTML = `<span class="ok">${icone("check")} LinkedIn conectado</span><span class="dica">A pesquisa também lê a aba Pessoas da empresa (só leitura).</span>`;
    if (esperar) avisar("LinkedIn conectado. Clique em Pesquisar de novo.");
    return;
  }
  alvo.innerHTML = `<button class="btn sec" id="li-conectar">Conectar LinkedIn</button>
    <span class="dica">Abre uma janela do navegador do app para você entrar uma vez; a sessão fica salva só neste computador.${s.erro ? ` Último erro: ${esc(s.erro)}` : ""}</span>`;
  $("#li-conectar").addEventListener("click", (e) => comBotao(e.currentTarget, "Abrindo…", async () => {
    try {
      await api("/api/navegador/login", { method: "POST" });
      if (alvo.isConnected) statusLinkedin(true);
    }
    catch (err) { avisar(err.message, true); }
  }));
}

function abaEntrevistas() {
  const v = estado.vaga;
  const proxima = vagaDoQuadro(v.id)?.proxima_entrevista;
  const seguinte = v.entrevistas.find((e) => proxima && Date.parse(e.inicio) === Date.parse(proxima));
  const entrevista = (e) => {
    const resultados = ["", "Aguardando retorno", "Avancei", "Não avancei"];
    if (e.resultado && !resultados.includes(e.resultado)) resultados.push(e.resultado);
    const local = /^https?:\/\//i.test(e.local)
      ? `<a href="${urlSegura(e.local)}" target="_blank" rel="noopener">${esc(e.local)}</a>` : esc(e.local);
    return `<section class="ent" data-id="${esc(e.id)}">
      <div class="ent-topo">
        <h3>${esc(e.etapa)}</h3>
        <span class="quando${e === seguinte ? " marca" : ""}">${esc(dataHora(e.inicio))} · ${esc(e.duracao_min)} min</span>
      </div>
      ${e.local ? `<div>${local}</div>` : ""}
      ${e.entrevistadores ? `<div class="sub">Com: ${esc(e.entrevistadores)}</div>` : ""}
      <label>Como foi
        <textarea rows="3" data-campo="notas" placeholder="Como foi, perguntas que fizeram, próximos passos…">${esc(e.notas)}</textarea>
      </label>
      <div class="acoes-linha">
        <label>Resultado
          <select data-campo="resultado">${resultados.map((r) => `<option ${r === (e.resultado || "") ? "selected" : ""} value="${esc(r)}">${esc(r) || "—"}</option>`).join("")}</select>
        </label>
        <button class="btn perigo" data-apagar>Remover</button>
      </div>
    </section>`;
  };
  $("#g-corpo").innerHTML = `
    ${v.entrevistas.length ? "" : "<h3>Nenhuma entrevista marcada para esta vaga.</h3>"}
    <div class="acoes-linha">
      <button class="btn" id="e-nova">${icone("mais")}Marcar entrevista</button>
      <a class="btn sec" href="/api/entrevistas.ics" download>${icone("baixar")}Exportar calendário (.ics)</a>
    </div>
    ${v.entrevistas.map(entrevista).join("")}`;
  $("#e-nova").onclick = () => novaEntrevista(v.id);
  document.querySelectorAll(".ent").forEach((el) => {
    const id = el.dataset.id;
    const item = v.entrevistas.find((e) => String(e.id) === id);
    el.querySelectorAll("[data-campo]").forEach((c) => c.addEventListener("change", async () => {
      const campo = c.dataset.campo, valor = c.value;
      item[campo] = valor;
      if (!await salvarCampo(v.id, () => api(`/api/entrevistas/${id}`, { method: "PATCH", body: { [campo]: valor } }))) return;
      const evento = estado.entrevistas.find((e) => String(e.id) === id);
      if (evento) evento[campo] = valor;
      desenharSemana();
      avisar("Salvo");
    }));
    $("[data-apagar]", el).onclick = async () => {
      const removeu = await dialogo(`<h3>Remover esta entrevista?</h3><p>Ela sai do calendário e as anotações dela são apagadas.</p>`,
        () => api(`/api/entrevistas/${id}`, { method: "DELETE" }), "Remover", { perigo: true, ocupado: "Removendo…" });
      if (!removeu) return;
      await carregar();
      await atualizarVaga(v.id, "entrevistas");
    };
  });
}

function roteiroPreparo(v) {
  const lacunas = [...(v.curriculo?.analise || "").matchAll(/^- \*\*(.+?)\*\* \(/gm)].map((m) => m[1]);
  return `# Preparação — ${v.empresa || ""} / ${v.titulo}

## Por que esta empresa e esta vaga (2-3 frases)
-

## Minha apresentação (1 minuto)
-

## Histórias no formato STAR (situação, tarefa, ação, resultado)
1. Projeto mais desafiador:
2. Conflito ou mudança de escopo:
3. Um erro e o que aprendi:

## Pontos fracos da vaga para mim (lacunas) e como vou abordar
${lacunas.length ? lacunas.map((l) => `- ${l}: `).join("\n") : "- (gere o currículo para listar as lacunas)"}

## Perguntas para fazer ao entrevistador
- Como o time mede sucesso nos primeiros 90 dias?
- Qual o maior desafio técnico do time hoje?
-

## Logística
- Pretensão salarial:
- Disponibilidade para começar:
`;
}

function abaPreparo() {
  const v = estado.vaga;
  $("#g-corpo").innerHTML = `
    <label class="roteiro" for="pr-texto">Seu roteiro</label>
    <p class="sub" id="pr-dica">Salva sozinho ao sair do campo.</p>
    <p class="ok" id="pr-salvo" role="status"></p>
    <button class="btn sec" id="pr-modelo">Começar com um roteiro modelo</button>
    <textarea id="pr-texto" aria-describedby="pr-dica" rows="18">${esc(v.preparacao)}</textarea>`;
  const texto = $("#pr-texto"), modelo = $("#pr-modelo"), aviso = $("#pr-salvo");
  const editar = () => {
    modelo.hidden = !!texto.value.trim();
    aviso.textContent = "";
  };
  const salvar = async () => {
    const preparacao = v.preparacao = texto.value;
    const salvo = await salvarCampo(v.id, () => api(`/api/vagas/${v.id}`, { method: "PATCH", body: { preparacao } }));
    if (salvo && texto.value === preparacao) {
      const hora = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
      aviso.textContent = `Salvo às ${hora}`;
    }
  };
  editar();
  texto.oninput = editar;
  texto.onchange = salvar;
  modelo.onclick = () => {
    texto.value = roteiroPreparo(v);
    editar();
    texto.focus();
    salvar();
  };
}

// ---------- Meu LinkedIn (conta logada, só leitura) ----------
const ICONE_ESTRELA = icone("estrela");
const ICONE_PESSOAS = icone("pessoas");
// [texto na lista, classe, texto curto no quadro ("" = não mostra no quadro)]
const SINAIS_LI = {
  melhor_candidato: ["Você está entre os melhores candidatos", "estrela", "Melhor candidato"],
  primeiros: ["Poucas candidaturas até agora", "ok", "Poucas candidaturas"],
  avaliando: ["Avaliando candidaturas", "", ""],
  simplificada: ["Candidatura simplificada", "", ""],
  candidatou: ["Você já se candidatou", "alerta", "Já se candidatou"],
  visto: ["Você já viu", "", ""],
  salva: ["Salva no LinkedIn", "", ""],
  promovida: ["Anúncio pago", "", ""],
};
function seloSinal(chave, curto, dica = "") {
  const [longo, classe, breve] = SINAIS_LI[chave] || [];
  const txt = curto ? breve : longo;
  if (!txt) return "";
  return `<span class="selo li ${classe}"${dica ? ` title="${esc(dica)}"` : ""}>${chave === "melhor_candidato" ? ICONE_ESTRELA : ""}${esc(txt)}</span>`;
}

// Selos no cartão do quadro: só os que ajudam a decidir.
function selosLinkedinQuadro(s) {
  if (!s) return [];
  const lido = s.lido_em ? ` (lido do seu LinkedIn em ${dataHora(s.lido_em, true)})` : "";
  const out = (s.sinais || []).map((k) => seloSinal(k, true, "Selo do LinkedIn" + lido)).filter(Boolean);
  if (s.rede) out.push(`<span class="selo li rede" title="${esc(s.rede + lido)}">${ICONE_PESSOAS}${esc(s.rede)}</span>`);
  if (s.salario) out.push(`<span class="selo li salario" title="Salário informado no LinkedIn${esc(lido)}">${esc(s.salario)}</span>`);
  return out;
}

const FILTROS_MLI = [
  ["para-voce", "Para você", (c) => c.regiao_ok && !c.ignorada],
  ["melhores", "Melhor candidato", (c) => c.regiao_ok && !c.ignorada && (c.sinais || []).includes("melhor_candidato")],
  ["rede", "Com conhecidos", (c) => c.regiao_ok && !c.ignorada && !!c.rede],
  ["novas", "Novas", (c) => c.regiao_ok && !c.ignorada && c.nova],
  ["perto", "Perto de você", (c) => c.regiao_ok && !c.ignorada && c.regiao === "casa" && c.modelo !== "remoto"],
  ["remotas", "Remotas", (c) => c.regiao_ok && !c.ignorada && c.modelo === "remoto"],
  ["fora-quadro", "Fora do quadro", (c) => c.regiao_ok && !c.ignorada && !c.no_quadro],
  ["fora", "Fora da sua região", (c) => !c.regiao_ok && !c.ignorada],
  ["ignoradas", "Ignoradas", (c) => c.ignorada],
];
estado.filtroMli = localStorage.getItem("filtroMli") || "para-voce";
estado.mli = null;
const NOTA_MINIMA = 60;
const melhoresParaQuadro = () => (estado.mli?.vagas || []).filter((c) => c.regiao_ok && !c.ignorada && !c.no_quadro && c.nota >= NOTA_MINIMA).slice(0, 10);

async function carregarMeuLinkedin() {
  if (!estado.mli) $("#mli-lista").innerHTML = esqueleto(4, "linha-vaga");
  try { estado.mli = await api("/api/linkedin-logado"); }
  catch (err) { $("#mli-lista").replaceChildren(erroBloco(`Não consegui carregar: ${err.message}`, carregarMeuLinkedin)); return; }
  desenharMeuLinkedin();
  if (estado.mli.estado.rodando) acompanharLeitura();
}

function desenharMeuLinkedin() {
  const d = estado.mli;
  if (!d) return;
  // ação principal: conectar, ler ou esperar
  const acao = $("#mli-acao");
  if (d.estado.rodando) {
    acao.innerHTML = `<button class="btn" disabled>Lendo seu LinkedIn…</button>`;
  } else if (!d.conectado) {
    acao.innerHTML = `<button class="btn" id="mli-conectar">Conectar LinkedIn</button><span class="sub">Abre uma janela do navegador do app para você entrar uma vez. A sessão fica só neste computador.</span>`;
    $("#mli-conectar").addEventListener("click", (e) => comBotao(e.currentTarget, "Abrindo…", async () => {
      try { await api("/api/navegador/login", { method: "POST" }); avisar("Entre com sua conta na janela que abriu. Depois volte aqui e clique em Ler meu LinkedIn."); esperarConexao(); }
      catch (err) { avisar(err.message, true); }
    }));
  } else if (!d.pode_ler) {
    acao.innerHTML = `<button class="btn" disabled title="Para proteger sua conta, no máximo uma leitura a cada ${esc(d.intervalo_min)} minutos">Ler de novo em ${esc(d.falta_min)} min</button><span class="sub">LinkedIn conectado</span>`;
    clearTimeout(estado.mliEspera);
    estado.mliEspera = setTimeout(() => { if ($("#tela-meuli").classList.contains("ativa")) carregarMeuLinkedin(); }, 60000);
  } else {
    acao.innerHTML = `<button class="btn" id="mli-ler">Ler meu LinkedIn agora</button><span class="sub">Leva uns 3 a 5 minutos</span>`;
    $("#mli-ler").addEventListener("click", (e) => comBotao(e.currentTarget, "Começando…", async () => {
      try { await api("/api/linkedin-logado/ler", { method: "POST" }); await carregarMeuLinkedin(); }
      catch (err) { avisar(err.message, true); }
    }));
  }
  // progresso ou erro da última tentativa
  const prog = $("#mli-progresso");
  if (d.estado.rodando) {
    prog.className = "mli-progresso";
    prog.innerHTML = `<span class="pulso" aria-hidden="true"></span>${esc(d.estado.mensagem || "lendo…")} <span class="sub">Pode usar o resto do app enquanto isso.</span>`;
  } else if (d.estado.erro) {
    prog.className = "mli-progresso ruim";
    prog.textContent = `A última leitura não terminou: ${d.estado.erro}`;
  } else {
    prog.className = "mli-progresso escondido";
  }
  // resumo da última leitura
  const r = d.resumo || {};
  const vagas = d.vagas;
  const novas = vagas.filter((c) => c.nova && c.regiao_ok).length;
  $("#mli-resumo").innerHTML = d.ultima_leitura
    ? `Última leitura: <strong>${esc(dataHora(d.ultima_leitura))}</strong> · ${vagas.length} vagas · <strong>${esc(r.melhor_candidato ?? 0)}</strong> com você entre os melhores candidatos · <strong>${esc(r.rede ?? 0)}</strong> com conhecidos na empresa${novas ? ` · <strong>${novas}</strong> novas desde a leitura anterior` : ""}${d.fora_regiao ? ` · ${esc(d.fora_regiao)} fora da sua região (escondidas)` : ""}`
    : "";
  // filtros
  manterFoco($("#mli-filtros"), () => {
    $("#mli-filtros").innerHTML = `<span class="rotulo">Mostrar</span>` + FILTROS_MLI.map(([id, nome, teste]) => {
      const n = vagas.filter((c) => teste(c) && passaFx("meuli", c)).length;
      if (!n && id !== "para-voce" && estado.filtroMli !== id) return "";
      return filtro("mli", id, nome, n, estado.filtroMli === id);
    }).join("");
  });
  $("#mli-filtros").querySelectorAll(".filtro").forEach((b) => b.onclick = () => {
    estado.filtroMli = b.dataset.mli;
    localStorage.setItem("filtroMli", estado.filtroMli);
    manterFoco($("#mli-filtros"), desenharMeuLinkedin);
  });
  const melhores = melhoresParaQuadro();
  const bm = $("#mli-melhores");
  bm.classList.toggle("escondido", !melhores.length);
  bm.textContent = `Pôr as ${melhores.length} melhores no quadro`;
  // lista
  const lista = $("#mli-lista");
  if (!d.ultima_leitura) {
    $("#fx-meuli").innerHTML = "";
    lista.replaceChildren(vazio({ icone: "meuli", titulo: "Nenhuma leitura ainda",
      texto: d.conectado ? "Clique em Ler meu LinkedIn agora. O app abre suas listas de vagas, lê devagar e traz tudo para cá com a nota de cada uma."
        : "Conecte o LinkedIn primeiro. Depois o app lê suas listas de vagas e traz tudo para cá." }));
    return;
  }
  const teste = (FILTROS_MLI.find(([id]) => id === estado.filtroMli) || FILTROS_MLI[0])[2];
  desenharFx($("#fx-meuli"), "meuli", vagas.filter(teste), desenharMeuLinkedin);
  const visiveis = vagas.filter((c) => teste(c) && passaFx("meuli", c));
  if (!visiveis.length) lista.replaceChildren(vazio({ icone: "busca", titulo: "Nenhuma vaga neste filtro." }));
  else lista.replaceChildren(...visiveis.map(linhaMeuLinkedin));
}

function linhaMeuLinkedin(c) {
  const el = document.createElement("article");
  el.className = "mli" + (c.ignorada ? " ignorada" : "");
  const faixa = c.nota >= 75 ? "alta" : c.nota >= 55 ? "media" : "baixa";
  const selos = [];
  if (c.nova) selos.push(`<span class="selo li nova">Nova</span>`);
  if (c.no_quadro) selos.push(`<span class="selo no-quadro">${icone("check")}No quadro</span>`);
  selos.push(tagModelo(c.modelo));
  if (c.modelo === "híbrido" && c.dias_presencial) selos.push(`<span class="tag-modelo hibrido">${esc(textoDias(c.dias_presencial))}</span>`);
  for (const k of c.sinais || []) selos.push(seloSinal(k, false));
  if (c.rede) selos.push(`<span class="selo li rede">${ICONE_PESSOAS}${esc(c.rede)}</span>`);
  if (c.salario) selos.push(`<span class="selo li salario">${esc(c.salario)}</span>`);
  if (c.aderencia != null) selos.push(`<span class="selo ader ${c.aderencia >= 75 ? "alta" : c.aderencia >= 50 ? "media" : ""}" title="Quanto dos requisitos da vaga aparece no seu perfil">${esc(c.aderencia)}% de aderência</span>`);
  if (c.ingles_avancado) selos.push(`<span class="selo li alerta">Pede inglês avançado</span>`);
  selos.push(selosTec(c, "meuli"));
  const meta = [esc(c.empresa || ""), c.local ? localComKm(c) : "", ...[c.publicada_texto, c.candidatos].map((x) => esc(x || ""))].filter(Boolean).join(" · ");
  const motivos = (c.motivos || []).map((m, i) => `<li><span class="pts ${i === 0 ? "" : m.pts > 0 ? "mais" : "menos"}">${i === 0 ? "" : m.pts > 0 ? "+" : ""}${esc(m.pts)}</span>${esc(m.txt)}</li>`).join("");
  el.innerHTML = `
    <div class="nota ${faixa}" title="Nota de 0 a 100: aderência ao seu perfil mais os sinais do LinkedIn"><strong>${esc(c.nota)}</strong><span>nota</span></div>
    <div class="mli-corpo">
      <h3>${esc(c.titulo)}</h3>
      <div class="meta">${meta}</div>
      <div class="selos">${selos.join("")}</div>
      <details class="motivos"><summary>Por que essa nota</summary><ul>${motivos}</ul>
        <p class="fontes">Apareceu em: ${esc((c.fontes || []).join(", "))}${c.texto_lido === false ? " · o texto completo não foi lido nesta leitura" : ""}</p></details>
    </div>
    <div class="acoes">
      ${c.no_quadro ? `<button class="btn sec" data-a="abrir">Abrir no quadro</button>` : `<button class="btn" data-a="quadro">Pôr no quadro</button>`}
      <a class="btn sec" href="${urlSegura(c.url)}" target="_blank" rel="noopener">${icone("externo")}Ver no LinkedIn</a>
      <button class="btn-texto" data-a="ignorar">${c.ignorada ? "Voltar para a lista" : "Ignorar"}</button>
    </div>`;
  el.querySelector('[data-a="abrir"]')?.addEventListener("click", () => abrirVaga(c.no_quadro.id));
  el.querySelector('[data-a="quadro"]')?.addEventListener("click", (e) => comBotao(e.currentTarget, "Pondo…", async () => {
    try {
      const v = await api(`/api/linkedin-logado/${encodeURIComponent(c.linkedin_id)}/adicionar`, { method: "POST", body: {} });
      c.no_quadro = { id: v.id, status: v.status };
      await carregar();
      avisar(v.status === "excluida" ? "Você já tinha excluído esta vaga. Ela continua em Excluídas." : "Vaga na etapa Salvas, com os selos do LinkedIn" + (nomePerfil(v.perfil_id) ? `, no perfil ${nomePerfil(v.perfil_id)}` : ""));
      desenharMeuLinkedin();
    } catch (err) { avisar(err.message, true); }
  }));
  el.querySelector('[data-a="ignorar"]').addEventListener("click", async () => {
    try {
      await api(`/api/linkedin-logado/${encodeURIComponent(c.linkedin_id)}/ignorar`, { method: "POST", body: { valor: !c.ignorada } });
      c.ignorada = !c.ignorada;
      desenharMeuLinkedin();
      if (c.ignorada) avisar("Vaga ignorada. Ela fica no filtro Ignoradas.");
    } catch (err) { avisar(err.message, true); }
  });
  return el;
}

function acompanharLeitura() {
  clearTimeout(estado.mliTimer);
  estado.mliTimer = setTimeout(async () => {
    let d;
    try { d = await api("/api/linkedin-logado"); } catch { return acompanharLeitura(); }
    const terminou = !d.estado.rodando;
    estado.mli = d;
    if ($("#tela-meuli").classList.contains("ativa")) desenharMeuLinkedin();
    if (!terminou) return acompanharLeitura();
    if (d.estado.erro) avisar(`A leitura não terminou: ${d.estado.erro}`, true);
    else { avisar(d.estado.mensagem || "Leitura pronta"); await carregar(); }
  }, 3000);
}

function esperarConexao(vezes = 0) {
  clearTimeout(estado.mliConexao);
  if (vezes > 100) return;
  estado.mliConexao = setTimeout(async () => {
    try {
      const s = await api("/api/navegador/status");
      if (s.linkedin && !s.janela) { avisar("LinkedIn conectado. Já pode ler suas vagas."); return carregarMeuLinkedin(); }
    } catch { /* tenta de novo */ }
    esperarConexao(vezes + 1);
  }, 3000);
}

$("#mli-melhores").addEventListener("click", () => {
  const melhores = melhoresParaQuadro();
  if (!melhores.length) return;
  dialogo(`<h3>Pôr ${melhores.length} vagas no quadro?</h3>
    <p class="dica">As de nota ${NOTA_MINIMA} ou mais, na sua região, que ainda não estão no quadro. Elas entram em Salvas, com os selos do LinkedIn. Nada é enviado ao LinkedIn.</p>
    <ul class="mli-escolhidas">${melhores.map((c) => `<li><strong>${esc(c.nota)}</strong> ${esc(c.titulo)} <span class="sub">${esc(c.empresa)}</span></li>`).join("")}</ul>`,
    async () => {
      const r = await api("/api/linkedin-logado/adicionar-melhores", { method: "POST", body: { quantidade: melhores.length, nota_minima: NOTA_MINIMA } });
      await carregar();
      await carregarMeuLinkedin();
      avisar(`${r.adicionadas} vaga(s) na etapa Salvas`);
    }, "Pôr no quadro");
});

// ---------- tema claro / escuro ----------
const TEMAS = ["auto", "claro", "escuro"];
const NOME_TEMA = { auto: "Automático", claro: "Claro", escuro: "Escuro" };
const midiaEscura = matchMedia("(prefers-color-scheme: dark)");
function escolhaTema() {
  try { const t = localStorage.getItem("tema"); return TEMAS.includes(t) ? t : "auto"; } catch { return "auto"; }
}
function aplicarTema() {
  const escolha = escolhaTema();
  const escuro = escolha === "escuro" || (escolha === "auto" && midiaEscura.matches);
  document.documentElement.dataset.tema = escuro ? "escuro" : "claro";
  const b = $("#tema");
  const proximo = TEMAS[(TEMAS.indexOf(escolha) + 1) % TEMAS.length];
  b.innerHTML = icone("tema-" + escolha);
  b.title = `Tema: ${NOME_TEMA[escolha]}${escolha === "auto" ? " (segue o Windows)" : ""}. Clique para ${NOME_TEMA[proximo].toLowerCase()}.`;
  b.setAttribute("aria-label", b.title);
}
$("#tema").addEventListener("click", () => {
  const proximo = TEMAS[(TEMAS.indexOf(escolhaTema()) + 1) % TEMAS.length];
  try { localStorage.setItem("tema", proximo); } catch {}
  aplicarTema();
  avisar(`Tema: ${NOME_TEMA[proximo]}${proximo === "auto" ? " (segue o Windows)" : ""}`);
});
midiaEscura.addEventListener("change", aplicarTema);
aplicarTema();

iniciar();
