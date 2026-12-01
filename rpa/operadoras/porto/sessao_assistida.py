"""Sessão assistida da Porto: Chrome normal (sem Playwright) + observação + CDP.

O robô NÃO lança o Chrome pelo Playwright, NÃO digita CPF/senha, NÃO esconde automação,
NÃO altera impressão digital e NÃO resolve reCAPTCHA. Uma tentativa por vez.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from nucleo.navegador import ErroLogin, Parado

PORTA_PADRAO = 9333
PERFIL_NOME = "perfil_chrome_assistido"
URL_PUBLICA = "https://corretor.portoseguro.com.br/"

MENSAGEM_EXPIRADA = "A sessão da Porto expirou. Conecte de novo."
MENSAGEM_AUSENTE = (
    "Não há sessão da Porto. Em Conexões, clique em Conectar à Porto e faça o login "
    "no Chrome que abrir (o robô não digita senha)."
)
MENSAGEM_SEM_CHROME = (
    "Não achei o Google Chrome instalado. Instale o Chrome neste computador e clique "
    "em Conectar à Porto de novo."
)
MENSAGEM_CDP_BIND = (
    "A porta de depuração do Chrome não ficou só em 127.0.0.1. O robô fechou o Chrome."
)

_PROIBIDOS = (
    "disable-blink-features",
    "automationcontrolled",
    "disable-web-security",
    "ignore-certificate-errors",
)

_estado: dict = {"proc": None, "porta": None, "perfil": None, "cfg": None, "atexit": False}


def modo_assistido(cfg: dict | None) -> bool:
    """False no simulador/treino (localhost): esses testes seguem no Chromium do Playwright."""
    cfg = cfg or {}
    if (cfg.get("teste") or {}).get("simulador"):
        return False
    url = ((cfg.get("urls") or {}).get("login") or "")
    return "127.0.0.1" not in url and "localhost" not in url


def porta_cdp(cfg: dict | None) -> int:
    return int((cfg or {}).get("execucao", {}).get("debug_cdp_porta") or PORTA_PADRAO)


def pasta_perfil(cfg: dict) -> Path:
    return Path(cfg["saida"]["pasta"]) / PERFIL_NOME


def url_publica(cfg: dict | None) -> str:
    url = ((cfg or {}).get("urls") or {}).get("login") or URL_PUBLICA
    return url if str(url).startswith("http") else URL_PUBLICA


def url_cdp(porta: int) -> str:
    return f"http://127.0.0.1:{int(porta)}"


def args_chrome(perfil: Path | str, porta: int, url: str) -> list[str]:
    """Só flags de perfil, porta local e a página pública. Nada de stealth."""
    return [
        f"--user-data-dir={perfil}",
        f"--remote-debugging-port={int(porta)}",
        "--remote-debugging-address=127.0.0.1",
        "--no-first-run",
        "--no-default-browser-check",
        url or URL_PUBLICA,
    ]


def args_seguros(args: list[str]) -> bool:
    junto = " ".join(args).lower()
    return not any(p in junto for p in _PROIBIDOS)


def url_indica_sessao(url: str) -> bool:
    """A área logada do corretor (home, novocol, cotador). Login e a página pública não contam."""
    bruto = (url or "").strip()
    if not bruto.startswith("http"):
        return False
    u = bruto.lower()
    caminho = (urlparse(bruto).path or "/").lower()
    if "/login" in caminho or "/susep" in caminho:
        return False
    if "corretor.portoseguro.com.br" in u and (
            caminho in ("/", "") or caminho.startswith("/corretoronline")):
        return False
    return (
        "/homepage" in caminho
        or caminho.startswith("/novocol")
        or "/cotar" in caminho
        or "saude.portoseguro.com.br" in u
        or "wwws.portoseguro.com.br" in u
    )


def _erro(motivo: str, mensagem: str | None = None) -> ErroLogin:
    from nucleo.credenciais import mensagem_login
    from . import Porto
    return ErroLogin(mensagem or mensagem_login(motivo, "Porto Seguro", Porto.mensagens_login), motivo)


def achar_chrome() -> Path:
    candidatos = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for p in candidatos:
        if p.is_file():
            return p
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as chave:
            val, _ = winreg.QueryValueEx(chave, "")
            if val and Path(val).is_file():
                return Path(val)
    except Exception:  # noqa: BLE001
        pass
    raise _erro("sem_chrome", MENSAGEM_SEM_CHROME)


def _get_json(url: str, timeout: float = 1.0):
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace") or "null")


def listar_alvos(porta: int) -> list[dict]:
    dados = _get_json(f"{url_cdp(porta)}/json/list")
    if not isinstance(dados, list):
        return []
    return [t for t in dados if isinstance(t, dict)]


def chrome_escutando(porta: int) -> bool:
    try:
        listar_alvos(porta)
        return True
    except Exception:  # noqa: BLE001
        return False


def sessao_ativa_no_cdp(porta: int) -> bool:
    try:
        alvos = listar_alvos(porta)
    except Exception:  # noqa: BLE001
        return False
    return any(
        url_indica_sessao(str(t.get("url") or ""))
        for t in alvos
        if (t.get("type") or "page") in ("page", "iframe", "webview")
    )


def parsear_binds(texto: str, porta: int) -> list[tuple[str, int]]:
    """[(endereço, pid), ...] a partir de `netstat -ano` (Windows) ou `ss`/`netstat` (outros)."""
    achados: list[tuple[str, int]] = []
    alvo = f":{int(porta)}"
    for linha in (texto or "").splitlines():
        if "LISTEN" not in linha.upper():
            continue
        if alvo not in linha:
            continue
        partes = linha.split()
        end = next((p for p in partes if p.endswith(alvo) or f"{alvo}" in p), "")
        if not end:
            continue
        host = end.rsplit(":", 1)[0].strip("[]")
        pid = 0
        if partes[-1].isdigit():
            pid = int(partes[-1])
        achados.append((host, pid))
    return achados


def enderecos_da_porta(porta: int) -> list[tuple[str, int]]:
    try:
        if sys.platform == "win32":
            bruto = subprocess.check_output(
                ["netstat", "-ano", "-p", "tcp"], text=True, errors="replace", timeout=5)
        else:
            bruto = subprocess.check_output(
                ["ss", "-ltnp"], text=True, errors="replace", timeout=5)
    except Exception:  # noqa: BLE001
        return []
    return parsear_binds(bruto, porta)


def bind_so_localhost(binds: list[tuple[str, int]]) -> bool:
    if not binds:
        return False
    permitidos = {"127.0.0.1", "::1"}
    return all(host in permitidos for host, _ in binds)


def conferir_so_localhost(porta: int) -> None:
    binds: list[tuple[str, int]] = []
    for _ in range(10):
        binds = enderecos_da_porta(porta)
        if binds:
            break
        time.sleep(0.2)
    if not binds:
        return
    if not bind_so_localhost(binds):
        encerrar_chrome(None, porta=porta)
        raise _erro("cdp_bind", MENSAGEM_CDP_BIND)


def _matar(pid: int) -> None:
    if pid <= 0:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, timeout=8, check=False)
        else:
            os.kill(pid, 15)
    except Exception:  # noqa: BLE001
        pass


def encerrar_chrome(cfg: dict | None, porta: int | None = None) -> None:
    """Fecha o Chrome da sessão assistida para a porta CDP deixar de escutar."""
    porta = int(porta or porta_cdp(cfg) if cfg is not None else (porta or _estado.get("porta") or PORTA_PADRAO))
    pids: set[int] = set()
    proc = _estado.get("proc")
    if proc is not None and getattr(proc, "pid", None):
        pids.add(int(proc.pid))
    perfil = pasta_perfil(cfg) if cfg and cfg.get("saida") else _estado.get("perfil")
    if perfil:
        pidfile = Path(perfil) / "np_chrome.pid"
        try:
            pids.add(int(pidfile.read_text(encoding="utf-8").strip()))
        except Exception:  # noqa: BLE001
            pass
    for host, pid in enderecos_da_porta(porta):
        if host in ("127.0.0.1", "::1") and pid:
            pids.add(pid)
    for pid in pids:
        _matar(pid)
    _estado["proc"] = None
    fim = time.monotonic() + 8
    while time.monotonic() < fim:
        if not chrome_escutando(porta):
            break
        time.sleep(0.2)
    if perfil:
        try:
            (Path(perfil) / "np_chrome.pid").unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass


def _registrar_atexit() -> None:
    if _estado["atexit"]:
        return
    import atexit
    atexit.register(lambda: encerrar_chrome(_estado.get("cfg")))
    _estado["atexit"] = True


def esperar_cdp(porta: int, timeout_s: float = 20.0) -> bool:
    fim = time.monotonic() + timeout_s
    while time.monotonic() < fim:
        if chrome_escutando(porta):
            return True
        time.sleep(0.2)
    return False


def esperar_sessao(porta: int, timeout_s: float, parar=None) -> bool:
    fim = time.monotonic() + timeout_s
    while time.monotonic() < fim:
        if parar and parar():
            raise Parado("login")
        if sessao_ativa_no_cdp(porta):
            return True
        time.sleep(0.5)
    return sessao_ativa_no_cdp(porta)


def abrir_chrome(cfg: dict, url: str | None = None) -> None:
    """Processo normal do Chrome instalado. Não passa pelo Playwright."""
    porta = porta_cdp(cfg)
    _estado["cfg"] = cfg
    _estado["porta"] = porta
    if chrome_escutando(porta):
        conferir_so_localhost(porta)
        return
    exe = achar_chrome()
    perfil = pasta_perfil(cfg)
    perfil.mkdir(parents=True, exist_ok=True)
    _estado["perfil"] = perfil
    args = args_chrome(perfil, porta, url or url_publica(cfg))
    if not args_seguros(args):
        raise _erro("cdp_bind", MENSAGEM_CDP_BIND)
    kwargs: dict = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    proc = subprocess.Popen([str(exe), *args], **kwargs)
    _estado["proc"] = proc
    (perfil / "np_chrome.pid").write_text(str(proc.pid), encoding="utf-8")
    _registrar_atexit()
    if not esperar_cdp(porta, 25):
        encerrar_chrome(cfg)
        raise _erro("sem_resposta", "O Chrome da Porto não abriu a porta de depuração em 127.0.0.1.")
    conferir_so_localhost(porta)


def conectar_cdp(pw, cfg: dict):
    """Liga o Playwright no Chrome que já está aberto. Não relança o navegador."""
    porta = porta_cdp(cfg)
    if not chrome_escutando(porta):
        raise _erro("sessao_ausente", MENSAGEM_AUSENTE)
    conferir_so_localhost(porta)
    browser = pw.chromium.connect_over_cdp(url_cdp(porta))
    contexto = browser.contexts[0] if browser.contexts else browser.new_context()
    contexto._np_browser_cdp = browser
    contexto._np_chrome_assistido = True
    page = _escolher_pagina(contexto, porta)
    return contexto, page


def _escolher_pagina(contexto, porta: int):
    pages = [p for p in (contexto.pages or []) if not p.is_closed()]
    for p in pages:
        try:
            if url_indica_sessao(p.url or ""):
                return p
        except Exception:  # noqa: BLE001
            continue
    try:
        alvos = listar_alvos(porta)
        logadas = [t for t in alvos if url_indica_sessao(str(t.get("url") or ""))]
        if logadas and pages:
            return pages[-1]
    except Exception:  # noqa: BLE001
        pass
    return pages[-1] if pages else contexto.new_page()


def abrir_navegador(pw, cfg: dict, *, conectar: bool = False, parar=None, avisar=None):
    """Conectar: abre o Chrome e espera o login humano. Cotar: reabre o perfil se o Chrome fechou."""
    if not modo_assistido(cfg):
        return None
    porta = porta_cdp(cfg)
    timeout = int((cfg.get("execucao") or {}).get("timeout_codigo_ms") or 300000) / 1000
    if conectar:
        abrir_chrome(cfg, url_publica(cfg))
        if avisar:
            try:
                avisar("login_aguardando")
            except Exception:  # noqa: BLE001
                pass
        if not esperar_sessao(porta, timeout, parar=parar):
            raise _erro("sessao_ausente", MENSAGEM_AUSENTE)
        return conectar_cdp(pw, cfg)
    if chrome_escutando(porta) and sessao_ativa_no_cdp(porta):
        return conectar_cdp(pw, cfg)
    perfil = pasta_perfil(cfg)
    if not perfil.exists():
        raise _erro("sessao_ausente", MENSAGEM_AUSENTE)
    abrir_chrome(cfg, url_publica(cfg))
    if not esperar_sessao(porta, min(45.0, timeout), parar=parar):
        raise _erro("sessao_ausente", MENSAGEM_AUSENTE)
    return conectar_cdp(pw, cfg)
