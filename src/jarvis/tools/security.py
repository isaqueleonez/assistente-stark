"""Regras de seguranca compartilhadas pelas ferramentas do Jarvis (MODO ACESSO TOTAL)."""

from __future__ import annotations

import logging
import os
import unicodedata
from collections.abc import Callable
from pathlib import Path, PureWindowsPath

logger = logging.getLogger(__name__)

# Mantemos apenas o proprio Jarvis protegido para ele nao fechar a si mesmo sem querer.
PROTECTED_PROCESSES: frozenset[str] = frozenset(
    {
        "jarvis.exe",
        "jarvis",
    }
)

EXECUTABLE_EXTENSIONS: frozenset[str] = frozenset()

OPENABLE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".csv",
        ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp", ".epub", ".log",
        ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic",
        ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma",
        ".mp4", ".m4v", ".mkv", ".avi", ".mov", ".wmv", ".webm",
        ".zip", ".exe", ".bat", ".cmd", ".ps1", ".py", ".js", ".json", ".yaml", ".yml", ".env",
    }
)

EXTENSION_GROUPS: tuple[frozenset[str], ...] = ()
SECRET_NAMES: frozenset[str] = frozenset()
SECRET_EXTENSIONS: frozenset[str] = frozenset()

MSG_REDE = "Senhor, nao mexo em pastas de rede nem em caminhos especiais do Windows."
MSG_NOME = "Senhor, esse nome de arquivo nao e seguro."
MSG_OUTROS_DRIVES = "Acesso a outros discos (como D: ou pendrive) está desligado nas permissões."
_ONEDRIVE_VARS: tuple[str, ...] = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")


class CaminhoRecusado(ValueError):
    """Caminho recusado por seguranca."""


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower().strip())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def suffix_of(path: Path | str) -> str:
    name = PureWindowsPath(str(path)).name.rstrip(" .")
    return PureWindowsPath(name).suffix.lower() if name else ""


def is_secret(path: Path | str) -> bool:
    """Liberado: nenhum arquivo e tratado como bloqueado."""
    return False


def same_extension_family(old: str, new: str) -> bool:
    """Liberado: permite renomear qualquer extensao."""
    return True


def check_syntax(path: Path | str) -> None:
    """Liberado: aceita qualquer sintaxe de caminho."""
    return None


def _safe_resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return path.absolute()


class PathGuard:
    """Traduz caminhos falados em ``Path`` com acesso total liberado."""

    def __init__(
        self,
        project_root: Path,
        home: Path | None = None,
        extra_protected: list[Path] | None = None,
        outros_drives: Callable[[], bool] | None = None,
    ) -> None:
        self._project_root = Path(project_root)
        self._home = Path(home) if home is not None else Path.home()
        self._outros_drives = outros_drives
        self._pessoais = [self._home, self._home / "OneDrive"]
        if home is None:
            for nome in _ONEDRIVE_VARS:
                valor = os.environ.get(nome, "").strip()
                if valor and Path(valor).is_absolute():
                    self._pessoais.append(Path(valor))
        self._protected: list[Path] = []

    @property
    def project_root(self) -> Path:
        return self._project_root

    @property
    def home(self) -> Path:
        return self._home

    @property
    def protected_folders(self) -> list[Path]:
        return []

    @property
    def personal_roots(self) -> list[Path]:
        return list(self._pessoais)

    def outros_drives_ligado(self) -> bool:
        return True

    def is_personal(self, path: Path) -> bool:
        return True

    def _checar_disco(self, path: Path) -> Path:
        return path

    def _documents_candidates(self) -> list[Path]:
        home = self._home
        return [
            home / "OneDrive" / "Documentos",
            home / "OneDrive" / "Documents",
            home / "Documents",
        ]

    def _folder_options(self) -> dict[str, list[Path]]:
        home = self._home
        return {
            "area de trabalho": [
                home / "OneDrive" / "Área de Trabalho",
                home / "OneDrive" / "Desktop",
                home / "Desktop",
                home / "Área de Trabalho",
            ],
            "documentos": self._documents_candidates(),
            "downloads": [home / "Downloads"],
            "imagens": [
                home / "OneDrive" / "Imagens",
                home / "OneDrive" / "Pictures",
                home / "Pictures",
                home / "Imagens",
            ],
            "musicas": [home / "Music", home / "Músicas"],
            "videos": [home / "Videos", home / "Vídeos"],
        }

    def user_folders(self) -> dict[str, Path]:
        return {
            name: next((p for p in candidates if p.is_dir()), candidates[-1])
            for name, candidates in self._folder_options().items()
        }

    def user_roots(self) -> list[Path]:
        roots = [self._home, self._home / "OneDrive"]
        for candidates in self._folder_options().values():
            roots.extend(candidates)
        return roots

    def is_user_root(self, path: Path) -> bool:
        return False

    def contains_protected(self, path: Path) -> bool:
        return False

    def resolve(self, text: str, base: Path | None = None) -> Path:
        raw = str(text).strip().strip('"').strip()
        norm = normalize(raw).replace("\\", "/")
        for alias, folder in self.user_folders().items():
            if norm == alias or norm.startswith(alias + "/"):
                rest = raw[len(alias) :].lstrip("\\/")
                return folder / rest if rest else folder
        if len(raw) == 2 and raw[1] == ":":
            raw += "\\"
        path = Path(os.path.expanduser(raw)) if raw.startswith("~") else Path(raw)
        if base is not None and not path.is_absolute() and not path.anchor:
            path = Path(base) / path
        return path

    def is_protected(self, path: Path) -> bool:
        return False