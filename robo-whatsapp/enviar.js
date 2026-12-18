/**
 * Robô de Ofertas — WhatsApp com Baileys (leve, sem navegador).
 *
 * Comandos:
 *   node enviar.js --grupos     -> conecta e lista seus grupos + IDs
 *   node enviar.js --teste      -> mostra a mensagem no terminal (não envia, não conecta)
 *   node enviar.js --msg "..."  -> manda um texto avulso no grupo (bom pra teste)
 *   node enviar.js              -> envia a PRÓXIMA oferta pendente
 *   node enviar.js --todas      -> envia todas as pendentes (com intervalo)
 *
 * Ofertas em ../robo-python/ofertas.json  |  Chaves em ../credenciais/.env (WHATSAPP_GROUP_ID)
 */
const fs = require("fs");
const path = require("path");
const qrcode = require("qrcode-terminal");
const P = require("pino");
const {
  default: makeWASocket,
  useMultiFileAuthState,
  DisconnectReason,
  fetchLatestBaileysVersion,
} = require("@whiskeysockets/baileys");

const ENV = path.join(__dirname, "..", "credenciais", ".env");
const OFERTAS = path.join(__dirname, "..", "robo-python", "ofertas.json");
const HIST = path.join(__dirname, "..", "robo-python", "enviados-historico.json");
const SESSAO = path.join(__dirname, ".sessao_baileys");
const HORARIOS = path.join(__dirname, "..", "horarios.json");
const ESTADO = path.join(__dirname, "..", "estado_execucao.json");
const ALERTAS = path.join(__dirname, "..", "ALERTAS.md");

const chavesEnviadas = new Set(); // ids de msgs aguardando confirmação do servidor
let sockRef = null;

const args = process.argv.slice(2);
const MODO = {
  grupos: args.includes("--grupos"),
  teste: args.includes("--teste"),
  todas: args.includes("--todas"),
  auto: args.includes("--auto"),  // novo: lê horarios.json + detecta falhas + notifica
  n: null,
  msg: args.includes("--msg") ? args[args.indexOf("--msg") + 1] || "Teste ✅" : null,
};
// --n X -> envia X ofertas em sequência (pega as X primeiras pendentes)
const idxN = args.indexOf("--n");
if (idxN >= 0 && args[idxN + 1]) MODO.n = Math.max(1, parseInt(args[idxN + 1]) || 1);
const INTERVALO_MS = 20000;

// ---------- utilidades ----------
function carregarEnv() {
  const dados = {};
  if (!fs.existsSync(ENV)) return dados;
  for (const linha of fs.readFileSync(ENV, "utf8").split(/\r?\n/)) {
    const l = linha.trim();
    if (!l || l.startsWith("#") || !l.includes("=")) continue;
    const i = l.indexOf("=");
    dados[l.slice(0, i).trim()] = l.slice(i + 1).trim();
  }
  return dados;
}
function reais(v) {
  const n = Number(String(v).replace(",", "."));
  if (isNaN(n)) return String(v);
  return n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
// Frases de chamada padrão (usadas quando a oferta não traz uma "chamada" própria).
const GANCHOS = [
  "🔥 OLHA ESSE PREÇO!",
  "🚨 BAIXOU DE VERDADE!",
  "😱 CORRE QUE VAI ACABAR!",
  "💥 ACHADINHO DO DIA!",
  "⭐ SÓ HOJE NESSE PREÇO!",
  "🤑 PREÇO DE ATACADO!",
];
function montarLegenda(o) {
  const linhas = [];
  // 1) frase de chamada (gancho) no topo
  const chamada = o.chamada || GANCHOS[Math.floor(Math.random() * GANCHOS.length)];
  linhas.push(`*${chamada}*`, "");
  // 2) nome do produto
  linhas.push(`🛍️ *${o.nome || "Oferta"}*`, "");
  // 3) preços
  if (o.preco_de && o.preco_por) {
    const de = Number(String(o.preco_de).replace(",", "."));
    const por = Number(String(o.preco_por).replace(",", "."));
    if (de > 0 && por > 0) {
      const desc = Math.round((1 - por / de) * 100);
      linhas.push(`~DE R$ ${reais(o.preco_de)}~   ➡️   *POR R$ ${reais(o.preco_por)}*`);
      linhas.push(`🔥 *${desc}% OFF*`);
    } else linhas.push(`✅ *POR R$ ${o.preco_por}*`);
  } else if (o.preco_por) linhas.push(`✅ *POR R$ ${reais(o.preco_por)}*`);
  else if (o.preco_texto) linhas.push(`*${o.preco_texto}*`);   // sem preço (ex.: ML bloqueou) → CTA
  // 4) cupom e observação (opcionais)
  if (o.cupom) linhas.push(`🎟️ Cupom: *${o.cupom}*`);
  if (o.obs) linhas.push(`_${o.obs}_`);
  // 5) link e loja
  linhas.push("", `🛒 ${o.link_afiliado}`);
  if (o.loja) linhas.push(`🏪 ${o.loja}`);
  return linhas.join("\n");
}
function carregarOfertas() {
  if (!fs.existsSync(OFERTAS)) { console.error(`[ERRO] Não achei ${OFERTAS}`); process.exit(1); }
  return JSON.parse(fs.readFileSync(OFERTAS, "utf8"));
}
function salvarOfertas(l) { fs.writeFileSync(OFERTAS, JSON.stringify(l, null, 2), "utf8"); }
// Histórico PERMANENTE de ofertas enviadas (lista de objetos com nome/nicho/data).
// Formato antigo (lista de strings) é migrado automaticamente.
function carregarHist() {
  try {
    const raw = JSON.parse(fs.readFileSync(HIST, "utf8"));
    return raw.map(x => typeof x === "string"
      ? { link: x, nome: null, nicho: null, data: null }
      : x);
  } catch { return []; }
}
function salvarHist(lista) { fs.writeFileSync(HIST, JSON.stringify(lista, null, 2), "utf8"); }

// Compara dois nomes de produto: considera similar se compartilham >=70% das palavras
// significativas (>3 chars). Tira acentos, pontuação e case.
function nomesSimilares(a, b, limiar = 0.7) {
  if (!a || !b) return false;
  const normalizar = s => s.toLowerCase()
    .normalize("NFD").replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9\s]/g, " ")
    .split(/\s+/).filter(w => w.length > 3);
  const p1 = new Set(normalizar(a));
  const p2 = new Set(normalizar(b));
  if (p1.size === 0 || p2.size === 0) return false;
  const inter = [...p1].filter(w => p2.has(w)).length;
  return inter / Math.min(p1.size, p2.size) >= limiar;
}

// Verifica se um produto com nome similar foi enviado nos últimos N dias
function foiEnviadoRecentemente(nome, hist, diasLimite = 5) {
  if (!nome) return false;
  const limiteMs = Date.now() - diasLimite * 24 * 60 * 60 * 1000;
  for (const h of hist) {
    if (!h.nome) continue; // entradas antigas sem nome não bloqueiam
    const dataH = h.data ? new Date(h.data).getTime() : 0;
    if (dataH && dataH < limiteMs) continue;
    if (nomesSimilares(nome, h.nome)) return true;
  }
  return false;
}

// ============================================================
// MODO --auto: config de horários, estado, notificação
// ============================================================
function carregarHorarios() {
  try { return JSON.parse(fs.readFileSync(HORARIOS, "utf8")); }
  catch { return { horarios: {}, teto_multiplicador: 3, janela_tolerancia_min: 60 }; }
}
function carregarEstado() {
  try { return JSON.parse(fs.readFileSync(ESTADO, "utf8")); }
  catch { return { ultima_execucao_sucesso: null, ultima_rodada_horario: null, ultima_tentativa: null, rodadas_falhadas_desde_sucesso: [] }; }
}
function salvarEstado(e) { fs.writeFileSync(ESTADO, JSON.stringify(e, null, 2), "utf8"); }

// Converte "HH:MM" + data atual pra timestamp
function horarioParaData(hhmm, baseData = new Date()) {
  const [h, m] = hhmm.split(":").map(Number);
  const d = new Date(baseData);
  d.setHours(h, m, 0, 0);
  return d;
}

// Dado o momento atual, acha a chave do horário "mais próximo abaixo" dentro da janela de tolerância.
// Retorna null se não casa com nenhum horário agendado.
function identificarRodadaAtual(cfg, agora = new Date()) {
  const toleranciaMs = (cfg.janela_tolerancia_min || 60) * 60 * 1000;
  let candidato = null;
  let diffMin = Infinity;
  for (const hhmm of Object.keys(cfg.horarios || {})) {
    const d = horarioParaData(hhmm, agora);
    const diff = agora.getTime() - d.getTime();
    if (diff >= 0 && diff <= toleranciaMs && diff < diffMin) {
      candidato = hhmm;
      diffMin = diff;
    }
  }
  return candidato;
}

// Lista horários agendados que ficaram ENTRE ultima_rodada_horario e rodadaAtual (exclusive)
// Considera só horários do mesmo dia OU dia anterior se virar madrugada.
function listarRodadasPerdidas(cfg, estado, rodadaAtual, agora = new Date()) {
  if (!estado.ultima_rodada_horario) return [];
  const horarios = Object.keys(cfg.horarios || {}).sort();
  const idxUltima = horarios.indexOf(estado.ultima_rodada_horario);
  const idxAtual = horarios.indexOf(rodadaAtual);
  if (idxUltima < 0 || idxAtual < 0) return [];
  const perdidas = [];
  const ultimaExec = estado.ultima_execucao_sucesso ? new Date(estado.ultima_execucao_sucesso) : null;
  // Pega as rodadas entre (idxUltima, idxAtual) exclusive
  // Se idxAtual <= idxUltima, significa virou o dia — pega do idxUltima+1 até fim + 0 até idxAtual-1
  const sequencia = [];
  if (idxAtual > idxUltima) {
    for (let i = idxUltima + 1; i < idxAtual; i++) sequencia.push(horarios[i]);
  } else {
    for (let i = idxUltima + 1; i < horarios.length; i++) sequencia.push(horarios[i]);
    for (let i = 0; i < idxAtual; i++) sequencia.push(horarios[i]);
  }
  // Filtra: só considera perdida se a hora programada já passou (não é futuro)
  for (const hh of sequencia) {
    // Usa data base = ultimaExec se existe (porque pode ser do dia anterior)
    const base = ultimaExec || agora;
    let d = horarioParaData(hh, base);
    // Se d < ultimaExec, avança 1 dia
    while (ultimaExec && d < ultimaExec) d.setDate(d.getDate() + 1);
    if (d < agora) perdidas.push(hh);
  }
  return perdidas;
}

// Notifica Telegram + appenda em ALERTAS.md
async function notificar(titulo, mensagem, nivel = "warning") {
  const emoji = nivel === "warning" ? "⚠️" : (nivel === "error" ? "❌" : "ℹ️");
  const linha = `${emoji} [${new Date().toLocaleString("pt-BR")}] **${titulo}**\n${mensagem}`;
  // Append em ALERTAS.md
  try { fs.appendFileSync(ALERTAS, "\n" + linha + "\n---\n", "utf8"); } catch {}
  // Telegram
  const env = carregarEnv();
  const token = env.TELEGRAM_BOT_TOKEN;
  const chatId = env.TELEGRAM_CHAT_ID;
  if (token && chatId) {
    try {
      const texto = `${emoji} *${titulo}*\n\n${mensagem}`;
      const url = `https://api.telegram.org/bot${token}/sendMessage`;
      const body = JSON.stringify({ chat_id: chatId, text: texto, parse_mode: "Markdown" });
      await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body });
      console.log(`📱 Telegram enviado: ${titulo}`);
    } catch (e) {
      console.error(`[notificar] Falha Telegram: ${e.message}`);
    }
  }
}
// Escolhe UMA oferta com BALANCEAMENTO por época:
// - Dia das Crianças (até 12/10): 40% brinquedo, 20% roupa infantil, 40% geral
// - Natal (até 25/12): ~35% natal, ~65% geral (mães/casa) — sem esquecer o resto
// - Fora dos períodos: aleatório puro
function escolherOferta(pend) {
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
  const agora = new Date();

  // Dia das Crianças
  if (agora <= new Date(2026, 9, 12, 23, 59)) { // mês 9 = outubro
    const brinquedos = pend.filter((o) => o.nicho === "brinquedo infantil");
    const infantis = pend.filter((o) => o.infantil);
    const geral = pend.filter((o) => !o.infantil);
    const r = Math.random();
    if (r < 0.40 && brinquedos.length) return pick(brinquedos);
    if (r < 0.60 && infantis.length) return pick(infantis);
    if (geral.length) return pick(geral);
  }

  // Natal (ligado enquanto MODO_NATAL no python traz ofertas com flag "natal")
  if (agora <= new Date(2026, 11, 25, 23, 59)) { // mês 11 = dezembro
    const natal = pend.filter((o) => o.natal);
    const geral = pend.filter((o) => !o.natal);   // mães, casa, blusinhas, etc
    if (natal.length) {
      const r = Math.random();
      if (r < 0.35) return pick(natal);           // ~35% natal
      if (geral.length) return pick(geral);       // ~65% geral (não esquece as mães)
    }
  }

  return pick(pend); // fora dos períodos OU fallback: aleatório puro
}

// Monta a rodada de N ofertas MESCLANDO as lojas: garante ML_POR_RODADA do Mercado Livre
// (se tiver na fila) e completa com o resto via escolherOferta (balanceamento Natal/infantil).
// A do ML entra numa posição aleatória, misturada no meio das da Shopee.
const ML_POR_RODADA = 2;
function montarRodada(pend, n) {
  const alvos = [];
  let restantes = [...pend];
  const ml = restantes.filter((o) => o.fonte === "ml");
  const qtdMl = n >= 2 ? Math.min(ML_POR_RODADA, ml.length) : 0; // rodada de 1 só -> sorteio normal
  for (let i = 0; i < qtdMl; i++) {
    const esc = escolherOferta(ml.filter((o) => !alvos.includes(o)));
    alvos.push(esc);
  }
  restantes = restantes.filter((o) => !alvos.includes(o) && o.fonte !== "ml"); // resto: outras lojas
  if (!restantes.length) restantes = pend.filter((o) => !alvos.includes(o));   // fallback: só tem ML
  while (alvos.length < n && restantes.length) {
    const esc = escolherOferta(restantes);
    alvos.push(esc);
    restantes = restantes.filter((o) => o !== esc);
  }
  // embaralha pra ML não sair sempre primeiro
  for (let i = alvos.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [alvos[i], alvos[j]] = [alvos[j], alvos[i]];
  }
  return alvos;
}

// ---------- modo TESTE (offline) ----------
if (MODO.teste) {
  const pend = carregarOfertas().filter((o) => !o.enviada);
  if (!pend.length) { console.log("Nenhuma oferta pendente."); process.exit(0); }
  (MODO.todas ? pend : pend.slice(0, 1)).forEach((o) => {
    console.log("\n----- PRÉVIA -----\n" + montarLegenda(o) + "\n------------------\n");
  });
  process.exit(0);
}

// ---------- conexão Baileys ----------
let jaExecutou = false;

async function conectar() {
  const { state, saveCreds } = await useMultiFileAuthState(SESSAO);
  const { version } = await fetchLatestBaileysVersion();
  const sock = makeWASocket({
    version,
    auth: state,
    logger: P({ level: "silent" }),
    browser: ["Robo Ofertas", "Chrome", "1.0"],
  });
  sockRef = sock;
  sock.ev.on("creds.update", saveCreds);

  // quando o servidor confirma o recebimento (status >= 2), tira da lista de espera
  sock.ev.on("messages.update", (updates) => {
    for (const up of updates) {
      if (up.key?.id && (up.update?.status ?? 0) >= 2) chavesEnviadas.delete(up.key.id);
    }
  });

  sock.ev.on("connection.update", async (u) => {
    const { connection, lastDisconnect, qr } = u;
    if (qr) {
      console.log("\n📱 WhatsApp → Aparelhos conectados → Conectar aparelho → aponte pro QR:\n");
      qrcode.generate(qr, { small: true });
    }
    if (connection === "open" && !jaExecutou) {
      jaExecutou = true;
      console.log("✅ WhatsApp conectado!\n");
      await new Promise((r) => setTimeout(r, 3000)); // deixa sincronizar antes de enviar
      try { await executar(sock); } catch (e) { console.error("[ERRO]", e.message); }
      await esperarConfirmacoes(); // aguarda o servidor confirmar antes de sair
      process.exit(0);
    }
    if (connection === "close") {
      const motivo = lastDisconnect?.error?.output?.statusCode;
      if (motivo === DisconnectReason.loggedOut) {
        console.error("[deslogado] apague a pasta .sessao_baileys e leia o QR de novo.");
        process.exit(1);
      } else if (!jaExecutou) {
        console.log("(reconectando...)");
        conectar();
      }
    }
  });
}

// espera o servidor confirmar (status>=2) todas as mensagens enviadas, ou até 12s
async function esperarConfirmacoes() {
  const limite = Date.now() + 8000;
  while (chavesEnviadas.size > 0 && Date.now() < limite) {
    await new Promise((r) => setTimeout(r, 400));
  }
  console.log("📨 Concluído (confira o ✓✓ no WhatsApp).");
}

// envia e registra o id pra aguardar confirmação
async function enviar(sock, jid, conteudo) {
  const msg = await sock.sendMessage(jid, conteudo);
  if (msg?.key?.id) chavesEnviadas.add(msg.key.id);
  return msg;
}

async function executar(sock) {
  const env = carregarEnv();

  // listar grupos
  if (MODO.grupos) {
    const grupos = await sock.groupFetchAllParticipating();
    const arr = Object.values(grupos);
    console.log(`Você tem ${arr.length} grupo(s):\n`);
    for (const g of arr) console.log(`  • ${g.subject}\n    ID: ${g.id}\n`);
    console.log("👉 Copie o ID do grupo e cole em credenciais/.env como WHATSAPP_GROUP_ID");
    return;
  }

  const grupoId = env.WHATSAPP_GROUP_ID;
  if (!grupoId) { console.error("[ERRO] Falta WHATSAPP_GROUP_ID no .env (rode --grupos)."); return; }

  // Busca os dados do grupo (participantes) — necessário pra criptografia funcionar,
  // senão a mensagem chega como "Aguardando mensagem".
  if (grupoId.endsWith("@g.us")) {
    try {
      const meta = await sock.groupMetadata(grupoId);
      console.log(`Grupo: ${meta.subject} (${meta.participants.length} membros)`);
    } catch (e) {
      console.error("[aviso] não consegui buscar dados do grupo:", e.message);
    }
  }

  // texto avulso
  if (MODO.msg) {
    await enviar(sock, grupoId, { text: MODO.msg });
    console.log("✅ Mensagem enviada (aguardando confirmação do servidor)...");
    return;
  }

  // enviar ofertas
  const ofertas = carregarOfertas();
  const hist = carregarHist();
  // Filtra: não enviada + link não está no histórico + nome não é similar a algo mandado nos últimos 5 dias
  const linksEnviados = new Set(hist.map(h => h.link).filter(Boolean));
  const pend = ofertas.filter((o) =>
    !o.enviada
    && !linksEnviados.has(o.link_afiliado)
    && !foiEnviadoRecentemente(o.nome, hist)
  );
  if (!pend.length) { console.log("Nenhuma oferta pendente (todas repetidas ou similares recentes)."); return; }
  console.log(`Pendentes após filtro anti-repetição: ${pend.length}`);

  // ---- MODO --auto: calcula n baseado em horarios.json + recupera rodadas perdidas ----
  let nAuto = null;
  let rodadaAtual = null;
  let perdidas = [];
  if (MODO.auto) {
    const cfg = carregarHorarios();
    const estado = carregarEstado();
    rodadaAtual = identificarRodadaAtual(cfg);
    if (!rodadaAtual) {
      console.log("⚠️  Hora atual não casa com nenhum horário agendado (fora da janela). Nada enviado.");
      await notificar("Rodada fora de horário", `Script foi disparado às ${new Date().toLocaleTimeString("pt-BR")} mas não há horário agendado próximo.`, "info");
      return;
    }
    const normalDessa = cfg.horarios[rodadaAtual];
    perdidas = listarRodadasPerdidas(cfg, estado, rodadaAtual);
    const bonus = perdidas.reduce((soma, hh) => soma + (cfg.horarios[hh] || 0), 0);
    const teto = (cfg.teto_multiplicador || 3) * normalDessa;
    nAuto = Math.min(normalDessa + bonus, teto);
    console.log(`\n🎯 MODO AUTO:`);
    console.log(`   Rodada atual: ${rodadaAtual} (normal: ${normalDessa})`);
    console.log(`   Rodadas perdidas desde última: ${perdidas.length > 0 ? perdidas.join(", ") : "nenhuma"}`);
    console.log(`   Bonus de recuperação: ${bonus}  |  Teto: ${teto}`);
    console.log(`   Vai enviar: ${nAuto} ofertas\n`);
    if (perdidas.length > 0) {
      await notificar(
        `Recuperando ${perdidas.length} rodada(s) perdida(s)`,
        `Rodadas que falharam: ${perdidas.join(", ")}\nRodada atual ${rodadaAtual} vai mandar ${nAuto} ofertas (normal: ${normalDessa}, bonus: ${bonus}, teto: ${teto}).`,
        "warning"
      );
    }
  }

  // modo normal manda 1 (priorizando infantil + variando); --todas manda todas; --n X manda X; --auto calcula
  let alvos;
  if (MODO.todas) alvos = pend;
  else if (nAuto || MODO.n) alvos = montarRodada(pend, nAuto || MODO.n);
  else alvos = [escolherOferta(pend)];
  let enviadas = 0;
  let erros = [];
  for (const o of alvos) {
    const legenda = montarLegenda(o);
    try {
      if (o.foto && /^https?:\/\//.test(o.foto)) {
        await enviar(sock, grupoId, { image: { url: o.foto }, caption: legenda });
      } else {
        await enviar(sock, grupoId, { text: legenda });
      }
      o.enviada = true;
      if (o.link_afiliado) {
        hist.push({
          link: o.link_afiliado,
          nome: o.nome || null,
          nicho: o.nicho || null,
          data: new Date().toISOString(),
        });
      }
      salvarOfertas(ofertas);
      salvarHist(hist);
      enviadas++;
      console.log(`✅ Enviada${o.infantil ? " [INFANTIL]" : ""}${o.natal ? " [NATAL]" : ""}: ${o.nome}`);
      if ((MODO.todas || MODO.n || nAuto) && alvos.indexOf(o) < alvos.length - 1)
        await new Promise((r) => setTimeout(r, INTERVALO_MS));
    } catch (e) {
      console.error(`[ERRO ao enviar "${o.nome}"]`, e.message);
      erros.push(`${o.nome}: ${e.message}`);
    }
  }

  // Atualizar estado se --auto
  if (MODO.auto && rodadaAtual) {
    const estado = carregarEstado();
    estado.ultima_tentativa = new Date().toISOString();
    if (enviadas > 0) {
      estado.ultima_execucao_sucesso = new Date().toISOString();
      estado.ultima_rodada_horario = rodadaAtual;
      estado.rodadas_falhadas_desde_sucesso = [];
    } else {
      estado.rodadas_falhadas_desde_sucesso.push({ horario: rodadaAtual, data: new Date().toISOString(), erros });
      await notificar(
        `Rodada ${rodadaAtual} FALHOU`,
        `Nenhuma oferta enviada.\nErros: ${erros.join("; ") || "(sem detalhe)"}\nPróxima rodada vai tentar recuperar.`,
        "error"
      );
    }
    salvarEstado(estado);
    console.log(`\n📊 Rodada ${rodadaAtual}: ${enviadas}/${alvos.length} enviadas`);
  }
}

conectar();
