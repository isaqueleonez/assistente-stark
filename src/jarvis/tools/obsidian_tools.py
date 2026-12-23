"""Ferramentas de integracao com o cofre do Obsidian (E:\\Cérebro)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

VAULT_PATH = Path(r"E:\Cérebro")


class ObsidianTools:
    """Le e cria notas diretamente no cofre do Obsidian (E:\\Cérebro)."""

    TOOL_NAMES: tuple[str, ...] = (
        "listar_notas_obsidian",
        "ler_nota_obsidian",
        "criar_nota_obsidian",
    )

    def listar_notas_obsidian(self, pasta: str = "") -> str:
        """Lista todas as notas .md do cofre Cérebro no Obsidian (ou de uma subpasta).

        Args:
            pasta: subpasta opcional dentro do cofre (ex.: "00 - Inbox" ou "01 - Faculdade (ADS)").
        """
        alvo = VAULT_PATH / pasta
        if not alvo.exists():
            return f"Pasta não encontrada no cofre: {pasta or 'raiz'}"
        notas = sorted(
            str(p.relative_to(VAULT_PATH))
            for p in alvo.rglob("*.md")
            if ".obsidian" not in p.parts
        )
        if not notas:
            return "Nenhuma nota encontrada."
        return "Notas encontradas no Cérebro:\n" + "\n".join(f"- {n}" for n in notas)

    def ler_nota_obsidian(self, caminho_relativo: str) -> str:
        """Lê o conteúdo de uma nota no cofre Cérebro (Obsidian).

        Args:
            caminho_relativo: caminho da nota dentro do cofre (ex.: "GEMINI.md" ou "00 - Inbox/ideia.md").
        """
        if not caminho_relativo.endswith(".md"):
            caminho_relativo += ".md"
        arquivo = (VAULT_PATH / caminho_relativo).resolve()
        if VAULT_PATH.resolve() not in arquivo.parents and arquivo != VAULT_PATH.resolve():
            return "Caminho inválido: fora do cofre E:\\Cérebro."
        if not arquivo.exists():
            return f"Nota não encontrada: {caminho_relativo}"
        return arquivo.read_text(encoding="utf-8")

    def criar_nota_obsidian(
        self, caminho_relativo: str, conteudo: str, tags: str = ""
    ) -> str:
        """Cria uma nova nota .md no cofre Cérebro seguindo o padrão YAML do GEMINI.md.

        Args:
            caminho_relativo: caminho onde salvar (ex.: "00 - Inbox/ideia-video.md").
            conteudo: texto em Markdown que será salvo na nota.
            tags: tags separadas por vírgula (opcional, ex.: "ideia, reels").
        """
        if not caminho_relativo.endswith(".md"):
            caminho_relativo += ".md"
        arquivo = (VAULT_PATH / caminho_relativo).resolve()
        if VAULT_PATH.resolve() not in arquivo.parents:
            return "Caminho inválido: fora do cofre E:\\Cérebro."

        arquivo.parent.mkdir(parents=True, exist_ok=True)
        cabecalho = (
            f"---\n"
            f"criado: {date.today().isoformat()}\n"
            f"tags: [{tags}]\n"
            f"status: ativo\n"
            f"---\n\n"
        )
        arquivo.write_text(cabecalho + conteudo, encoding="utf-8")
        return f"Nota criada com sucesso em {caminho_relativo}."