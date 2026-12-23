from pathlib import Path
from datetime import datetime

VAULT_LOCAL = Path(r"E:\Cérebro")
VAULT_PATH = VAULT_LOCAL if VAULT_LOCAL.exists() else Path.home() / "StarkMemorias"
MEMORIAS_DIR = VAULT_PATH / "Memorias Stark"


def buscar_memorias_obsidian(consulta: str = "", limite: int = 2) -> str:
    if not VAULT_PATH.exists():
        return ""
    termos = [t.lower() for t in consulta.split() if len(t) > 2]
    resultados = []
    for arquivo in VAULT_PATH.rglob("*.md"):
        try:
            conteudo = arquivo.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        texto_busca = (arquivo.name + "\n" + conteudo).lower()
        if not termos or any(t in texto_busca for t in termos):
            resumo = conteudo.strip()[:400]
            resultados.append(f"### {arquivo.name}\n{resumo}")
            if len(resultados) >= limite:
                break
    return "\n\n".join(resultados)


def salvar_memoria_obsidian(titulo: str, conteudo: str) -> str:
    MEMORIAS_DIR.mkdir(parents=True, exist_ok=True)
    data_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    nome_limpo = "".join(c for c in titulo if c.isalnum() or c in " _-").strip()[:40] or "memoria"
    arquivo = MEMORIAS_DIR / f"{nome_limpo}.md"
    entrada = f"\n## {data_str}\n{conteudo.strip()}\n"
    if arquivo.exists():
        with arquivo.open("a", encoding="utf-8") as f:
            f.write(entrada)
    else:
        arquivo.write_text(f"# {titulo}\n{entrada}", encoding="utf-8")
    return str(arquivo)