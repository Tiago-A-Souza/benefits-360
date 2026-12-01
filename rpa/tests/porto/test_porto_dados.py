"""Dados iniciais do cotador Gatsby da Porto (markup real 27/11/2026, CNPJ fictício)."""
from __future__ import annotations

from playwright.sync_api import sync_playwright

from nucleo.texto import formatar_cnpj, so_digitos
from operadoras.porto import seletores as sel
from operadoras.porto.etapas import _digitar_cnpj
from operadoras.porto.telas import empresa_preenchida, fechar_overlays, na_tela_do_cotador, saiu_de_dados_iniciais

CNPJ_FICTICIO = "11.222.333/0001-81"

_HTML_PORTAL = """
<div id="banner">
  <p>Está com dúvidas sobre como utilizar o novo sistema de cotação?</p>
  <a href="#">Acesse o conteúdo explicativo</a>
  <button type="button" aria-label="close" onclick="this.parentElement.remove()">x</button>
</div>
<p>1 de 4 - Dados iniciais</p>
<section>
  <h2>Dados do cliente</h2>
  <input name=".document" type="text" maxlength="255">
  <span>CNPJ</span>
  <input name=".companyName" type="text" disabled value="">
  <span>Razão Social</span>
  <input name=".codCNAE" type="text" disabled>
  <span>CNAE</span>
  <input name=".address.postalCode" type="text">
  <span>CEP</span>
  <button type="button">Voltar</button>
  <button type="button">Próximo</button>
</section>
<script>
document.querySelector('input[name=".document"]').addEventListener('blur', function () {
  const d = (this.value || '').replace(/\\D/g, '');
  if (d.length !== 14) return;
  const n = document.querySelector('input[name=".companyName"]');
  n.disabled = false;
  n.value = 'PADARIA MODELO DE TREINO LTDA';
  n.disabled = true;
});
</script>
"""

_HTML_SIMULADOR = """
<label for="cnpj">CNPJ</label><input id="cnpj" name="cnpj">
<p>Razão social: <span id="rs"></span></p>
<button type="button">Próximo</button>
"""


def test_campo_cnpj_do_portal_e_name_document_sem_label():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_PORTAL)
        loc = sel.campo_cnpj(page)
        assert loc.first.is_visible()
        loc.first.fill(formatar_cnpj(CNPJ_FICTICIO))
        assert so_digitos(page.locator("input[name='.document']").input_value()) == so_digitos(CNPJ_FICTICIO)
        page.context.browser.close()


def test_consulta_receita_dispara_no_tab_nao_no_fill():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_PORTAL)
        cnpj = sel.campo_cnpj(page).first
        cnpj.fill(formatar_cnpj(CNPJ_FICTICIO), force=True)
        assert not empresa_preenchida(page)
        _digitar_cnpj(cnpj, CNPJ_FICTICIO)
        assert empresa_preenchida(page)
        page.context.browser.close()


def test_campo_cnpj_do_simulador_continua_pelo_label():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_SIMULADOR)
        loc = sel.campo_cnpj(page)
        assert loc.first.get_attribute("id") == "cnpj"
        loc.first.fill(CNPJ_FICTICIO)
        page.context.browser.close()


def test_rotulo_razao_social_vazio_nao_conta_como_empresa_preenchida():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_PORTAL)
        assert not empresa_preenchida(page)
        page.locator("input[name='.companyName']").evaluate(
            "e => { e.disabled = false; e.value = 'PADARIA MODELO DE TREINO LTDA'; e.disabled = true; }"
        )
        assert empresa_preenchida(page)
        page.context.browser.close()


def test_simulador_conta_razao_no_span_rs():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_SIMULADOR)
        assert not empresa_preenchida(page)
        page.locator("#rs").evaluate("e => { e.textContent = 'PADARIA MODELO DE TREINO LTDA'; }")
        assert empresa_preenchida(page)
        page.context.browser.close()


def test_saiu_de_dados_quando_aparece_passo_2():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_PORTAL)
        assert not saiu_de_dados_iniciais(page)
        page.set_content("<p>2 de 4 - Produto e vidas</p><label>Quantidade total</label><input id=total-vidas>")
        assert saiu_de_dados_iniciais(page)
        page.set_content("<p>2 de 4 - Selecione um produto</p>")
        assert saiu_de_dados_iniciais(page)
        page.context.browser.close()


_HTML_HOME_PESQUISA = """
<p>Olá!</p>
<div id="banner-topo">
  Sua opinião é essencial: responda agora à Pesquisa Anual de Corretores 2026.
  <a id="responda-topo" href="#pesquisa">Responda aqui</a>
  <button type="button" aria-label="close" onclick="this.parentElement.remove()">x</button>
</div>
<div id="modal" role="dialog">
  <p>Faltam poucos dias! Pesquisa Anual dos Corretores. Participe até 04 de dezembro.</p>
  <button type="button" id="responda-modal"
          onclick="document.getElementById('clique').textContent='respondeu'">RESPONDA AQUI</button>
  <button type="button" aria-label="close" onclick="this.parentElement.remove()">×</button>
</div>
<span id="clique"></span>
<button type="button">Cálculos</button>
<p>Cotador e Transmissão Saúde e Odonto</p>
"""


def test_fecha_pesquisa_anual_pelo_x_nunca_responda():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_HOME_PESQUISA)
        assert page.get_by_text(sel.TEXTO_PESQUISA_ANUAL).count()
        fechar_overlays(page)
        assert page.locator("#modal").count() == 0
        assert page.locator("#clique").inner_text() == ""
        assert page.locator("#responda-modal").count() == 0
        page.context.browser.close()


def test_atalho_cotador_e_o_card_nao_a_pesquisa():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_HOME_PESQUISA)
        assert sel.atalho_cotador(page).filter(has_text=sel.TEXTO_ATALHO_COTADOR).count()
        assert not na_tela_do_cotador(page)
        page.context.browser.close()


def test_fecha_banner_duvidas_pelo_botao_close():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_PORTAL)
        assert page.get_by_text(sel.TEXTO_BANNER_DUVIDAS).count()
        fechar_overlays(page)
        assert page.locator("#banner").count() == 0
        page.context.browser.close()


_HTML_PRODUTO = """
<p>2 de 4 - Selecione um produto</p>
<article>
  <h3>Saúde</h3>
  <p>Seguro saúde sob medida para seus clientes</p>
  <button type="button" onclick="escolha.textContent='saude'">Selecionar</button>
</article>
<article>
  <h3>Odonto</h3>
  <p>Seguro Odonto sob medida para seus clientes</p>
  <button type="button" onclick="escolha.textContent='odonto'">Selecionar</button>
</article>
<button type="button">Voltar</button>
<button type="button">Próximo</button>
<span id="escolha"></span>
"""


def test_seleciona_saude_e_nao_clica_odonto():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_PRODUTO)
        sel.botao_selecionar_produto(page, "Saúde").first.click()
        assert page.locator("#escolha").inner_text() == "saude"
        page.context.browser.close()


_HTML_VIDAS_PORTAL = """
<p>2 de 4 - Selecione um produto</p>
<article>
  <h3>Saúde</h3>
  <button type="button">Selecionado</button>
</article>
<article>
  <h3>Odonto</h3>
  <button type="button">Selecionar</button>
</article>
<p>Vidas</p>
<p>Adicione a quantidade total</p>
<input id="livesQuantity07e100b7-ff4e-483f-8e1d-eb53961d05c7" name="livesQuantity" type="number" placeholder="0">
<button type="button" id="proximo" onclick="document.getElementById('clique').textContent='proximo'">Próximo</button>
<span id="clique"></span>
"""


def test_campo_vidas_do_portal_e_livesQuantity():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_VIDAS_PORTAL)
        assert saiu_de_dados_iniciais(page)
        loc = sel.campo_total_vidas(page)
        assert loc.first.is_visible()
        loc.first.fill("3")
        assert page.locator("input[name='livesQuantity']").input_value() == "3"
        assert page.locator("#clique").inner_text() == ""
        page.context.browser.close()


def test_selecionar_odonto_nao_acerta_o_card_saude():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_PRODUTO)
        sel.botao_selecionar_produto(page, "Odonto").first.click()
        assert page.locator("#escolha").inner_text() == "odonto"
        page.context.browser.close()


_HTML_CAMPANHA_VIDAS = """
<p>2 de 4 - Selecione um produto</p>
<p>Informe se esta empresa possui plano anterior</p>
<div class="styles__ModalOverlay-sc-bt21mm-0" style="display:flex">
  <p>Condição Especial Saúde</p>
  <p>50% de desconto na 1ª e na 2ª fatura</p>
  <a id="regulamento" href="#"
     onclick="document.getElementById('clique').textContent='regulamento'">Consulte regulamento no COL.</a>
  <button type="button" onclick="this.closest('[class*=ModalOverlay]').remove()">Fechar</button>
</div>
<span id="clique"></span>
<select id="previousPlan" name="previousPlan">
  <option value=""></option>
  <option value="428">Amil</option>
  <option value="x">NotreDame Intermédica</option>
</select>
<input name="livesDistribution.0-0" type="number">
<input name="livesDistribution.34-38" type="number">
"""


def test_fecha_condicao_especial_pelo_fechar_nunca_regulamento():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_CAMPANHA_VIDAS)
        assert page.get_by_text(sel.TEXTO_CONDICAO_ESPECIAL).count()
        fechar_overlays(page)
        assert page.get_by_text(sel.TEXTO_CONDICAO_ESPECIAL).count() == 0
        assert page.locator("#clique").inner_text() == ""
        page.context.browser.close()


def test_plano_anterior_do_portal_e_previousPlan():
    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_CAMPANHA_VIDAS)
        sel.select_plano_anterior(page).first.select_option(label="NotreDame Intermédica")
        assert page.locator("#previousPlan").input_value() == "x"
        page.context.browser.close()


def test_preenche_livesDistribution_por_faixa_e_idade():
    from operadoras.porto.etapas import _preencher_faixa

    with sync_playwright() as pw:
        page = pw.chromium.launch(headless=True).new_page()
        page.set_content(_HTML_CAMPANHA_VIDAS)
        _preencher_faixa(page, "34 - 38", 2, [])
        _preencher_faixa(page, "0 - 18", 1, [0])
        assert page.locator("input[name='livesDistribution.34-38']").input_value() == "2"
        assert page.locator("input[name='livesDistribution.0-0']").input_value() == "1"
        page.context.browser.close()
