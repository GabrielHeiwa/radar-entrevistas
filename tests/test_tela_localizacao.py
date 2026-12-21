"""Tela de localização num navegador de verdade (Playwright, Chromium sem janela): recusa, nova tentativa e
arquivo apagado com o app aberto. O servidor sobe neste processo, com banco e localização temporários. Sem rede."""
import socket
import threading
import time

import pytest
import uvicorn

from app import config, db, distancia, main

sync_api = pytest.importorskip("playwright.sync_api")

PONTO = {"latitude": -27.6, "longitude": -48.55}  # ponto inventado em Florianópolis, SC


@pytest.fixture
def servidor(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BANCO", tmp_path / "radar.db")
    monkeypatch.setattr(config, "PERFIL", tmp_path / "nao-existe.md")
    db.iniciar()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=porta, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    while not srv.started:
        time.sleep(0.02)
    yield f"http://localhost:{porta}"  # localhost: o navegador só libera a localização em localhost ou https
    srv.should_exit = True
    t.join(5)


@pytest.fixture
def navegador():
    with sync_api.sync_playwright() as pw:
        try:
            nav = pw.chromium.launch()
        except sync_api.Error as e:  # Chromium do Playwright não instalado nesta máquina
            pytest.skip(f"Chromium do Playwright indisponível ({e.message.splitlines()[0]}); rode: uv run playwright install chromium")
        yield nav
        nav.close()


def _portao(pagina):
    return pagina.locator("#portao")


def test_recusar_bloqueia_e_permitir_depois_libera(servidor, navegador, sem_localizacao):
    ctx = navegador.new_context(locale="pt-BR")  # sem permissão: o navegador recusa a localização
    pagina = ctx.new_page()
    pagina.goto(servidor)
    sync_api.expect(pagina.locator("#portao-titulo")).to_have_text("Vagas perto de você")
    nota = pagina.locator(".portao-nota")
    sync_api.expect(nota).to_contain_text("O ponto exato do aparelho não é salvo")
    sync_api.expect(nota).to_contain_text("Só o município fica guardado, neste computador")
    sync_api.expect(nota).to_contain_text("O seu estado vai para o LinkedIn como filtro da busca")
    sync_api.expect(pagina.locator("#casca")).to_be_hidden()

    pagina.get_by_role("button", name="Permitir localização").click()
    sync_api.expect(pagina.locator("#portao-titulo")).to_have_text("Sem localização, o Radar não abre")
    sync_api.expect(_portao(pagina)).to_have_attribute("data-tipo", "negado")
    sync_api.expect(pagina.locator("#portao-passos li")).to_have_count(3)
    sync_api.expect(pagina.locator("#casca")).to_be_hidden()
    assert not distancia.ARQ_LOCAL.exists()  # nada chegou ao servidor
    assert pagina.evaluate("fetch(`/api/vagas`).then(r => r.status)") == 428
    assert pagina.evaluate("fetch(`/vagas/1/curriculo`).then(r => r.status)") == 428

    pagina.get_by_role("button", name="Tentar de novo").click()  # ainda bloqueado no navegador
    sync_api.expect(pagina.locator("#portao-status")).to_have_text("O navegador ainda está bloqueando a localização.")

    ctx.grant_permissions(["geolocation"], origin=servidor)  # a pessoa libera pelo ícone do navegador
    ctx.set_geolocation(PONTO)
    botao = pagina.locator("#portao-botao")
    if _portao(pagina).is_visible() and botao.is_enabled():
        botao.click()
    sync_api.expect(_portao(pagina)).to_be_hidden()
    sync_api.expect(pagina.locator("#estado-app")).to_contain_text("perto de Florianópolis, SC")
    assert distancia.nome_casa() == "Florianópolis, SC"
    ctx.close()


def test_apagar_o_arquivo_com_o_app_aberto_pede_de_novo(servidor, navegador):
    ctx = navegador.new_context(locale="pt-BR", permissions=["geolocation"], geolocation=PONTO)
    pagina = ctx.new_page()
    pagina.goto(servidor)
    sync_api.expect(pagina.locator("#estado-app")).to_contain_text("perto de Florianópolis, SC")
    sync_api.expect(_portao(pagina)).to_be_hidden()

    distancia.ARQ_LOCAL.unlink()  # a pessoa apaga data/localizacao.json
    pagina.reload()
    sync_api.expect(_portao(pagina)).to_be_visible()
    sync_api.expect(_portao(pagina)).to_have_attribute("data-tipo", "pedir")
    pagina.wait_for_timeout(500)
    assert not distancia.ARQ_LOCAL.exists()  # mesmo com o navegador liberado, espera a pessoa decidir

    pagina.get_by_role("button", name="Permitir localização").click()
    sync_api.expect(_portao(pagina)).to_be_hidden()
    sync_api.expect(pagina.locator("#estado-app")).to_contain_text("perto de Florianópolis, SC")
    assert distancia.ARQ_LOCAL.exists()
    ctx.close()
