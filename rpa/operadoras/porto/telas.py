"""Esperas e iframe do cotador da Porto. Sem regra de negócio."""
from __future__ import annotations

import re
import time

from nucleo.navegador import ErroFluxo, conferir_parar, visiveis

from . import seletores as sel


class SessaoCaiu(ErroFluxo):
    """O portal pediu o login de novo no meio do trabalho."""


def _visivel(loc) -> bool:
    try:
        return bool(visiveis(loc))
    except Exception:  # noqa: BLE001
        return False


def tela_susep(page) -> bool:
    """Dropdown da SUSEP depois do CPF/senha — ainda não está dentro do cotador."""
    try:
        if page.is_closed() or _visivel(page.locator("iframe#cotador")):
            return False
        if _visivel(sel.login_campo_senha(page)):
            return False
        path = sel.caminho(page)
        if path.startswith(sel.ROTA_HOME):
            return False
        if path.startswith(sel.ROTA_SUSEP):
            return True
        if _visivel(sel.susep_caixa(page)) or _visivel(sel.susep_select(page)):
            return True
        return _visivel(page.get_by_text(sel.TEXTO_ACESSE_CORRETOR)) and _visivel(
            page.get_by_text(re.compile(r"^susep$", re.I))
        )
    except Exception:  # noqa: BLE001
        return False


def login_na_tela(page) -> bool:
    try:
        if page.is_closed():
            return False
        return _visivel(sel.login_campo_senha(page)) or sel.caminho(page).startswith(sel.ROTA_LOGIN)
    except Exception:  # noqa: BLE001
        return False


def cotador_pronto(page) -> bool:
    """A UI do cotador (lista, dados ou produto). «Carregando» em /cotar não conta."""
    try:
        if page.is_closed():
            return False
        lugar = cotador(page)
        if _visivel(sel.botao_criar_nova(lugar)) or _visivel(sel.campo_cnpj(lugar)):
            return True
        return _visivel(lugar.get_by_text(sel.TEXTO_DADOS_INICIAIS)) \
            or _visivel(lugar.get_by_text(sel.TEXTO_SELECIONE_PRODUTO)) \
            or _visivel(lugar.get_by_text(sel.TEXTO_SELECIONAR_PLANO)) \
            or _visivel(lugar.get_by_text(sel.TEXTO_PRODUTO_VIDAS))
    except Exception:  # noqa: BLE001
        return False


def cotador_so_carregando(page) -> bool:
    """Gatsby em /cotar com «Carregando» e sem UI — típico de POST /authorization 401."""
    try:
        if sel.ROTA_COTAR not in sel.caminho(page) or cotador_pronto(page):
            return False
        return _visivel(page.get_by_text(sel.TEXTO_CARREGANDO))
    except Exception:  # noqa: BLE001
        return False


def logado(page) -> bool:
    try:
        if page.is_closed() or login_na_tela(page) or tela_susep(page):
            return False
        if cotador_so_carregando(page):
            return False
        path = sel.caminho(page)
        try:
            host = (page.url or "").lower()
        except Exception:  # noqa: BLE001
            host = ""
        return path.startswith(sel.ROTA_HOME) or path.startswith("/novocol") \
            or sel.ROTA_COTAR in path \
            or "saude.portoseguro.com.br" in host \
            or "wwws.portoseguro.com.br" in host \
            or _visivel(page.locator("iframe#cotador")) or _visivel(page.get_by_text("EDLAINE"))
    except Exception:  # noqa: BLE001
        return False


def esperar_ate(condicao, segundos: float, intervalo: float = 0.25) -> bool:
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        try:
            if condicao():
                return True
        except Exception:  # noqa: BLE001
            pass
        conferir_parar()
        time.sleep(intervalo)
    try:
        return bool(condicao())
    except Exception:  # noqa: BLE001
        return False


def cotador(page):
    """O iframe do cotador, ou a própria página se o cotador já for a URL."""
    try:
        if page.locator("iframe#cotador").count():
            return sel.iframe_cotador(page)
    except Exception:  # noqa: BLE001
        pass
    return page


def empresa_preenchida(page) -> bool:
    """A Receita devolveu a razão social. O rótulo «Razão Social» já está na tela vazia — não conta."""
    lugar = cotador(page)
    for css in ("input[name='.companyName']", "input[name$='companyName']"):
        try:
            loc = lugar.locator(css)
            if loc.count() and (loc.first.input_value() or "").strip():
                return True
        except Exception:  # noqa: BLE001
            pass
    try:
        rs = lugar.locator("#rs")
        if rs.count() and (rs.first.inner_text() or "").strip():
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def comissao_na_tela(page) -> bool:
    """No cotador Gatsby o comissionamento fica na mesma página das vidas (passo 2)."""
    try:
        lugar = cotador(page)
        return _visivel(lugar.get_by_text(sel.TEXTO_COMISSAO)) \
            or _visivel(lugar.locator("select#comissao")) \
            or _visivel(lugar.locator("[class*='DropdownHeader']"))
    except Exception:  # noqa: BLE001
        return False


def saiu_de_dados_iniciais(page) -> bool:
    try:
        t = (texto_do_cotador(page) or "").lower()
        if "2 de 4" in t or "produto e vidas" in t or "selecione um produto" in t:
            return True
        if _visivel(sel.campo_total_vidas(cotador(page))):
            return True
        return False
    except Exception:  # noqa: BLE001
        return False


def texto_do_cotador(page, limite: int = 60000) -> str:
    lugar = cotador(page)
    try:
        return (lugar.locator("body").inner_text(timeout=5000) or "")[:limite]
    except Exception:  # noqa: BLE001
        try:
            return (page.locator("body").inner_text(timeout=5000) or "")[:limite]
        except Exception:  # noqa: BLE001
            return ""


def fechar_banners_entrada(page) -> None:
    """Cookies, localização e aviso de vigência. Só a página principal — iframe de reCAPTCHA trava o Playwright."""
    for montar in (sel.botao_bloquear_localizacao, sel.botao_recusar_cookies):
        try:
            loc = montar(page)
            if loc.count() and loc.first.is_visible():
                loc.first.click(timeout=1500, force=True)
                time.sleep(0.2)
        except Exception:  # noqa: BLE001
            pass
    try:
        vig = page.locator("#modalVigenciaExpirada").locator("button, [role=button]")
        if vig.count() and vig.first.is_visible():
            vig.first.click(timeout=1500, force=True)
            time.sleep(0.2)
    except Exception:  # noqa: BLE001
        pass


def na_tela_do_cotador(page) -> bool:
    """UI pronta. A URL /cotar sozinha (SPA em Carregando) não conta."""
    try:
        if _visivel(page.locator("iframe#cotador")):
            return True
        return cotador_pronto(page)
    except Exception:  # noqa: BLE001
        return False


_JS_FECHAR_PESQUISA = r"""() => {
  const rx = /pesquisa anual|sua opini[aã]o [eé] essencial/i;
  const skip = /responda/i;
  const nome = /^(close|fechar|×|x)?$/i;
  const texto = (e) => ((e && (e.textContent || e.getAttribute('aria-label')
    || e.getAttribute('title') || '')) || '').replace(/\s+/g, ' ').trim();
  const caixaDe = (e) => {
    let n = e;
    while (n && n !== document.body) {
      if (rx.test(texto(n))) return n;
      n = n.parentElement;
    }
    return null;
  };
  for (const b of document.querySelectorAll('button, [role=button], a')) {
    const t = texto(b);
    if (skip.test(t) || t.length > 24) continue;
    if (!nome.test(t)) continue;
    if (!caixaDe(b)) continue;
    try { b.click(); return true; } catch (err) {}
  }
  return false;
}"""

_JS_FECHAR_CONDICAO = r"""() => {
  const rx = /condi[cç][aã]o especial sa[uú]de/i;
  const skip = /regulamento|desconto|bons neg[oó]cios|consulte/i;
  const nome = /^\s*fechar\s*$/i;
  const texto = (e) => ((e && (e.textContent || e.getAttribute('aria-label')
    || e.getAttribute('title') || '')) || '').replace(/\s+/g, ' ').trim();
  const caixaDe = (e) => {
    let n = e;
    while (n && n !== document.body) {
      if (rx.test(texto(n))) return n;
      n = n.parentElement;
    }
    return null;
  };
  for (const b of document.querySelectorAll('button, [role=button]')) {
    const t = texto(b);
    if (skip.test(t) || !nome.test(t)) continue;
    if (!caixaDe(b)) continue;
    try { b.click(); return true; } catch (err) {}
  }
  return false;
}"""


def _fechar_cartaz(page, texto, js, botao_fn) -> None:
    for _ in range(3):
        if not _visivel(page.get_by_text(texto)):
            return
        try:
            page.keyboard.press("Escape")
            time.sleep(0.25)
        except Exception:  # noqa: BLE001
            pass
        if not _visivel(page.get_by_text(texto)):
            return
        try:
            page.evaluate(js)
            time.sleep(0.25)
        except Exception:  # noqa: BLE001
            pass
        botao = botao_fn(page)
        if _visivel(botao):
            try:
                botao.first.click(timeout=1500, force=True)
                time.sleep(0.2)
            except Exception:  # noqa: BLE001
                pass


def _fechar_pesquisa_anual(page) -> None:
    """Fecha o cartaz/banner da Pesquisa Anual. Nunca clica em Responda aqui."""
    _fechar_cartaz(page, sel.TEXTO_PESQUISA_ANUAL, _JS_FECHAR_PESQUISA, sel.fechar_pesquisa_anual)


def _fechar_condicao_especial(page) -> None:
    """Fecha a campanha «Condição Especial Saúde». Só o botão Fechar; nunca o regulamento."""
    _fechar_cartaz(page, sel.TEXTO_CONDICAO_ESPECIAL, _JS_FECHAR_CONDICAO, sel.fechar_condicao_especial)


def fechar_overlays(page) -> None:
    for lugar in (page, cotador(page)):
        try:
            if not _visivel(lugar.get_by_text(sel.TEXTO_BANNER_DUVIDAS)):
                continue
            botao = sel.fechar_banner(lugar)
            if botao.count():
                botao.first.click(timeout=2000, force=True)
        except Exception:  # noqa: BLE001
            pass
    _fechar_pesquisa_anual(page)
    _fechar_condicao_especial(page)
