"""``SigaaClient.reusar``: a janela de ViewStates contra o SIGAA simulado e a política de recusa/repetição."""

import asyncio
import sys
from pathlib import Path

import httpx
import pytest

from sigaa import client as C
from sigaa.client import Page, SigaaClient, eh_portal
from sigaa.errors import NavegacaoInvalida, SigaaError

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))
import mock_sigaa as M  # noqa: E402


def _pagina(texto: str) -> Page:
    return Page(url=f"http://sigaa.test/{texto}", status=200, content=texto.encode(), content_type="text/html", encoding="utf-8", headers={})


class Tela:
    """Uma tela de partida; ``respostas``: o que cada uso devolve (exceção é levantada), na ordem."""

    def __init__(self, *respostas):
        self.respostas, self.log = list(respostas), []
        self.abertas = 0

    async def abrir(self):
        self.abertas += 1
        self.log.append(f"abrir{self.abertas}")
        return _pagina(f"tela{self.abertas}")

    async def usar(self, page):
        self.log.append(f"usar:{page.html}")
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return _pagina(r)


async def _reusar(c: SigaaClient, t: Tela, chave="k", **kw) -> str:
    return (await c.reusar(chave, abrir=t.abrir, usar=t.usar, valida=lambda p: p.html.startswith("ok"), **kw)).html


def _cliente(**kw) -> SigaaClient:
    return SigaaClient("http://sigaa.test", min_interval=0, folga=0, **{"reusar_views": 8, **kw})


def test_a_tela_aberta_serve_para_o_uso_seguinte():
    async def main():
        t = Tela("ok1", "ok2")
        async with _cliente() as c:
            assert [await _reusar(c, t), await _reusar(c, t)] == ["ok1", "ok2"]
        assert t.log == ["abrir1", "usar:tela1", "usar:tela1"]

    asyncio.run(main())


@pytest.mark.parametrize("recusa", ["portal", NavegacaoInvalida("recusou")])
def test_tela_reaproveitada_recusada_reabre_e_repete_uma_vez(recusa):
    async def main():
        t = Tela("ok1", recusa, "ok2", "ok3")
        async with _cliente() as c:
            await _reusar(c, t)
            assert await _reusar(c, t) == "ok2"
            assert await _reusar(c, t) == "ok3"  # a tela nova tomou o lugar da recusada
        assert t.log == ["abrir1", "usar:tela1", "usar:tela1", "abrir2", "usar:tela2", "usar:tela2"]

    asyncio.run(main())


def test_segunda_recusa_nao_repete_de_novo():
    async def main():
        t = Tela("ok1", "portal", "portal")
        async with _cliente() as c:
            await _reusar(c, t)
            assert await _reusar(c, t) == "portal"  # quem chama decide o que fazer com o resultado inválido
        assert t.log == ["abrir1", "usar:tela1", "usar:tela1", "abrir2", "usar:tela2"]

    asyncio.run(main())


def test_tela_recem_aberta_nao_repete():
    async def main():
        async with _cliente() as c:
            t = Tela("portal")
            assert await _reusar(c, t, "a") == "portal"
            assert t.log == ["abrir1", "usar:tela1"]
            t = Tela(NavegacaoInvalida("recusou"))
            with pytest.raises(NavegacaoInvalida):
                await _reusar(c, t, "b")
            assert t.log == ["abrir1", "usar:tela1"]

    asyncio.run(main())


def test_outros_erros_do_sigaa_nao_sao_repetidos():
    async def main():
        t = Tela("ok1", SigaaError("Comportamento Inesperado"))
        async with _cliente() as c:
            await _reusar(c, t)
            with pytest.raises(SigaaError):
                await _reusar(c, t)
        assert t.log == ["abrir1", "usar:tela1", "usar:tela1"]

    asyncio.run(main())


def test_guardar_em_guarda_o_resultado_valido():
    async def main():
        t = Tela("ok1", "ok2", "ok3")
        async with _cliente() as c:
            await _reusar(c, t, guardar_em=("k", "outra"))
            await _reusar(c, t, guardar_em=("k",))
            await _reusar(c, t, "outra", guardar_em=("k",))
        assert t.log == ["abrir1", "usar:tela1", "usar:ok1", "usar:ok1"]

    asyncio.run(main())


def test_guardar_em_ignora_resultado_invalido():
    async def main():
        t = Tela("erro", "ok1")
        async with _cliente() as c:
            await _reusar(c, t, guardar_em=("k",))
            await _reusar(c, t, guardar_em=("k",))
        assert t.log == ["abrir1", "usar:tela1", "abrir2", "usar:tela2"]

    asyncio.run(main())


def test_sem_reusar_views_abre_sempre():
    async def main():
        t = Tela("ok1", "ok2")
        async with _cliente(reusar_views=0) as c:
            await _reusar(c, t)
            await _reusar(c, t)
        assert t.log == ["abrir1", "usar:tela1", "abrir2", "usar:tela2"]

    asyncio.run(main())


def test_tela_velha_demais_e_reaberta(monkeypatch):
    async def main():
        t = Tela("ok1", "ok2")
        async with _cliente() as c:
            await _reusar(c, t)
            agora = C.time.monotonic()
            monkeypatch.setattr(C.time, "monotonic", lambda: agora + 601)
            await _reusar(c, t)
        assert t.log == ["abrir1", "usar:tela1", "abrir2", "usar:tela2"]

    asyncio.run(main())


# ------------------------------------------------------------ contra a janela de views do SIGAA simulado
@pytest.fixture
def simulado(monkeypatch):
    monkeypatch.setattr(M.CFG, "fator", 0.0)
    monkeypatch.setattr(M, "SESSOES", {})
    monkeypatch.setitem(M.STATS, "vs_expirado", 0)
    return M


async def _logado(reusar_views: int) -> SigaaClient:
    c = _cliente(transport=httpx.ASGITransport(app=M.app), reusar_views=reusar_views)
    await c.login("fulano", "x")
    return c


MENU = "unidade.popularBuscaGeral"


def test_dentro_da_janela_o_servidor_ainda_aceita_a_tela(simulado):
    async def main():
        async with await _logado(reusar_views=8) as c:
            await c.menu(MENU)
            for _ in range(6):
                await c.get("/sigaa/portais/discente/perfil.jsf")
            antes = c.requisicoes
            assert not eh_portal(await c.menu(MENU))
            assert c.requisicoes - antes == 1
            assert simulado.STATS["vs_expirado"] == 0

    asyncio.run(main())


def test_view_que_o_servidor_ja_descartou_e_recuperada(simulado):
    """``reusar_views`` maior que a janela do servidor: o clique volta como portal, sem erro."""

    async def main():
        async with await _logado(reusar_views=50) as c:
            await c.menu(MENU)
            for _ in range(M.CFG.views + 1):
                await c.get("/sigaa/portais/discente/turmas.jsf")
            antes = c.requisicoes
            assert not eh_portal(await c.menu(MENU))
            assert c.requisicoes - antes == 3  # clique recusado, portal, clique
            assert simulado.STATS["vs_expirado"] == 1

    asyncio.run(main())
