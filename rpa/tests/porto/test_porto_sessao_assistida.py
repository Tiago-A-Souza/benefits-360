"""Sessão assistida da Porto: Chrome normal, observação, CDP. Sem senha em log. Uma tentativa."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import operadoras
from nucleo.navegador import ErroLogin
from operadoras.porto import fluxo
from operadoras.porto import sessao_assistida as sa
from operadoras.porto.telas import SessaoCaiu

OP = operadoras.obter("porto")
CFG_SIM = OP.config({"geral": {"pasta_saida": "saida", "modo_visual": False, "janela_escondida": "headless",
                               "lentidao_ms": 0, "mapear": False, "pausa_entre_pedidos_s": 0},
                     "teste": {"simulador": True, "cofre": "memoria"},
                     "operadoras": {"porto": {"urls": {"login": "http://127.0.0.1:8795/"}}}})
CFG_REAL = {
    "urls": {"login": "https://corretor.portoseguro.com.br/",
             "cotador": "https://www.saude.portoseguro.com.br/corretor/cotar"},
    "saida": {"pasta": "saida"},
    "execucao": {"debug_cdp_porta": 9333, "timeout_codigo_ms": 1000},
}
FICTICIO = {"cnpj": "11.222.333/0001-81", "vidas_0_18": 1, "vidas_34_38": 2, "vidas_59_mais": 1,
            "idades_0_18": "0", "congenere_atual": "NOTREDAME", "planos": "Ouro Mais I",
            "apelido": "PADARIA"}


class _Log:
    def info(self, *a, **k):
        pass

    def warning(self, *a, **k):
        pass

    def error(self, *a, **k):
        pass

    def exception(self, *a, **k):
        pass


def test_args_cdp_so_localhost_sem_stealth(tmp_path):
    args = sa.args_chrome(tmp_path, 9333, "https://corretor.portoseguro.com.br/")
    assert "--remote-debugging-address=127.0.0.1" in args
    assert "--remote-debugging-port=9333" in args
    assert sa.args_seguros(args)
    assert not any("0.0.0.0" in a for a in args)
    assert not any("disable-blink" in a.lower() for a in args)
    assert not any("AutomationControlled" in a for a in args)
    assert args[-1].startswith("https://corretor.portoseguro.com.br")


def test_bind_so_localhost():
    ok = "  TCP    127.0.0.1:9333         0.0.0.0:0              LISTENING       4242\n"
    ruim = "  TCP    0.0.0.0:9333          0.0.0.0:0              LISTENING       4242\n"
    assert sa.bind_so_localhost(sa.parsear_binds(ok, 9333))
    assert not sa.bind_so_localhost(sa.parsear_binds(ruim, 9333))
    assert sa.parsear_binds(ok, 9333) == [("127.0.0.1", 4242)]


def test_url_indica_sessao():
    assert sa.url_indica_sessao("https://corretor.portoseguro.com.br/homepage")
    assert sa.url_indica_sessao("https://corretor.portoseguro.com.br/novocol/homepage")
    assert sa.url_indica_sessao("https://corretor.portoseguro.com.br/novocol/iframe")
    assert sa.url_indica_sessao("https://www.saude.portoseguro.com.br/corretor/cotar/nova-cotacao")
    assert sa.url_indica_sessao("https://wwws.portoseguro.com.br/cotador/")
    assert not sa.url_indica_sessao("https://corretor.portoseguro.com.br/")
    assert not sa.url_indica_sessao("https://corretor.portoseguro.com.br/corretoronline")
    assert not sa.url_indica_sessao("https://corretor.portoseguro.com.br/login")
    assert not sa.url_indica_sessao("https://corretor.portoseguro.com.br/susep")


def test_modo_assistido_desligado_no_simulador():
    assert sa.modo_assistido(CFG_SIM) is False
    assert OP.exige_cofre(CFG_SIM) is True
    assert OP.abrir_navegador(None, CFG_SIM) is None
    assert sa.modo_assistido(CFG_REAL) is True
    assert OP.exige_cofre(CFG_REAL) is False


def test_cotar_reabre_o_chrome_do_perfil_sem_digitar(monkeypatch, tmp_path):
    (tmp_path / "perfil_chrome_assistido").mkdir()
    chamou = []
    monkeypatch.setattr(sa, "chrome_escutando", lambda _p: False)
    monkeypatch.setattr(sa, "sessao_ativa_no_cdp", lambda _p: False)
    monkeypatch.setattr(sa, "abrir_chrome", lambda *_a, **_k: chamou.append("abrir"))
    monkeypatch.setattr(sa, "esperar_sessao", lambda *_a, **_k: False)
    cfg = {**CFG_REAL, "saida": {"pasta": str(tmp_path)}}
    with pytest.raises(ErroLogin) as e:
        sa.abrir_navegador(None, cfg, conectar=False)
    assert chamou == ["abrir"]
    assert e.value.motivo == "sessao_ausente"


def test_sessao_ausente_avisa_e_nao_abre_playwright(monkeypatch, tmp_path):
    monkeypatch.setattr(sa, "chrome_escutando", lambda _p: False)
    monkeypatch.setattr(sa, "sessao_ativa_no_cdp", lambda _p: False)
    cfg = {**CFG_REAL, "saida": {"pasta": str(tmp_path)}}
    with pytest.raises(ErroLogin) as e:
        sa.abrir_navegador(None, cfg, conectar=False)
    assert e.value.motivo == "sessao_ausente"
    assert "Conectar à Porto" in str(e.value)
    assert "senha" not in str(e.value).lower() or "não digita senha" in str(e.value)


def test_entrar_assistido_sem_sessao_nao_preenche(monkeypatch, tmp_path):
    from operadoras.porto import login as lg
    monkeypatch.setattr(sa, "modo_assistido", lambda _cfg: True)
    monkeypatch.setattr(lg, "login_na_tela", lambda _p: False)
    monkeypatch.setattr(lg, "logado", lambda _p: False)
    monkeypatch.setattr(lg, "tela_susep", lambda _p: False)
    monkeypatch.setattr(lg, "cotador_so_carregando", lambda _p: False)
    preenchidos = []
    monkeypatch.setattr(lg, "_preencher", lambda *a, **k: preenchidos.append(1))
    s = SimpleNamespace(cfg={**CFG_REAL, "saida": {"pasta": str(tmp_path)}}, page=object(), log=_Log(),
                        aviso=lambda *_a, **_k: None, _etapa_login=None, pediu_parar=lambda: False)
    with pytest.raises(ErroLogin) as e:
        lg.entrar(s)
    assert e.value.motivo == "sessao_ausente"
    assert preenchidos == []


def test_entrar_assistido_login_na_tela_e_expirada(monkeypatch, tmp_path):
    from operadoras.porto import login as lg
    monkeypatch.setattr(sa, "modo_assistido", lambda _cfg: True)
    monkeypatch.setattr(lg, "login_na_tela", lambda _p: True)
    preenchidos = []
    monkeypatch.setattr(lg, "_preencher", lambda *a, **k: preenchidos.append(1))
    s = SimpleNamespace(cfg={**CFG_REAL, "saida": {"pasta": str(tmp_path)}}, page=object(), log=_Log(),
                        aviso=lambda *_a, **_k: None, _etapa_login=None, pediu_parar=lambda: False)
    with pytest.raises(ErroLogin) as e:
        lg.entrar(s)
    assert e.value.motivo == "sessao_expirou"
    assert e.value.args[0] == sa.MENSAGEM_EXPIRADA
    assert preenchidos == []


class _Resultados:
    def __init__(self):
        self.planos = []

    def plano(self, r):
        self.planos.append(r)


def _sessao_fluxo(tmp_path, ensaio=True):
    from nucleo.estado import Estado
    pasta = Path(tmp_path) / "saida" / "porto"
    pasta.mkdir(parents=True)
    cfg = OP.config({"geral": {"pasta_saida": str(tmp_path / "saida"), "modo_visual": False,
                               "janela_escondida": "headless", "lentidao_ms": 0,
                               "mapear": False, "pausa_entre_pedidos_s": 0},
                     "teste": {"simulador": True, "cofre": "memoria"},
                     "operadoras": {"porto": {}}})
    return OP.nova_sessao(cfg, _Log(), None, object(), Estado(pasta / "estado.json"),
                          _Resultados(), SimpleNamespace(registrar=lambda *a, **k: None), ensaio)


def test_sessao_expirou_no_meio_para_e_nao_reentra(tmp_path, monkeypatch):
    from operadoras.porto import etapas as et
    reentradas = []
    monkeypatch.setattr("operadoras.porto.login.entrar", lambda _s: reentradas.append(1))
    monkeypatch.setattr(et, "criar_nova_cotacao",
                        lambda *_a, **_k: (_ for _ in ()).throw(
                            SessaoCaiu(sa.MENSAGEM_EXPIRADA, "dados")))
    s = _sessao_fluxo(tmp_path)
    pedido = OP.montar_pedido(FICTICIO, s.cfg, linha=1)
    with pytest.raises(ErroLogin) as e:
        fluxo.processar_pedido(s, pedido)
    assert e.value.motivo == "sessao_expirou"
    assert e.value.args[0] == sa.MENSAGEM_EXPIRADA
    assert reentradas == []
    assert s.resultados.planos
    assert s.resultados.planos[0].status == "AGUARDANDO_LOGIN"
    assert "senha" not in (s.resultados.planos[0].erro or "").lower()


def test_ensaio_com_sessao_valida_chega_ao_passo_3_sem_gerar(tmp_path, monkeypatch):
    from operadoras.porto import etapas as et
    ordem = []

    def marca(nome):
        def fn(_s, _a, *_rest, **_k):
            ordem.append(nome)
        return fn

    monkeypatch.setattr(et, "criar_nova_cotacao", marca("inicio"))
    monkeypatch.setattr(et, "dados_iniciais", marca("dados"))
    monkeypatch.setattr(et, "produto_vidas", marca("vidas"))
    monkeypatch.setattr(et, "comissao", marca("comissao"))
    monkeypatch.setattr(et, "selecionar_plano", marca("planos"))
    monkeypatch.setattr(et, "ensaiar_ok", marca("ensaio"))
    monkeypatch.setattr(et, "voltar_lista", marca("voltar"))
    monkeypatch.setattr(et, "gerar_orcamento",
                        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("não pode Gerar orçamento")))
    s = _sessao_fluxo(tmp_path, ensaio=True)
    pedido = OP.montar_pedido(FICTICIO, s.cfg, linha=1)
    fluxo.processar_pedido(s, pedido)
    assert ordem[:6] == ["inicio", "dados", "vidas", "comissao", "planos", "ensaio"]
    assert "gerar" not in ordem
