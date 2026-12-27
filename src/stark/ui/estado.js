/* src/stark/ui/estado.js */
(function (global) {
  "use strict";

  const REGISTRO = Object.create(null);
  let holograma = null;
  let containerAbaixo = null;
  let timerFechar = null;
  let painelAtual = null;

  function registrar(tipo, fnRender) {
    if (tipo && typeof fnRender === "function") {
      REGISTRO[tipo] = fnRender;
    }
  }

  function cancelarTimer() {
    if (timerFechar) {
      global.clearTimeout(timerFechar);
      timerFechar = null;
    }
  }

  function agendarFechamento(duracaoSeg, elemento) {
    cancelarTimer();
    const ms = Math.max(1, Number(duracaoSeg) || 10) * 1000;
    const barra = elemento && elemento.querySelector(".barra-tempo > span");
    if (barra) {
      barra.style.transition = "none";
      barra.style.transform = "scaleX(1)";
      void barra.offsetWidth;
      barra.style.transition = `transform ${ms}ms linear`;
      barra.style.transform = "scaleX(0)";
    }
    timerFechar = global.setTimeout(() => fecharPainel(), ms);
  }

  function limparDOM() {
    if (!containerAbaixo) return;
    containerAbaixo.innerHTML = "";
    containerAbaixo.classList.add("oculto");
    painelAtual = null;
    global.StarkBridge.solicitarRedimensionamento();
  }

  function fecharPainel(forcar) {
    if (!painelAtual) return;
    if (painelAtual.modo === "bloqueio" && !forcar) return;

    cancelarTimer();
    const tipoFechado = painelAtual.tipo;
    const el = painelAtual.el;

    if (el) {
      el.classList.add("fechando");
      global.setTimeout(() => {
        limparDOM();
        global.StarkBridge.enviar({ acao: "painel_fechado", tipo: tipoFechado });
      }, 190);
    } else {
      limparDOM();
    }
  }

  function receber(payload) {
    if (!payload || typeof payload !== "object") return;

    if (payload.tema) {
      document.documentElement.setAttribute("data-tema", payload.tema);
      if (holograma) holograma.definirTema(payload.tema);
    }

    if (payload.estado_holograma && holograma) {
      holograma.definirEstado(payload.estado_holograma);
    }

    if (payload.sensores && holograma) {
      holograma.definirSensores(payload.sensores);
    }

    if (typeof payload.nivel_audio === "number" && holograma) {
      holograma.definirNivelAudio(payload.nivel_audio);
    }

    if (typeof payload.bloqueado_visual === "boolean" && holograma) {
      holograma.definirBloqueado(payload.bloqueado_visual);
    }

    if (!payload.tipo || payload.tipo === "nenhum") return;

    if (payload.tipo === "fechar") {
      fecharPainel(Boolean(payload.forcar));
      return;
    }

    const renderizador = REGISTRO[payload.tipo];
    if (!renderizador || !containerAbaixo) {
      console.warn("Sem renderizador registrado para tipo:", payload.tipo);
      return;
    }

    cancelarTimer();
    containerAbaixo.innerHTML = "";
    const modo = payload.modo || "rapido";
    const el = renderizador(payload, {
      fechar: () => fecharPainel(false),
      iniciarContagem: (s) => agendarFechamento(s || 10, el),
      enviarAcao: (acao, dados) =>
        global.StarkBridge.enviar({ acao: "acao_usuario", tipo: payload.tipo, nome: acao, dados }),
    });

    if (!el) {
      limparDOM();
      return;
    }

    containerAbaixo.appendChild(el);
    containerAbaixo.classList.remove("oculto");
    painelAtual = { tipo: payload.tipo, modo, el };
    global.StarkBridge.solicitarRedimensionamento();

    const emAndamento = Boolean(payload.dados && payload.dados.em_andamento);
    if (modo === "rapido" && !emAndamento && !payload.requer_confirmacao) {
      agendarFechamento(payload.duracao_s || 10, el);
    }
  }

  function iniciar(instanciaHolograma, container) {
    holograma = instanciaHolograma;
    containerAbaixo = container;

    global.addEventListener("keydown", (e) => {
      if (e.key === "Escape") fecharPainel(false);
    });
  }

  global.starkUI = {
    iniciar,
    registrar,
    receber,
    fecharPainel,
    agendarFechamento,
  };
})(window);