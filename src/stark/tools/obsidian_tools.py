"""Ferramentas de integracao com o cofre do Obsidian (multiplataforma).

O caminho do cofre e resolvido nesta ordem:
1. Argumento ``vault_path`` passado para ``ObsidianTools``;
2. Variavel de ambiente ``STARK_OBSIDIAN_VAULT``;
3. Primeira pasta existente entre os caminhos padrao (no Windows, ``E:\\Cérebro``
   continua em primeiro para manter compatibilidade; em Linux/macOS/Windows novo,
   procura em ``~/Documents/Cérebro``, ``~/Documentos/Cérebro``, ``~/Cérebro`` etc.).

As permissoes ``arquivos`` (``ler``/``ler_gravar``) sao checadas no ``ToolRegistry``
(``permissoes.py``). A seguranca de caminhos, segredos, pastas protegidas e
``outros_drives`` e delegada ao ``PathGuard`` (``security.py``).
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

from stark.tools import permissoes
from stark.tools.security import (
    MSG_OUTROS_DRIVES,
    MSG_REDE,
    CaminhoRecusado,
    PathGuard,
    check_syntax,
)

logger = logging.getLogger(__name__)

ENV_OBSIDIAN_VAULT = "STARK_OBSIDIAN_VAULT"
MAX_NOTAS_LISTA = 500
MAX_NOTA_CHARS = 100_000

_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_TAG_SIMPLES_RE = re.compile(r"^[A-Za-zÀ-ÿ0-9_\-/]+$")
_YAML_RESERVADAS: frozenset[str] = frozenset(
    {"true", "false", "null", "yes", "no", "on", "off"}
)


def _candidatos_padrao() -> tuple[Path, ...]:
    home = Path.home()
    base = (
        home / "Documents" / "Cérebro",
        home / "Documentos" / "Cérebro",
        home / "Cérebro",
        home / "Documents" / "Obsidian",
        home / "Obsidian",
    )
    if os.name == "nt":
        return (Path(r"E:\Cérebro"), *base)
    return base


def resolver_cofre(explicit: str | Path | None = None) -> Path:
    """Resolve o caminho do cofre do Obsidian para Windows, Linux ou macOS."""
    if explicit is not None and str(explicit).strip():
        return Path(explicit).expanduser()
    env_val = os.environ.get(ENV_OBSIDIAN_VAULT, "").strip()
    if env_val:
        return Path(env_val).expanduser()
    for candidato in _candidatos_padrao():
        try:
            if candidato.is_dir():
                return candidato
        except OSError:
            continue
    return Path.home() / "Documents" / "Cérebro"


# Mantido para compatibilidade com codigo externo que leia a constante do modulo.
VAULT_PATH = resolver_cofre()


def _permissoes_padrao() -> Mapping[str, Any]:
    from stark.ui import preferencias

    return preferencias.carregar_permissoes()


def _normalizar_relativo(raw: str) -> str | None:
    if not isinstance(raw, str):
        return None
    limpo = raw.strip().replace("\\", "/")
    if "\x00" in limpo:
        return None
    if not limpo:
        return ""
    if limpo.startswith("/") or _WIN_DRIVE_RE.match(limpo) or Path(raw.strip()).is_absolute():
        return None
    return limpo


def _formatar_tags_yaml(tags: str) -> str:
    if not isinstance(tags, str) or not tags.strip():
        return "[]"
    itens: list[str] = []
    for bruto in tags.split(","):
        tag = re.sub(r"[\r\n\t]+", " ", bruto).strip()
        if not tag:
            continue
        if _TAG_SIMPLES_RE.match(tag) and tag.lower() not in _YAML_RESERVADAS:
            itens.append(tag)
        else:
            itens.append(json.dumps(tag, ensure_ascii=False))
    return "[" + ", ".join(itens) + "]"


class ObsidianTools:
    """Le e cria notas .md no cofre do Obsidian configurado."""

    TOOL_NAMES: tuple[str, ...] = (
        "listar_notas_obsidian",
        "ler_nota_obsidian",
        "criar_nota_obsidian",
    )

    def __init__(
        self,
        guard: PathGuard | None = None,
        permissoes_atuais: Callable[[], Mapping[str, Any]] | None = None,
        vault_path: str | Path | None = None,
    ) -> None:
        self._guard = guard
        self._fallback_guard: PathGuard | None = None
        self._permissoes_atuais = permissoes_atuais
        self._vault_explicit = vault_path

    def _vault_path(self) -> Path:
        return resolver_cofre(self._vault_explicit)

    def _permite_outros_drives(self) -> bool:
        permitido = True
        tem_fonte = False
        if self._guard is not None:
            tem_fonte = True
            permitido = permitido and self._guard.outros_drives_ligado()
        if self._permissoes_atuais is not None:
            tem_fonte = True
            try:
                permitido = permitido and permissoes.outros_drives(self._permissoes_atuais())
            except Exception:  # noqa: BLE001 - falha ao ler permissao = desligado
                logger.warning("nao consegui ler permissoes no ObsidianTools; negando outros discos")
                return False
        if tem_fonte:
            return permitido
        try:
            return permissoes.outros_drives(_permissoes_padrao())
        except Exception:  # noqa: BLE001 - falha ao ler permissao = desligado
            logger.warning("nao consegui ler permissoes no ObsidianTools; negando outros discos")
            return False

    def _obter_guard(self) -> PathGuard:
        if self._guard is not None:
            return self._guard
        if self._fallback_guard is None:
            try:
                from stark import config

                raiz = config.raiz_projeto()
            except Exception:  # noqa: BLE001
                raiz = Path(__file__).resolve().parents[3]
            self._fallback_guard = PathGuard(
                project_root=raiz,
                outros_drives=self._permite_outros_drives,
            )
        return self._fallback_guard

    def _checar_disco(self, guard: PathGuard, caminho: Path, permite_outros: bool) -> str | None:
        if os.name == "nt" and caminho.drive.startswith("\\\\"):
            return MSG_REDE
        if guard.is_other_drive(caminho) and not guard.is_personal(caminho) and not permite_outros:
            return MSG_OUTROS_DRIVES
        return None

    def _resolver_no_cofre(
        self,
        raw: str,
        *,
        exigir_arquivo: bool,
        adicionar_md: bool,
    ) -> tuple[Path, Path, str, Path, PathGuard] | str:
        raw_vault = self._vault_path().expanduser()
        try:
            check_syntax(str(raw_vault))
        except CaminhoRecusado as erro:
            return str(erro)

        try:
            vault_root = raw_vault.resolve()
        except OSError as erro:
            return f"ERRO: caminho do cofre inválido ({type(erro).__name__})."

        guard = self._obter_guard()
        permite_outros = self._permite_outros_drives()

        msg_disco = self._checar_disco(guard, vault_root, permite_outros)
        if msg_disco is not None:
            return msg_disco

        if guard.is_protected(raw_vault) or guard.is_protected(vault_root):
            return "Caminho inválido: o cofre não pode apontar para uma pasta protegida ou do Stark."

        if not vault_root.exists() or not vault_root.is_dir():
            return (
                f"Cofre do Obsidian não encontrado em {vault_root}. "
                f"Defina {ENV_OBSIDIAN_VAULT} com o caminho do seu cofre."
            )

        rel_limpo = _normalizar_relativo(raw)
        if rel_limpo is None:
            return "Caminho inválido: fora do cofre do Obsidian."

        if exigir_arquivo and not rel_limpo:
            return "Informe o caminho da nota dentro do cofre."

        if adicionar_md:
            if rel_limpo.endswith("/"):
                return "Informe o nome da nota dentro do cofre."
            if not rel_limpo.lower().endswith(".md"):
                rel_limpo += ".md"

        if rel_limpo:
            try:
                check_syntax(rel_limpo)
            except CaminhoRecusado as erro:
                return str(erro)

        raw_alvo = vault_root if not rel_limpo else (vault_root / rel_limpo)
        try:
            alvo = vault_root if not rel_limpo else raw_alvo.resolve()
        except OSError:
            return "Caminho inválido: fora do cofre do Obsidian."

        dentro = vault_root in alvo.parents if exigir_arquivo else (
            alvo == vault_root or vault_root in alvo.parents
        )
        if not dentro:
            return "Caminho inválido: fora do cofre do Obsidian."

        rel = alvo.relative_to(vault_root)
        if any(part.lower() == ".obsidian" for part in rel.parts):
            return "Caminho inválido: não é permitido acessar a pasta .obsidian."

        msg_disco_alvo = self._checar_disco(guard, alvo, permite_outros)
        if msg_disco_alvo is not None:
            return msg_disco_alvo

        if guard.is_protected(raw_alvo) or guard.is_protected(alvo):
            return "Caminho inválido: arquivo ou pasta protegida."

        return vault_root, alvo, rel.as_posix(), raw_alvo, guard

    def listar_notas_obsidian(self, pasta: str = "") -> str:
        """Lista as notas .md do cofre do Obsidian (ou de uma subpasta).

        Args:
            pasta: subpasta opcional dentro do cofre (ex.: "00 - Inbox" ou "01 - Faculdade (ADS)").
        """
        resolvido = self._resolver_no_cofre(pasta, exigir_arquivo=False, adicionar_md=False)
        if isinstance(resolvido, str):
            return resolvido
        vault_root, alvo, rel_posix, _raw_alvo, guard = resolvido

        if not alvo.exists() or not alvo.is_dir():
            return f"Pasta não encontrada no cofre: {rel_posix if pasta.strip() else 'raiz'}"

        permite_outros = self._permite_outros_drives()
        notas: list[str] = []
        truncado = False
        try:
            for p in alvo.rglob("*.md"):
                try:
                    p_res = p.resolve()
                except OSError:
                    continue
                if vault_root not in p_res.parents:
                    continue
                rel = p_res.relative_to(vault_root)
                if any(part.lower() == ".obsidian" for part in rel.parts):
                    continue
                if guard.is_protected(p) or guard.is_protected(p_res):
                    continue
                if self._checar_disco(guard, p_res, permite_outros) is not None:
                    continue
                if p_res.suffix.lower() != ".md" or not p_res.is_file():
                    continue
                notas.append(rel.as_posix())
        except OSError as erro:
            return f"ERRO: não consegui listar o cofre ({type(erro).__name__})."

        notas.sort()
        if len(notas) > MAX_NOTAS_LISTA:
            notas = notas[:MAX_NOTAS_LISTA]
            truncado = True
        if not notas:
            return "Nenhuma nota encontrada."

        extra = (
            f"\n... (mostrando as primeiras {MAX_NOTAS_LISTA} notas)"
            if truncado
            else ""
        )
        return "Notas encontradas no cofre:\n" + "\n".join(f"- {n}" for n in notas) + extra

    def ler_nota_obsidian(self, caminho_relativo: str) -> str:
        """Lê o conteúdo de uma nota .md no cofre do Obsidian.

        Args:
            caminho_relativo: caminho da nota dentro do cofre (ex.: "GEMINI.md" ou "00 - Inbox/ideia.md").
        """
        resolvido = self._resolver_no_cofre(
            caminho_relativo, exigir_arquivo=True, adicionar_md=True
        )
        if isinstance(resolvido, str):
            return resolvido
        _, arquivo, rel_posix, _raw_alvo, _guard = resolvido

        if arquivo.suffix.lower() != ".md":
            return "Apenas notas .md são permitidas."
        if not arquivo.exists():
            return f"Nota não encontrada: {rel_posix}"
        if not arquivo.is_file():
            return f"Caminho não é uma nota: {rel_posix}"

        try:
            with arquivo.open("r", encoding="utf-8", errors="replace") as fh:
                conteudo = fh.read(MAX_NOTA_CHARS + 1)
        except OSError as erro:
            return f"ERRO: não consegui ler a nota ({type(erro).__name__})."

        if len(conteudo) > MAX_NOTA_CHARS:
            return (
                conteudo[:MAX_NOTA_CHARS]
                + f"\n\n... (nota truncada em {MAX_NOTA_CHARS} caracteres)"
            )
        return conteudo

    def criar_nota_obsidian(
        self,
        caminho_relativo: str,
        conteudo: str,
        tags: str = "",
        sobrescrever: bool = False,
    ) -> str:
        """Cria uma nova nota .md no cofre do Obsidian com cabeçalho YAML.

        Args:
            caminho_relativo: caminho onde salvar (ex.: "00 - Inbox/ideia-video.md").
            conteudo: texto em Markdown que será salvo na nota.
            tags: tags separadas por vírgula (opcional, ex.: "ideia, reels").
            sobrescrever: mantenha False para não apagar uma nota já existente.
        """
        if not isinstance(conteudo, str):
            return "Conteúdo inválido para a nota."

        resolvido = self._resolver_no_cofre(
            caminho_relativo, exigir_arquivo=True, adicionar_md=True
        )
        if isinstance(resolvido, str):
            return resolvido
        _, arquivo, rel_posix, raw_alvo, _guard = resolvido

        if arquivo.suffix.lower() != ".md":
            return "Apenas notas .md são permitidas."

        if raw_alvo.is_symlink():
            return f"Caminho inválido: não é permitido gravar através de link simbólico ({rel_posix})."

        if (arquivo.exists() or arquivo.is_symlink()) and not sobrescrever:
            return (
                f"A nota já existe: {rel_posix}. "
                "Use outro nome ou confirme explicitamente que deseja sobrescrever."
            )

        ja_existia = arquivo.exists()
        cabecalho = (
            f"---\n"
            f"criado: {date.today().isoformat()}\n"
            f"tags: {_formatar_tags_yaml(tags)}\n"
            f"status: ativo\n"
            f"---\n\n"
        )
        try:
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text(cabecalho + conteudo, encoding="utf-8")
        except OSError as erro:
            return f"ERRO: não consegui salvar a nota ({type(erro).__name__})."

        if ja_existia:
            return f"Nota atualizada com sucesso em {rel_posix}."
        return f"Nota criada com sucesso em {rel_posix}."