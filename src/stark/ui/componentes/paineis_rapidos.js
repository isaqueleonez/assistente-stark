/* src/stark/ui/componentes/paineis_rapidos.js */
(function (global) {
  "use strict";

  const ICONES = {
    sol: `<svg class="clima-icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="12" r="4.5"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M18.7 5.3l-1.8 1.8M7.1 16.9l-1.8 1.8" stroke-linecap="round"/></svg>`,
    nuvem: `<svg class="clima-icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M7 18h10.5a3.5 3.5 0 0 0 .4-6.98A5.5 5.5 0 0 0 7.2 9.4 4 4 0 0 0 7 18Z" stroke-linejoin="round"/></svg>`,
    chuva: `<svg class="clima-icone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M7 14h10.5a3.5 3.5 0 0 0 .4-6.98A5.5 5.5 0 0 0 7.2 5.4 4 4 0 0 0 7 14Z" stroke-linejoin="round"/><path d="M8.5 17l-1 3M12.5 17l-1 3M16.5 17l-1 3" stroke-linecap="round"/></svg>`,
    noticias: `<svg class="icone-hud" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h8M8 17h5" stroke-linecap="round"/></svg>`,
    otimizar: `<svg class="icone-hud" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M13 2L4 14h7l-1 8 10-12h-7l0-8Z" stroke-linejoin="round"/></svg>`,
    driver: `<svg class="icone-hud" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4" stroke-linecap="round"/></svg>`,
    sinal: `<svg class="icone-hud" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M5 12a7 7 0 0 1 14 0M8.5 12a3.5 3.5 0 0 1 7 0" stroke-linecap="round"/><circle cx="12" cy="14" r="1.4" fill="currentColor"/></svg>`,
    app: `<svg class="icone-hud" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>`,
  };

  function esc(valor) {
    return String(valor == null ? "" : valor)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function criarElemento(tag, classe, html) {
    const el = document.createElement(tag);
    if (classe) el.className = classe;
    if (html != null) el.innerHTML = html;
    return el;
  }

  function seloTempo(payload) {
    if (payload.requer_confirmacao) return `<span class="pill-tempo">Confirmar</span>`;
    if (payload.dados && payload.dados.em_andamento) return `<span class="pill-tempo">Ao vivo</span>`;
    const s = Number(payload.duracao_s) || 10;
    return `<span class="pill-tempo">${esc(s)}s</span>`;
  }

  function barraTempo(payload) {
    if (payload.requer_confirmacao || (payload.dados && payload.dados.em_andamento)) return "";
    return `<div class="barra-tempo"><span></span></div>`;
  }

  function iconeClima(condicao) {
    const texto = String(condicao || "").toLowerCase();
    if (texto.includes("chuv") || texto.includes("tempest") || texto.includes("garoa")) {
      return ICONES.chuva;
    }
    if (texto.includes("nubl") || texto.includes("nuv")) return ICONES.nuvem;
    return ICONES.sol;
  }

  function renderClima(payload) {
    const d = payload.dados || {};
    return criarElemento(
      "div",
      "painel-vidro painel-clima",
      `
        ${seloTempo(payload)}
        <div class="clima-topo">
          <div>
            <div class="clima-temp">${esc(d.temperatura ?? "--")}°C</div>
            <div class="titulo-painel" style="margin-top:4px">${esc(d.condicao || "Sem dados")}</div>
            <div class="subtitulo-painel">${esc(d.local || "Localização atual")}</div>
          </div>
          ${iconeClima(d.condicao)}
        </div>
        <div class="clima-meta">
          <span>Mín ${esc(d.min ?? "--")}° / Máx ${esc(d.max ?? "--")}°</span>
          <span>Umidade ${esc(d.umidade ?? "--")}%</span>
          <span>Vento ${esc(d.vento ?? "--")} km/h</span>
        </div>
        ${barraTempo(payload)}
      `
    );
  }

  function renderNoticias(payload, ctx) {
    const d = payload.dados || {};
    const itens = Array.isArray(d.itens) ? d.itens : [];
    const linhas = itens
      .map(
        (it, i) => `
          <button type="button" class="item-noticia" data-idx="${i}">
            <span class="item-noticia-titulo">${esc(it.titulo || "Sem título")}</span>
            <span class="item-noticia-fonte">${esc(it.fonte || "")}${it.tempo ? " • " + esc(it.tempo) : ""}</span>
          </button>`
      )
      .join("");

    const el = criarElemento(
      "div",
      "painel-vidro painel-noticias",
      `
        ${seloTempo(payload)}
        <div class="cabecalho-painel">
          ${ICONES.noticias}
          <div>
            <div class="titulo-painel">${esc(d.titulo || "Novidades do dia")}</div>
            <div class="subtitulo-painel">${esc(d.subtitulo || `${itens.length} destaques`)}</div>
          </div>
        </div>
        <div class="lista-noticias">${linhas || '<div class="subtitulo-painel">Nenhuma novidade encontrada.</div>'}</div>
        ${barraTempo(payload)}
      `
    );

    el.querySelectorAll(".item-noticia").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = itens[Number(btn.getAttribute("data-idx"))];
        if (item) ctx.enviarAcao("abrir_noticia", item);
      });
    });
    return el;
  }

  function renderHorario(payload) {
    const d = payload.dados || {};
    const agora = new Date();
    const hora = d.hora || agora.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    const seg = d.segundos || String(agora.getSeconds()).padStart(2, "0");
    const dataExt =
      d.data ||
      agora.toLocaleDateString("pt-BR", { weekday: "long", day: "2-digit", month: "long" });

    return criarElemento(
      "div",
      "holograma-puro holograma-perspectiva holo-horario",
      `
        <div class="holograma-texto holo-hora-grande">
          ${esc(hora)}<span class="holo-segundos">:${esc(seg)}</span>
        </div>
        <div class="holo-data-linha">${esc(dataExt)}</div>
        ${barraTempo(payload)}
      `
    );
  }

  function renderCalendario(payload) {
    const d = payload.dados || {};
    const hoje = new Date();
    const ano = Number(d.ano) || hoje.getFullYear();
    const mes = typeof d.mes === "number" ? d.mes : hoje.getMonth();
    const diaDestaque =
      Number(d.dia_atual) ||
      (ano === hoje.getFullYear() && mes === hoje.getMonth() ? hoje.getDate() : -1);
    const eventos = new Set(Array.isArray(d.dias_com_evento) ? d.dias_com_evento.map(Number) : []);

    const nomeMes = new Date(ano, mes, 1).toLocaleDateString("pt-BR", { month: "long" });
    const primeiroDiaSemana = new Date(ano, mes, 1).getDay();
    const totalDias = new Date(ano, mes + 1, 0).getDate();

    const cabSemana = ["D", "S", "T", "Q", "Q", "S", "S"]
      .map((s) => `<span class="cal-semana">${s}</span>`)
      .join("");

    let celulas = "";
    for (let i = 0; i < primeiroDiaSemana; i++) {
      celulas += `<span class="cal-dia vazio">0</span>`;
    }
    for (let dia = 1; dia <= totalDias; dia++) {
      const classes = ["cal-dia"];
      if (dia === diaDestaque) classes.push("hoje");
      if (eventos.has(dia)) classes.push("evento");
      celulas += `<span class="${classes.join(" ")}">${dia}</span>`;
    }

    return criarElemento(
      "div",
      "holograma-puro holo-calendario",
      `
        <div class="cal-cabecalho holograma-texto">
          <span>${esc(nomeMes)}</span>
          <span style="opacity:0.75">${esc(ano)}</span>
        </div>
        <div class="cal-grade">${cabSemana}${celulas}</div>
        ${barraTempo(payload)}
      `
    );
  }

  function renderOtimizacao(payload) {
    const d = payload.dados || {};
    const pct = Math.max(0, Math.min(100, Number(d.progresso) || 0));
    const emAndamento = Boolean(d.em_andamento);

    return criarElemento(
      "div",
      "painel-vidro painel-otimizacao",
      `
        ${seloTempo(payload)}
        <div class="cabecalho-painel">
          ${ICONES.otimizar}
          <div>
            <div class="titulo-painel">${emAndamento ? "Otimizando o PC" : "Otimização concluída"}</div>
            <div class="subtitulo-painel">${esc(d.etapa || (emAndamento ? "Analisando..." : "Sistema limpo e pronto"))}</div>
          </div>
        </div>
        <div class="progresso-trilha">
          <div class="progresso-barra" style="width:${pct}%"></div>
        </div>
        <div class="subtitulo-painel" style="text-align:right">${pct}%</div>
        <div class="metricas-grid">
          <div class="metrica-box">
            <div class="metrica-valor">${esc(d.ram_liberada || "0 MB")}</div>
            <div class="metrica-rotulo">RAM livre</div>
          </div>
          <div class="metrica-box">
            <div class="metrica-valor">${esc(d.temp_removido || "0 MB")}</div>
            <div class="metrica-rotulo">Temporários</div>
          </div>
          <div class="metrica-box">
            <div class="metrica-valor">${esc(d.cpu || "--%")}</div>
            <div class="metrica-rotulo">CPU</div>
          </div>
        </div>
        ${barraTempo(payload)}
      `
    );
  }

  function renderDrivers(payload, ctx) {
    const d = payload.dados || {};
    const itens = Array.isArray(d.itens) ? d.itens : [];
    const linhas = itens
      .map(
        (it, i) => `
          <div class="linha-hud">
            <div class="linha-info">
              <span class="linha-nome">${esc(it.nome || "Componente")}</span>
              <span class="linha-detalhe">${esc(it.atual || "")} → ${esc(it.nova || "atualização disponível")}</span>
            </div>
            <button type="button" class="btn-hud primario" data-idx="${i}">Atualizar</button>
          </div>`
      )
      .join("");

    const el = criarElemento(
      "div",
      "painel-vidro painel-drivers",
      `
        ${seloTempo(payload)}
        <div class="cabecalho-painel">
          ${ICONES.driver}
          <div>
            <div class="titulo-painel">${esc(d.titulo || "Drivers e melhorias do PC")}</div>
            <div class="subtitulo-painel">${esc(d.resumo || `${itens.length} verificação(ões) pendente(s)`)}</div>
          </div>
        </div>
        <div class="lista-linhas">${linhas || '<div class="subtitulo-painel">Tudo atualizado.</div>'}</div>
        ${barraTempo(payload)}
      `
    );

    el.querySelectorAll("button[data-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = itens[Number(btn.getAttribute("data-idx"))];
        if (item) ctx.enviarAcao("atualizar_driver", item);
      });
    });
    return el;
  }

  function renderDispositivos(payload, ctx) {
    const d = payload.dados || {};
    const proximos = Array.isArray(d.proximos) ? d.proximos : [];
    const casa = Array.isArray(d.casa) ? d.casa : [];

    const htmlProximos = proximos
      .map(
        (ap, i) => `
          <div class="linha-hud">
            <div class="linha-info">
              <span class="linha-nome">${esc(ap.modelo || ap.nome || "Dispositivo")}</span>
              <span class="linha-detalhe">${esc(ap.tipo || "Bluetooth")}${ap.distancia ? " • " + esc(ap.distancia) : ""}</span>
            </div>
            <button type="button" class="btn-hud primario" data-bt="${i}">Confirmar</button>
          </div>`
      )
      .join("");

    const htmlCasa = casa
      .map(
        (c, i) => `
          <button type="button" class="casa-tile ${c.ativo ? "ativo" : ""}" data-casa="${i}">
            <span class="casa-status-dot"></span>
            <span class="casa-nome">${esc(c.nome || "Item")}</span>
            <span class="casa-valor">${esc(c.estado || "")}</span>
          </button>`
      )
      .join("");

    const secaoCasa = casa.length
      ? `
        <div class="divisor-hud"></div>
        <div class="secao-mini-titulo">Casa inteligente</div>
        <div class="casa-grid">${htmlCasa}</div>`
      : "";

    const el = criarElemento(
      "div",
      "painel-vidro painel-dispositivos",
      `
        ${seloTempo(payload)}
        <div class="cabecalho-painel">
          ${ICONES.sinal}
          <div>
            <div class="titulo-painel">Dispositivos próximos (10m)</div>
            <div class="subtitulo-painel">Confirme o modelo antes de conectar</div>
          </div>
        </div>
        <div class="lista-linhas">${htmlProximos || '<div class="subtitulo-painel">Nenhum aparelho detectado no raio de 10 m.</div>'}</div>
        ${secaoCasa}
        ${barraTempo(payload)}
      `
    );

    el.querySelectorAll("button[data-bt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = proximos[Number(btn.getAttribute("data-bt"))];
        if (item) {
          ctx.enviarAcao("conectar_dispositivo", item);
          ctx.fechar();
        }
      });
    });

    el.querySelectorAll("button[data-casa]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = casa[Number(btn.getAttribute("data-casa"))];
        if (item) ctx.enviarAcao("alternar_casa", item);
      });
    });

    return el;
  }

  function renderApp(payload, ctx) {
    const d = payload.dados || {};
    const acoes = Array.isArray(d.acoes) ? d.acoes : [];
    const botoes = acoes
      .map(
        (ac, i) => `
          <button type="button" class="btn-hud ${ac.primario ? "primario" : "secundario"}" data-ac="${i}">
            ${esc(ac.rotulo || "Abrir")}
          </button>`
      )
      .join("");

    const el = criarElemento(
      "div",
      "painel-vidro painel-app",
      `
        ${seloTempo(payload)}
        <div class="cabecalho-painel">
          <span class="app-badge">${esc(d.app || "APP")}</span>
          <div class="titulo-painel">${esc(d.titulo || "")}</div>
        </div>
        ${d.subtitulo ? `<div class="subtitulo-painel" style="margin-bottom:6px">${esc(d.subtitulo)}</div>` : ""}
        ${d.mensagem ? `<div class="app-corpo">${esc(d.mensagem)}</div>` : ""}
        ${botoes ? `<div class="app-acoes">${botoes}</div>` : ""}
        ${barraTempo(payload)}
      `
    );

    el.querySelectorAll("button[data-ac]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const ac = acoes[Number(btn.getAttribute("data-ac"))];
        if (ac) ctx.enviarAcao(ac.id || "acao_app", ac);
      });
    });

    return el;
  }

  const ui = global.starkUI;
  if (ui) {
    ui.registrar("clima", renderClima);
    ui.registrar("noticias", renderNoticias);
    ui.registrar("horario", renderHorario);
    ui.registrar("calendario", renderCalendario);
    ui.registrar("otimizacao", renderOtimizacao);
    ui.registrar("drivers", renderDrivers);
    ui.registrar("dispositivos", renderDispositivos);
    ui.registrar("app", renderApp);
  }
})(window);