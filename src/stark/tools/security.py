"""Regras de seguranca compartilhadas pelas ferramentas do Stark (multiplataforma)."""

from __future__ import annotations

import logging
import os
import re
import sys
import unicodedata
from collections.abc import Callable
from pathlib import Path, PureWindowsPath

logger = logging.getLogger(__name__)

# O proprio Stark e processos criticos do Windows, Linux e macOS.
PROTECTED_PROCESSES: frozenset[str] = frozenset(
    {
        # Stark
        "stark.exe",
        "stark",
        # Windows
        "system",
        "smss.exe",
        "csrss.exe",
        "wininit.exe",
        "services.exe",
        "lsass.exe",
        "winlogon.exe",
        "svchost.exe",
        "explorer.exe",
        "dwm.exe",
        "fontdrvhost.exe",
        "audiodg.exe",
        "registry",
        "memory compression",
        "spoolsv.exe",
        "taskmgr.exe",
        "securityhealthservice.exe",
        "msmpeng.exe",
        "sihost.exe",
        "ctfmon.exe",
        # Linux
        "systemd",
        "init",
        "kthreadd",
        "dbus-daemon",
        "xorg",
        "xwayland",
        "wayland",
        "gnome-shell",
        "plasmashell",
        "pipewire",
        "pulseaudio",
        "sshd",
        "networkmanager",
        # macOS
        "launchd",
        "kernel_task",
        "windowserver",
        "loginwindow",
        "finder",
        "dock",
        "systemuiserver",
        "coreaudiod",
        "cfprefsd",
        "mds",
        "notifyd",
        "securityd",
    }
)

EXECUTABLE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".exe", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse",
        ".wsf", ".wsh", ".msi", ".msp", ".scr", ".com", ".pif", ".hta", ".lnk",
        ".reg", ".dll", ".sys", ".drv", ".jar", ".py", ".pyw",
        ".sh", ".bash", ".zsh", ".fish", ".command", ".run",
        ".app", ".dmg", ".pkg", ".deb", ".rpm", ".appimage",
    }
)

OPENABLE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".csv",
        ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp", ".epub", ".log",
        ".json", ".yaml", ".yml", ".toml", ".xml", ".ini",
        ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic",
        ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma",
        ".mp4", ".m4v", ".mkv", ".avi", ".mov", ".wmv", ".webm",
        ".zip",
    }
)

EXTENSION_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({".txt", ".md", ".rtf", ".doc", ".docx", ".odt", ".pdf", ".csv", ".log", ".epub"}),
    frozenset({".xls", ".xlsx", ".ods", ".csv"}),
    frozenset({".ppt", ".pptx", ".odp"}),
    frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic"}),
    frozenset({".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"}),
    frozenset({".mp4", ".m4v", ".mkv", ".avi", ".mov", ".wmv", ".webm"}),
    frozenset({".json", ".yaml", ".yml", ".xml", ".toml", ".ini"}),
    frozenset({".zip", ".tar", ".gz", ".7z", ".rar"}),
)

SECRET_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
        "authorized_keys",
        "credentials.json",
        "client_secret.json",
        "token.json",
        "service_account.json",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        ".netrc",
        "_netrc",
        ".npmrc",
        ".pypirc",
        ".git-credentials",
        "master.key",
        "wallet.dat",
        "login data",
        "cookies",
    }
)

SECRET_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pem", ".key", ".pfx", ".p12", ".p8", ".ppk",
        ".kdbx", ".kdb", ".jks", ".keystore", ".ovpn",
    }
)

_SECRET_DIRS: frozenset[str] = frozenset({".ssh", ".gnupg", ".aws", ".kube", ".azure"})

MSG_REDE = "Senhor, não mexo em pastas de rede nem em caminhos especiais do sistema."
MSG_NOME = "Senhor, esse nome ou caminho de arquivo não é seguro."
MSG_OUTROS_DRIVES = "Acesso a outros discos (como D: ou pendrive) está desligado nas permissões."
_ONEDRIVE_VARS: tuple[str, ...] = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")

_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_WIN_RESERVED_RE = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$", re.IGNORECASE)
_BAD_SEG_CHARS_RE = re.compile(r'[<>:"|?*]')
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f]")

_ENGLISH_ALIASES: dict[str, str] = {
    "desktop": "area de trabalho",
    "documents": "documentos",
    "pictures": "imagens",
    "music": "musicas",
}


class CaminhoRecusado(ValueError):
    """Caminho recusado por seguranca."""


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower().strip())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def suffix_of(path: Path | str) -> str:
    name = PureWindowsPath(str(path)).name.rstrip(" .")
    return PureWindowsPath(name).suffix.lower() if name else ""


def _ext_only(value: str) -> str:
    raw = str(value).strip().rstrip(" .").lower()
    if not raw:
        return ""
    if raw.startswith(".") and "/" not in raw and "\\" not in raw and raw.count(".") == 1:
        return raw
    return suffix_of(raw)


def _split_parts_any(path: Path | str) -> list[str]:
    raw = str(path).replace("\\", "/")
    return [p for p in raw.split("/") if p]


def is_secret(path: Path | str) -> bool:
    """True para arquivos e diretorios de credenciais/chaves."""
    parts = _split_parts_any(path)
    if any(p.rstrip(" .").lower() in _SECRET_DIRS for p in parts):
        return True
    name = PureWindowsPath(str(path)).name.rstrip(" .").lower()
    if not name:
        return False
    if name in SECRET_NAMES or name == ".env" or name.startswith(".env."):
        return True
    return suffix_of(name) in SECRET_EXTENSIONS


def same_extension_family(old: str, new: str) -> bool:
    """Permite manter a mesma extensao ou trocar dentro da mesma familia segura."""
    old_ext = _ext_only(old)
    new_ext = _ext_only(new)
    if old_ext == new_ext:
        return True
    if new_ext in EXECUTABLE_EXTENSIONS or new_ext in SECRET_EXTENSIONS:
        return False
    if not old_ext or not new_ext:
        return False
    return any(old_ext in grp and new_ext in grp for grp in EXTENSION_GROUPS)


def check_syntax(path: Path | str) -> None:
    """Rejeita rede/UNC, device paths, ADS, nomes reservados e caracteres invalidos."""
    raw = str(path)
    if not raw or not raw.strip():
        raise CaminhoRecusado(MSG_NOME)
    if _CTRL_CHARS_RE.search(raw):
        raise CaminhoRecusado(MSG_NOME)

    # Caminhos de rede UNC e caminhos estendidos/dispositivo (\\?\ , \\.\ , //server/share).
    if raw.startswith(("\\\\", "//")):
        raise CaminhoRecusado(MSG_REDE)

    rest = raw
    if _WIN_DRIVE_RE.match(raw):
        if os.name != "nt":
            raise CaminhoRecusado(MSG_NOME)
        rest = raw[2:]

    for seg in re.split(r"[\\/]+", rest):
        if not seg or seg in (".", ".."):
            continue
        if _BAD_SEG_CHARS_RE.search(seg):
            raise CaminhoRecusado(MSG_NOME)
        if seg.endswith((" ", ".")):
            raise CaminhoRecusado(MSG_NOME)
        if _WIN_RESERVED_RE.match(seg.rstrip(" .")):
            raise CaminhoRecusado(MSG_NOME)


def _safe_resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return path.absolute()


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _os_protected_candidates() -> list[Path]:
    if os.name == "nt":
        candidatos: list[Path] = []
        for var in ("WINDIR", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
            val = os.environ.get(var, "").strip()
            if val:
                candidatos.append(Path(val))
        sys_drive = os.environ.get("SystemDrive", "C:").strip() or "C:"
        candidatos.extend(
            [
                Path(f"{sys_drive}\\System Volume Information"),
                Path(f"{sys_drive}\\$Recycle.Bin"),
            ]
        )
        return candidatos
    if sys.platform == "darwin":
        return [
            Path(p)
            for p in ("/System/Library", "/Library", "/bin", "/sbin", "/usr", "/etc", "/private/etc")
        ]
    return [
        Path(p)
        for p in ("/bin", "/sbin", "/usr", "/etc", "/boot", "/lib", "/lib64", "/proc", "/sys", "/dev", "/root")
    ]


class PathGuard:
    """Traduz caminhos falados em ``Path`` aplicando permissoes e protecoes."""

    def __init__(
        self,
        project_root: Path,
        home: Path | None = None,
        extra_protected: list[Path] | None = None,
        outros_drives: Callable[[], bool] | None = None,
    ) -> None:
        self._project_root = Path(project_root)
        self._home = Path(home) if home is not None else Path.home()
        self._home_res = _safe_resolve(self._home)
        self._outros_drives = outros_drives

        self._pessoais = [self._home, self._home / "OneDrive"]
        if home is None:
            for nome in _ONEDRIVE_VARS:
                valor = os.environ.get(nome, "").strip()
                if (
                    valor
                    and not valor.startswith(("\\\\", "//"))
                    and not Path(valor).drive.startswith("\\\\")
                    and Path(valor).is_absolute()
                ):
                    self._pessoais.append(Path(valor))

        self._protected: list[Path] = [_safe_resolve(self._project_root)]
        for p in extra_protected or []:
            self._protected.append(_safe_resolve(Path(p)))

        if home is None:
            try:
                from stark.armazenamento import pasta_usuario

                self._protected.append(_safe_resolve(pasta_usuario()))
            except Exception:  # noqa: BLE001
                logger.debug("nao consegui adicionar pasta_usuario a protected_folders", exc_info=True)
            for cand in _os_protected_candidates():
                res = _safe_resolve(cand)
                if not _is_within(self._home_res, res):
                    self._protected.append(res)

        # Remove duplicatas preservando ordem.
        vistos: set[str] = set()
        unicos: list[Path] = []
        for p in self._protected:
            chave = str(p).lower() if os.name == "nt" else str(p)
            if chave not in vistos:
                vistos.add(chave)
                unicos.append(p)
        self._protected = unicos

    @property
    def project_root(self) -> Path:
        return self._project_root

    @property
    def home(self) -> Path:
        return self._home

    @property
    def protected_folders(self) -> list[Path]:
        return list(self._protected)

    @property
    def personal_roots(self) -> list[Path]:
        return list(self._pessoais)

    def outros_drives_ligado(self) -> bool:
        if self._outros_drives is None:
            return False
        try:
            return self._outros_drives() is True
        except Exception:  # noqa: BLE001 - falha ao ler permissao = desligado
            logger.warning("nao consegui ler permissao outros_drives; mantendo desligado")
            return False

    def is_other_drive(self, path: Path) -> bool:
        """Detecta caminhos fora da unidade principal do usuario (Windows/Linux/macOS)."""
        res = _safe_resolve(path)
        if os.name == "nt":
            drive = res.drive
            if not drive:
                return False
            if drive.startswith("\\\\"):
                return True
            home_drive = self._home_res.drive
            return bool(home_drive) and drive.upper() != home_drive.upper()

        partes = res.parts
        if sys.platform == "darwin":
            return (
                len(partes) >= 2
                and partes[0] == "/"
                and partes[1] == "Volumes"
                and not (len(self._home_res.parts) >= 3 and self._home_res.parts[:3] == partes[:3])
            )
        if len(partes) >= 2 and partes[0] == "/" and partes[1] in ("mnt", "media"):
            return not (len(self._home_res.parts) >= 3 and self._home_res.parts[:3] == partes[:3])
        if len(partes) >= 3 and partes[0] == "/" and partes[1] == "run" and partes[2] == "media":
            return not (len(self._home_res.parts) >= 4 and self._home_res.parts[:4] == partes[:4])
        return False

    def is_personal(self, path: Path) -> bool:
        res = _safe_resolve(path)
        return any(_is_within(res, _safe_resolve(root)) for root in self._pessoais)

    def _checar_disco(self, path: Path) -> Path:
        res = _safe_resolve(path)
        if os.name == "nt" and res.drive.startswith("\\\\"):
            raise CaminhoRecusado(MSG_REDE)
        if self._outros_drives is not None and not self.is_personal(res) and not self.outros_drives_ligado():
            raise CaminhoRecusado(MSG_OUTROS_DRIVES)
        return res

    def _documents_candidates(self) -> list[Path]:
        home = self._home
        return [
            home / "OneDrive" / "Documentos",
            home / "OneDrive" / "Documents",
            home / "Documentos",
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
            "downloads": [home / "Transferências", home / "Downloads"],
            "imagens": [
                home / "OneDrive" / "Imagens",
                home / "OneDrive" / "Pictures",
                home / "Pictures",
                home / "Imagens",
            ],
            "musicas": [home / "Músicas", home / "Music"],
            "videos": [home / "Vídeos", home / "Videos"],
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
        res = _safe_resolve(path)
        if res.anchor and res == Path(res.anchor):
            return True
        return any(res == _safe_resolve(root) for root in self.user_roots())

    def contains_protected(self, path: Path) -> bool:
        res = _safe_resolve(path)
        if self.is_protected(res):
            return True
        return any(res in prot.parents for prot in self._protected)

    def resolve(self, text: str, base: Path | None = None) -> Path:
        raw = str(text).strip().strip('"').strip()
        check_syntax(raw)

        if not raw.startswith(("/", "\\")) and not _WIN_DRIVE_RE.match(raw):
            parts = [p for p in re.split(r"[\\/]+", raw) if p]
            if parts:
                first_norm = normalize(parts[0])
                alias = _ENGLISH_ALIASES.get(first_norm, first_norm)
                folders = self.user_folders()
                if alias in folders:
                    folder = folders[alias]
                    rest = parts[1:]
                    candidate = folder.joinpath(*rest) if rest else folder
                    return self._checar_disco(candidate)

        if os.name == "nt" and len(raw) == 2 and raw[1] == ":":
            raw += "\\"
        path = Path(os.path.expanduser(raw)) if raw.startswith("~") else Path(raw)
        if base is not None and not path.is_absolute() and not path.anchor:
            path = Path(base) / path
        return self._checar_disco(path)

    def is_protected(self, path: Path) -> bool:
        res = _safe_resolve(path)
        if is_secret(path) or is_secret(res):
            return True
        if res.anchor and res == Path(res.anchor):
            return True
        return any(_is_within(res, prot) for prot in self._protected)