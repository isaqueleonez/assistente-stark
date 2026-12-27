from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import unicodedata
from pathlib import Path
from typing import Any

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

PROCESSOS_CRITICOS = {
    "explorer.exe",
    "winlogon.exe",
    "csrss.exe",
    "lsass.exe",
    "services.exe",
    "svchost.exe",
    "system",
    "smss.exe",
    "dwm.exe",
}

APPS_BASE: list[dict[str, Any]] = [
    {"nome": "Calculadora", "alvo": "calc.exe", "processo": "CalculatorApp.exe", "apelidos": ["calc", "calculator"]},
    {"nome": "Bloco de Notas", "alvo": "notepad.exe", "processo": "notepad.exe", "apelidos": ["notepad", "notas do windows"]},
    {"nome": "Explorador de Arquivos", "alvo": "explorer.exe", "processo": "", "apelidos": ["explorer", "arquivos", "pastas"]},
    {"nome": "Prompt de Comando", "alvo": "cmd.exe", "processo": "cmd.exe", "apelidos": ["cmd", "prompt"]},
    {"nome": "PowerShell", "alvo": "powershell.exe", "processo": "powershell.exe", "apelidos": ["terminal", "shell"]},
    {"nome": "Paint", "alvo": "mspaint.exe", "processo": "mspaint.exe", "apelidos": ["mspaint"]},
    {"nome": "Gerenciador de Tarefas", "alvo": "taskmgr.exe", "processo": "Taskmgr.exe", "apelidos": ["taskmgr", "tarefas"]},
    {"nome": "Configurações do Windows", "alvo": "ms-settings:", "processo": "", "apelidos": ["configuracoes", "settings", "ajustes"]},
    {"nome": "Visual Studio Code", "alvo": "code", "processo": "Code.exe", "apelidos": ["vscode", "vs code", "code"]},
    {"nome": "Vivaldi", "alvo": "vivaldi", "processo": "vivaldi.exe", "apelidos": ["navegador vivaldi"]},
    {"nome": "Google Chrome", "alvo": "chrome", "processo": "chrome.exe", "apelidos": ["chrome"]},
    {"nome": "Microsoft Edge", "alvo": "msedge", "processo": "msedge.exe", "apelidos": ["edge"]},
    {"nome": "Spotify", "alvo": "spotify", "processo": "Spotify.exe", "apelidos": ["musica", "spotify"]},
    {"nome": "Discord", "alvo": "discord", "processo": "Discord.exe", "apelidos": ["discord"]},
    {"nome": "Steam", "alvo": "steam", "processo": "steam.exe", "apelidos": ["steam"]},
    {"nome": "Figma", "alvo": "figma", "processo": "Figma.exe", "apelidos": ["figma"]},
]

TERMOS_IGNORAR_LNK = ("uninstall", "desinstalar", "readme", "leiame", "help", "ajuda", "manual", "website", "documentation")


def _normalizar(texto: str) -> str:
    limpo = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    limpo = re.sub(r"[^a-z0-9\s]+", " ", limpo.lower())
    return re.sub(r"\s+", " ", limpo).strip()


def caminho_config_apps() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Stark"
    else:
        base = Path.home() / ".config" / "stark"
    base.mkdir(parents=True, exist_ok=True)
    return base / "apps_config.json"


class GerenciadorApps:
    """Descoberta e controle seguro de aplicativos do Windows (fora do Git)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._manuais: list[dict[str, Any]] = self._carregar_manuais()
        self._apps: list[dict[str, Any]] = []
        self.reescanear()

    def _carregar_manuais(self) -> list[dict[str, Any]]:
        arq = caminho_config_apps()
        if not arq.exists():
            return []
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
            itens = dados.get("apps_manuais", []) if isinstance(dados, dict) else []
            return [dict(x) for x in itens if isinstance(x, dict) and x.get("nome") and x.get("alvo")]
        except (OSError, json.JSONDecodeError):
            return []

    def _salvar_manuais(self) -> Path:
        arq = caminho_config_apps()
        arq.write_text(
            json.dumps({"apps_manuais": self._manuais}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return arq

    def _escanear_menu_iniciar(self) -> list[dict[str, Any]]:
        if os.name != "nt":
            return []
        raizes = [
            Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
            Path(os.environ.get("PROGRAMDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
        ]
        encontrados: list[dict[str, Any]] = []
        vistos: set[str] = set()
        for raiz in raizes:
            if not raiz.exists():
                continue
            try:
                for lnk in raiz.rglob("*.lnk"):
                    nome = lnk.stem.strip()
                    chave = _normalizar(nome)
                    if not chave or chave in vistos:
                        continue
                    if any(t in chave for t in TERMOS_IGNORAR_LNK):
                        continue
                    vistos.add(chave)
                    encontrados.append(
                        {
                            "nome": nome,
                            "alvo": str(lnk),
                            "processo": "",
                            "apelidos": [],
                            "origem": "menu_iniciar",
                        }
                    )
            except OSError:
                continue
        return encontrados

    def reescanear(self) -> int:
        with self._lock:
            catalogo: list[dict[str, Any]] = []
            vistos: set[str] = set()

            for item in self._manuais:
                chave = _normalizar(str(item["nome"]))
                if not chave:
                    continue
                vistos.add(chave)
                catalogo.append(
                    {
                        "nome": str(item["nome"]).strip(),
                        "alvo": str(item["alvo"]).strip(),
                        "processo": str(item.get("processo") or "").strip(),
                        "apelidos": [str(a).strip() for a in item.get("apelidos", []) if str(a).strip()],
                        "origem": "manual",
                    }
                )

            for item in APPS_BASE:
                alvo = str(item["alvo"])
                disponivel = alvo.startswith("ms-settings:") or bool(shutil.which(alvo)) or Path(alvo).exists()
                if not disponivel:
                    continue
                chave = _normalizar(str(item["nome"]))
                if chave in vistos:
                    continue
                vistos.add(chave)
                catalogo.append({**item, "origem": "sistema"})

            for item in self._escanear_menu_iniciar():
                chave = _normalizar(str(item["nome"]))
                if chave in vistos:
                    continue
                vistos.add(chave)
                catalogo.append(item)

            catalogo.sort(key=lambda x: _normalizar(str(x["nome"])))
            self._apps = catalogo
            return len(self._apps)

    def listar(self, filtro: str = "") -> list[dict[str, Any]]:
        termo = _normalizar(filtro)
        with self._lock:
            if not termo:
                return [dict(x) for x in self._apps]
            res: list[dict[str, Any]] = []
            for app in self._apps:
                nomes = [str(app["nome"])] + list(app.get("apelidos", []))
                if any(termo in _normalizar(n) for n in nomes):
                    res.append(dict(app))
            return res

    def adicionar_manual(
        self,
        nome: str,
        alvo: str,
        apelidos: list[str] | None = None,
        processo: str = "",
    ) -> dict[str, Any]:
        nome_limpo = nome.strip()
        alvo_limpo = alvo.strip().strip('"')
        if not nome_limpo or not alvo_limpo:
            raise ValueError("Informe o nome e o caminho/executável do app.")
        novo = {
            "nome": nome_limpo,
            "alvo": alvo_limpo,
            "processo": processo.strip(),
            "apelidos": [a.strip() for a in (apelidos or []) if a.strip()],
        }
        chave_nova = _normalizar(nome_limpo)
        with self._lock:
            self._manuais = [x for x in self._manuais if _normalizar(str(x.get("nome", ""))) != chave_nova]
            self._manuais.append(novo)
            self._salvar_manuais()
        self.reescanear()
        return novo

    def remover_manual(self, nome: str) -> bool:
        chave = _normalizar(nome)
        with self._lock:
            antes = len(self._manuais)
            self._manuais = [x for x in self._manuais if _normalizar(str(x.get("nome", ""))) != chave]
            mudou = len(self._manuais) != antes
            if mudou:
                self._salvar_manuais()
        if mudou:
            self.reescanear()
        return mudou

    def buscar(self, termo: str) -> dict[str, Any] | None:
        q = _normalizar(termo)
        if not q:
            return None
        with self._lock:
            melhor: tuple[int, dict[str, Any]] | None = None
            for app in self._apps:
                candidatos = [str(app["nome"])] + list(app.get("apelidos", []))
                for cand in candidatos:
                    cn = _normalizar(cand)
                    if not cn:
                        continue
                    score = 0
                    if q == cn:
                        score = 100
                    elif len(q) >= 3 and len(cn) >= 3 and (cn.startswith(q) or q.startswith(cn)):
                        score = 80
                    elif len(q) >= 3 and q in cn:
                        score = 60
                    elif (toks := [tok for tok in q.split() if len(tok) >= 2]) and all(tok in cn for tok in toks):
                        score = 50
                    if score and app.get("origem") == "manual":
                        score += 5
                    if score and (melhor is None or score > melhor[0]):
                        melhor = (score, app)
            return dict(melhor[1]) if melhor else None

    def abrir(self, termo: str) -> tuple[bool, str]:
        app = self.buscar(termo)
        if not app:
            if os.name == "nt" and _normalizar(termo) == "spotify":
                try:
                    os.startfile("spotify:")
                    return True, "Abrindo Spotify."
                except OSError:
                    pass
            return False, f"App '{termo}' não encontrado. Abra 'Apps & Skills de Agentes' para adicionar ou ver a lista."
        alvo = str(app["alvo"]).strip()
        nome = str(app["nome"])
        try:
            if os.name == "nt":
                if alvo.startswith("ms-settings:") or alvo.lower().endswith(".lnk") or Path(alvo).exists():
                    os.startfile(alvo)
                else:
                    resolvido = shutil.which(alvo)
                    if not resolvido:
                        return False, f"Executável de '{nome}' não encontrado ({alvo})."
                    if resolvido.lower().endswith((".cmd", ".bat")):
                        subprocess.Popen(
                            ["cmd.exe", "/c", resolvido],
                            shell=False,
                            creationflags=CREATE_NO_WINDOW,
                        )
                    else:
                        subprocess.Popen([resolvido], shell=False)
                return True, f"Abrindo {nome}."
            return False, "Abertura de apps está configurada apenas para Windows."
        except Exception as exc:
            return False, f"Não consegui abrir {nome}: {exc}"

    def fechar(self, termo: str) -> tuple[bool, str]:
        if os.name != "nt":
            return False, "Fechamento de apps está disponível apenas no Windows."
        app = self.buscar(termo)
        if not app:
            return False, f"App '{termo}' não encontrado na lista."
        proc = str(app.get("processo") or "").strip()
        if not proc and str(app.get("alvo", "")).lower().endswith(".exe"):
            proc = Path(str(app["alvo"])).name
        if not proc and _normalizar(str(app.get("nome", ""))) == "spotify":
            proc = "Spotify.exe"
        if not proc:
            return False, f"O app '{app['nome']}' não tem nome de processo definido para fechar com segurança."
        if proc.lower() in PROCESSOS_CRITICOS:
            return False, f"Por segurança, não fecho o processo do sistema ({proc})."
        try:
            res = subprocess.run(
                ["taskkill", "/IM", proc, "/F"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6.0,
                creationflags=CREATE_NO_WINDOW,
            )
            if res.returncode == 0:
                return True, f"{app['nome']} encerrado."
            return False, f"{app['nome']} não estava aberto."
        except Exception as exc:
            return False, f"Erro ao encerrar {app['nome']}: {exc}"