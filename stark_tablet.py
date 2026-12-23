"""Servidor Web leve para falar com o Stark pelo microfone/alto-falante do tablet."""

from __future__ import annotations

from flask import Flask, jsonify, render_template_string, request

from jarvis.tools.system_tools import SystemTools

app = Flask(__name__)
tools = SystemTools()

HTML = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Stark - Tablet</title>
  <style>
    body {
      background: #070b14;
      color: #e2e8f0;
      font-family: system-ui, sans-serif;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      height: 100vh;
      margin: 0;
      gap: 20px;
      text-align: center;
    }
    button {
      background: #0ea5e9;
      color: #fff;
      border: none;
      border-radius: 50%;
      width: 150px;
      height: 150px;
      font-size: 20px;
      font-weight: bold;
      cursor: pointer;
      box-shadow: 0 0 30px rgba(14, 165, 233, 0.5);
    }
    button.ouvindo {
      background: #ef4444;
      box-shadow: 0 0 35px rgba(239, 68, 68, 0.7);
    }
    #status { color: #38bdf8; font-size: 18px; }
    #texto { max-width: 90%; font-size: 20px; color: #f8fafc; }
  </style>
</head>
<body>
  <div id="status">Toque para falar com o Stark</div>
  <button id="btn">FALAR</button>
  <div id="texto"></div>

  <script>
    const btn = document.getElementById("btn");
    const statusEl = document.getElementById("status");
    const textoEl = document.getElementById("texto");

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const rec = new SpeechRecognition();
    rec.lang = "pt-BR";
    rec.interimResults = false;

    function falar(msg) {
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(msg);
      u.lang = "pt-BR";
      speechSynthesis.speak(u);
    }

    btn.onclick = () => {
      try {
        rec.start();
        btn.classList.add("ouvindo");
        statusEl.textContent = "Ouvindo...";
      } catch (e) {}
    };

    rec.onresult = async (ev) => {
      const comando = ev.results[0][0].transcript;
      btn.classList.remove("ouvindo");
      statusEl.textContent = "Processando...";
      textoEl.textContent = "Você: " + comando;

      const resp = await fetch("/comando", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ texto: comando }),
      });
      const data = await resp.json();
      statusEl.textContent = "Toque para falar com o Stark";
      textoEl.textContent = "Stark: " + data.resposta;
      falar(data.resposta);
    };

    rec.onerror = () => {
      btn.classList.remove("ouvindo");
      statusEl.textContent = "Erro ao ouvir. Tente novamente.";
    };
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/comando", methods=["POST"])
def comando():
    texto = (request.json or {}).get("texto", "").lower()
    if "aumenta" in texto and "volume" in texto:
        return jsonify({"resposta": tools.aumentar_volume()})
    if "abaixa" in texto and "volume" in texto:
        return jsonify({"resposta": tools.abaixar_volume()})
    if "muta" in texto or "mudo" in texto:
        return jsonify({"resposta": tools.mutar_volume()})
    if "pausa" in texto or "play" in texto:
        return jsonify({"resposta": tools.play_pause_musica()})
    if "próxima" in texto or "proxima" in texto or "passa" in texto:
        return jsonify({"resposta": tools.proxima_musica()})
    if "anterior" in texto or "volta" in texto:
        return jsonify({"resposta": tools.musica_anterior()})
    if "horas" in texto or "hora" in texto:
        return jsonify({"resposta": tools.current_time()})

    return jsonify({"resposta": f"Recebi: {texto}. Conecte ao Gemini para comandos livres."})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
