/* src/stark/ui/componentes/holograma.js */
(function (global) {
  "use strict";

  const TEMAS = {
    stark: { r: 0, g: 229, b: 255 },
    sexta_feira: { r: 255, g: 179, b: 71 },
  };

  const PERFIL_ESTADO = {
    ocioso: { vel: 0.55, pulso: 0.035, brilho: 0.72, ondas: 0.0 },
    ouvindo: { vel: 1.05, pulso: 0.08, brilho: 0.95, ondas: 0.95 },
    pensando: { vel: 2.05, pulso: 0.06, brilho: 0.9, ondas: 0.35 },
    falando: { vel: 1.3, pulso: 0.11, brilho: 1.0, ondas: 1.0 },
  };

  function rgba(c, a) {
    return `rgba(${Math.round(c.r)}, ${Math.round(c.g)}, ${Math.round(c.b)}, ${a})`;
  }

  function criarParticulas(qtd) {
    const lista = [];
    for (let i = 0; i < qtd; i++) {
      lista.push({
        angulo: (Math.PI * 2 * i) / qtd + Math.random() * 0.4,
        raioFrac: 0.24 + Math.random() * 0.52,
        vel: (0.28 + Math.random() * 0.48) * (i % 2 === 0 ? 1 : -1),
        tam: 0.9 + Math.random() * 1.4,
        fase: Math.random() * Math.PI * 2,
      });
    }
    return lista;
  }

  function criarHolograma(canvas, opcoes) {
    const cfg = opcoes || {};
    const ctx = canvas.getContext("2d");
    let tamanho = cfg.tamanho || 164;
    let estado = cfg.estado || "ocioso";
    let temaAlvo = TEMAS[cfg.tema] || TEMAS.stark;
    let corAtual = { ...temaAlvo };
    let sensores = { mic_id: false, camera: false };
    let bloqueado = Boolean(cfg.bloqueado);
    let nivelAudioAlvo = 0;
    let nivelAudio = 0;

    let tempo = 0;
    let ultimoMs = performance.now();
    let rafId = 0;
    let ativo = true;

    const particulas = criarParticulas(22);

    function ajustarCanvas(novoTam) {
      tamanho = Math.max(80, Math.round(novoTam));
      const dpr = Math.max(global.devicePixelRatio || 1, 1);
      canvas.width = Math.round(tamanho * dpr);
      canvas.height = Math.round(tamanho * dpr);
      canvas.style.width = `${tamanho}px`;
      canvas.style.height = `${tamanho}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function desenharOrbitaInclinada(cx, cy, rBase, escalaY, inclinacao, dash, alpha, rotacao, espessura) {
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(inclinacao);
      ctx.beginPath();
      if (dash) ctx.setLineDash(dash);
      ctx.ellipse(0, 0, rBase, rBase * escalaY, rotacao, 0, Math.PI * 2);
      ctx.strokeStyle = rgba(corAtual, alpha);
      ctx.lineWidth = espessura;
      ctx.shadowColor = rgba(corAtual, 0.7);
      ctx.shadowBlur = 10;
      ctx.stroke();
      ctx.restore();
    }

    function desenharCadeado(cx, cy, rExterno) {
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, rExterno + 10, -Math.PI * 0.85, Math.PI * 0.85);
      ctx.strokeStyle = rgba(corAtual, 0.35);
      ctx.lineWidth = 2;
      ctx.stroke();

      const lx = cx + rExterno * 0.68;
      const ly = cy - rExterno * 0.68;
      ctx.fillStyle = "rgba(4, 18, 28, 0.9)";
      ctx.strokeStyle = rgba(corAtual, 0.95);
      ctx.lineWidth = 1.6;
      ctx.shadowColor = rgba(corAtual, 0.85);
      ctx.shadowBlur = 10;

      ctx.beginPath();
      ctx.arc(lx, ly - 5, 4.5, Math.PI, 0);
      ctx.stroke();

      ctx.beginPath();
      ctx.roundRect(lx - 6.5, ly - 4.5, 13, 10, 2);
      ctx.fill();
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(lx, ly + 0.5, 1.3, 0, Math.PI * 2);
      ctx.fillStyle = rgba(corAtual, 1);
      ctx.fill();
      ctx.restore();
    }

    function desenharSensores(cx, cy, rExterno) {
      if (sensores.mic_id) {
        const pulso = 0.65 + 0.35 * Math.sin(tempo * 5);
        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, rExterno + 9, Math.PI * 0.68, Math.PI * 0.88);
        ctx.strokeStyle = rgba(corAtual, pulso);
        ctx.lineWidth = 2.6;
        ctx.shadowColor = rgba(corAtual, 0.9);
        ctx.shadowBlur = 8;
        ctx.stroke();
        ctx.restore();
      }

      if (sensores.camera) {
        const pulso = 0.65 + 0.35 * Math.sin(tempo * 4 + 1);
        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, rExterno + 9, Math.PI * 0.12, Math.PI * 0.32);
        ctx.strokeStyle = `rgba(255, 92, 119, ${pulso})`;
        ctx.lineWidth = 2.6;
        ctx.shadowColor = "rgba(255, 92, 119, 0.85)";
        ctx.shadowBlur = 8;
        ctx.stroke();
        ctx.restore();
      }
    }

    function desenharFrame(agora) {
      if (!ativo) return;
      const dt = Math.min((agora - ultimoMs) / 1000, 0.05);
      ultimoMs = agora;

      const perfil = PERFIL_ESTADO[estado] || PERFIL_ESTADO.ocioso;
      tempo += dt * perfil.vel;

      corAtual.r += (temaAlvo.r - corAtual.r) * 0.08;
      corAtual.g += (temaAlvo.g - corAtual.g) * 0.08;
      corAtual.b += (temaAlvo.b - corAtual.b) * 0.08;
      nivelAudio += (nivelAudioAlvo - nivelAudio) * 0.2;

      const cx = tamanho / 2;
      const cy = tamanho / 2;
      const raio = tamanho * 0.38;
      const respiracao = 1 + Math.sin(tempo * 2.2) * perfil.pulso + nivelAudio * 0.08;

      ctx.clearRect(0, 0, tamanho, tamanho);

      const halo = ctx.createRadialGradient(cx, cy, raio * 0.1, cx, cy, raio * 1.28);
      halo.addColorStop(0, rgba(corAtual, 0.28 * perfil.brilho));
      halo.addColorStop(0.55, rgba(corAtual, 0.09 * perfil.brilho));
      halo.addColorStop(1, rgba(corAtual, 0));
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(cx, cy, raio * 1.28, 0, Math.PI * 2);
      ctx.fill();

      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(tempo * 0.16);
      const rTicks = raio * 1.06;
      const qtdTicks = 36;
      for (let i = 0; i < qtdTicks; i++) {
        const a = (Math.PI * 2 * i) / qtdTicks;
        const longo = i % 6 === 0;
        const r1 = rTicks - (longo ? 5 : 2.5);
        const r2 = rTicks + (longo ? 4 : 1.5);
        ctx.beginPath();
        ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1);
        ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2);
        ctx.strokeStyle = rgba(corAtual, longo ? 0.68 : 0.28);
        ctx.lineWidth = longo ? 1.5 : 1;
        ctx.stroke();
      }
      ctx.restore();

      ctx.save();
      ctx.strokeStyle = rgba(corAtual, 0.5);
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.arc(cx, cy, raio * 1.22, -0.45, 0.45);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(cx, cy, raio * 1.22, Math.PI - 0.45, Math.PI + 0.45);
      ctx.stroke();
      ctx.restore();

      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, raio * 0.94, 0, Math.PI * 2);
      ctx.strokeStyle = rgba(corAtual, 0.48);
      ctx.lineWidth = 1.5;
      ctx.shadowColor = rgba(corAtual, 0.8);
      ctx.shadowBlur = 12;
      ctx.stroke();
      ctx.restore();

      desenharOrbitaInclinada(cx, cy, raio * 0.92 * respiracao, 0.42, tempo * 0.45, null, 0.72, 0.2, 1.7);
      desenharOrbitaInclinada(cx, cy, raio * 0.86 * respiracao, 0.46, -tempo * 0.38 + 1.05, [8, 5], 0.58, 0.1, 1.3);
      desenharOrbitaInclinada(cx, cy, raio * 0.74 * respiracao, 0.54, tempo * 0.62 + 2.1, null, 0.62, 0.3, 1.2);
      desenharOrbitaInclinada(cx, cy, raio * 0.58 * respiracao, 0.35, -tempo * 0.85, [4, 4], 0.52, 0.0, 1.0);

      if (perfil.ondas > 0.15) {
        const ampBase = Math.max(nivelAudio, 0.35 * perfil.ondas);
        const barras = 24;
        ctx.save();
        ctx.translate(cx, cy);
        for (let i = 0; i < barras; i++) {
          const a = (Math.PI * 2 * i) / barras + tempo * 0.2;
          const onda = Math.abs(Math.sin(tempo * 5.5 + i * 0.9));
          const comp = 3 + onda * 9 * ampBase;
          const rIni = raio * 1.1;
          ctx.beginPath();
          ctx.moveTo(Math.cos(a) * rIni, Math.sin(a) * rIni);
          ctx.lineTo(Math.cos(a) * (rIni + comp), Math.sin(a) * (rIni + comp));
          ctx.strokeStyle = rgba(corAtual, 0.42 + onda * 0.38);
          ctx.lineWidth = 1.6;
          ctx.stroke();
        }
        ctx.restore();
      }

      for (let i = 0; i < particulas.length; i++) {
        const p = particulas[i];
        const a = p.angulo + tempo * p.vel;
        const r = raio * p.raioFrac * (0.94 + 0.08 * Math.sin(tempo * 2 + p.fase));
        const px = cx + Math.cos(a) * r;
        const py = cy + Math.sin(a) * r * 0.72;
        ctx.beginPath();
        ctx.arc(px, py, p.tam, 0, Math.PI * 2);
        ctx.fillStyle = rgba(corAtual, 0.38 + 0.4 * Math.abs(Math.sin(tempo * 1.7 + p.fase)));
        ctx.fill();
      }

      const rNucleo = raio * 0.36 * respiracao;
      const nucleo = ctx.createRadialGradient(cx, cy, 1, cx, cy, rNucleo);
      nucleo.addColorStop(0, "rgba(255, 255, 255, 0.98)");
      nucleo.addColorStop(0.32, rgba(corAtual, 0.92));
      nucleo.addColorStop(0.75, rgba(corAtual, 0.25));
      nucleo.addColorStop(1, rgba(corAtual, 0));
      ctx.fillStyle = nucleo;
      ctx.beginPath();
      ctx.arc(cx, cy, rNucleo, 0, Math.PI * 2);
      ctx.fill();

      desenharSensores(cx, cy, raio);
      if (bloqueado) {
        desenharCadeado(cx, cy, raio);
      }

      rafId = global.requestAnimationFrame(desenharFrame);
    }

    ajustarCanvas(tamanho);
    rafId = global.requestAnimationFrame(desenharFrame);

    return {
      definirEstado(novoEstado) {
        if (PERFIL_ESTADO[novoEstado]) estado = novoEstado;
      },
      definirTema(novoTema) {
        if (TEMAS[novoTema]) temaAlvo = TEMAS[novoTema];
      },
      definirSensores(novos) {
        sensores = { ...sensores, ...(novos || {}) };
      },
      definirBloqueado(ativoBloq) {
        bloqueado = Boolean(ativoBloq);
      },
      definirNivelAudio(valor) {
        nivelAudioAlvo = Math.max(0, Math.min(1, Number(valor) || 0));
      },
      redimensionar: ajustarCanvas,
      destruir() {
        ativo = false;
        global.cancelAnimationFrame(rafId);
      },
    };
  }

  global.StarkHolograma = { criarHolograma, TEMAS };
})(window);