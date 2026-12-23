import os
import requests

def _carregar_env() -> None:
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(caminho):
        return
    with open(caminho, "r", encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            chave, valor = linha.split("=", 1)
            os.environ.setdefault(chave.strip(), valor.strip())

def perguntar_ia(mensagens: list[dict[str, str]], system_prompt: str) -> str:
    _carregar_env()
    provedor = os.getenv("PROVEDOR_IA", "ollama").strip().lower()

    if provedor == "gemini":
        chave = os.getenv("GEMINI_API_KEY", "")
        if not chave or "COLE_SUA_CHAVE" in chave:
            return "Chave do Gemini não configurada no arquivo .env."
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={chave}"
        contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in mensagens
            if m["role"] != "system"
        ]
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"maxOutputTokens": 120, "temperature": 0.4},
        }
        r = requests.post(url, json=payload, timeout=30)
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()

    if provedor == "claude":
        chave = os.getenv("ANTHROPIC_API_KEY", "")
        if not chave or "COLE_SUA_CHAVE" in chave:
            return "Chave do Claude não configurada no arquivo .env."
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": chave,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        msgs = [m for m in mensagens if m["role"] != "system"]
        payload = {
            "model": "claude-3-5-sonnet-latest",
            "max_tokens": 120,
            "system": system_prompt,
            "messages": msgs,
        }
        r = requests.post(url, headers=headers, json=payload, timeout=30)
        r.raise_for_status()
        return r.json()["content"][0]["text"].strip()

    if provedor == "nvidia":
        chave = os.getenv("NVIDIA_API_KEY", "")
        if not chave or "COLE_SUA_CHAVE" in chave:
            return "Chave da NVIDIA não configurada no arquivo .env."
        url = "https://integrate.api.nvidia.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {chave}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": "meta/llama-3.1-8b-instruct",
            "messages": mensagens,
            "max_tokens": 120,
            "temperature": 0.4,
        }
        r = requests.post(url, headers=headers, json=payload, timeout=30)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()

    # Padrão: Ollama local
    payload = {
        "model": "qwen2.5:1.5b",
        "messages": mensagens,
        "stream": False,
        "keep_alive": "60m",
        "options": {"num_predict": 60, "num_ctx": 1024, "temperature": 0.4},
    }
    r = requests.post("http://localhost:11434/api/chat", json=payload, timeout=60)
    r.raise_for_status()
    return r.json().get("message", {}).get("content", "").strip()
