import os
from pathlib import Path
from datetime import datetime

def _resolver_vault_local() -> Path:
    env = os.getenv("STARK_OBSIDIAN_VAULT", "").strip()
    if env:
        return Path(env).expanduser()
    home = Path.home()
    candidatos = [
        home / "Documents" / "Cérebro",
        home / "Documentos" / "Cérebro",
        home / "Cérebro",
    ]
    if os.name == "nt":
        candidatos.insert(0, Path(r"E:\Cérebro"))
    for pasta in candidatos:
        if pasta.exists():
            return pasta
    return home / "StarkMemorias"


VAULT_LOCAL = Path(r"E:\Cérebro") if os.name == "nt" and Path(r"E:\Cérebro").exists() else Path.home() / "Cérebro"
VAULT_PATH = _resolver_vault_local()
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