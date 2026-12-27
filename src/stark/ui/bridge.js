/* src/stark/ui/bridge.js */
(function (global) {
  "use strict";

  const PREFIXO_IPC = "__STARK_IPC__:";
  let rafMedida = 0;

  function enviar(obj) {
    try {
      console.log(PREFIXO_IPC + JSON.stringify(obj));
    } catch (erro) {
      console.error("Falha ao enviar IPC:", erro);
    }
  }

  function medirLayout() {
    const orb = document.getElementById("holograma-topo");
    const abaixo = document.getElementById("container-abaixo");
    if (!orb) return { largura: 240, altura: 200 };

    const orbRect = orb.getBoundingClientRect();
    let larg = Math.ceil(orbRect.width);
    let alt = Math.ceil(orbRect.height) + 12;

    if (abaixo && !abaixo.classList.contains("oculto") && abaixo.children.length > 0) {
      const abRect = abaixo.getBoundingClientRect();
      larg = Math.max(larg, Math.ceil(abRect.width));
      alt += Math.ceil(abRect.height) + 12;
    }

    return {
      largura: Math.max(240, larg + 48),
      altura: Math.max(200, alt + 32),
    };
  }

  function solicitarRedimensionamento() {
    if (rafMedida) return;
    rafMedida = global.requestAnimationFrame(() => {
      rafMedida = 0;
      const dim = medirLayout();
      enviar({ acao: "redimensionar", largura: dim.largura, altura: dim.altura });
    });
  }

  function configurarArrasto(elemento) {
    if (!elemento) return;
    let arrastando = false;
    let moveu = false;
    let iniX = 0;
    let iniY = 0;
    let ultX = 0;
    let ultY = 0;

    elemento.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      arrastando = true;
      moveu = false;
      iniX = ultX = e.screenX;
      iniY = ultY = e.screenY;
    });

    global.addEventListener("mousemove", (e) => {
      if (!arrastando) return;
      const dist = Math.hypot(e.screenX - iniX, e.screenY - iniY);
      if (dist > 4) moveu = true;
      if (!moveu) return;
      const dx = e.screenX - ultX;
      const dy = e.screenY - ultY;
      ultX = e.screenX;
      ultY = e.screenY;
      if (dx !== 0 || dy !== 0) {
        enviar({ acao: "mover_delta", dx, dy });
      }
    });

    global.addEventListener("mouseup", () => {
      arrastando = false;
    });

    elemento.addEventListener("dblclick", () => {
      if (!moveu) {
        enviar({ acao: "abrir_central" });
      }
    });
  }

  function iniciarObservador(container) {
    if (!container) return;
    const maxTela = Math.max(320, ((global.screen && global.screen.availWidth) || 1280) - 48);
    container.style.maxWidth = `${maxTela}px`;

    if (typeof global.ResizeObserver === "function") {
      const obs = new global.ResizeObserver(() => solicitarRedimensionamento());
      obs.observe(container);
    }
    const mut = new MutationObserver(() => solicitarRedimensionamento());
    mut.observe(container, { childList: true, subtree: true, attributes: true });
  }

  global.StarkBridge = {
    enviar,
    solicitarRedimensionamento,
    configurarArrasto,
    iniciarObservador,
  };
})(window);