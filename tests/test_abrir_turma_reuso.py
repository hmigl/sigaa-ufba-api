"""``abrir_turma`` reaproveita a lista de turmas (turmas.jsf) da sessão e só repete quando a lista era reaproveitada."""

import asyncio
from urllib.parse import parse_qs

import httpx
import pytest

from sigaa.client import SigaaClient
from sigaa.errors import NaoEncontrado, NavegacaoInvalida
from sigaa.models.turma_virtual import TurmaVirtualResumo
from sigaa.services import turma_virtual as S

URL_CLIQUE = "/sigaa/clique"
LISTA, PORTAL, CLIQUE = ("GET", S.URL_TURMAS), ("GET", "/sigaa/verPortalDiscente.do"), ("POST", URL_CLIQUE)


def _tela(n: int, turmas: list[str]) -> str:
    links = "".join(
        f"<a href='#' onclick=\"jsfcljs(document.getElementById('f'),{{'f:l{t}':'f:l{t}','frontEndIdTurma':'{t}'}},'');return false\">{t}</a>"
        for t in turmas
    )
    return (
        f"<html><body><form id='f' name='f' action='{URL_CLIQUE}'><input type='hidden' name='f' value='f'/>{links}"
        f"<input type='hidden' name='javax.faces.ViewState' value='j_id{n}'/></form></body></html>"
    )


class SigaaFalso:
    """``listas``: turmas de cada GET de turmas.jsf (a última se repete). ``recusar``: ViewStates que o servidor esqueceu."""

    def __init__(self, listas=(["AA", "BB"],), portal=(), recusar=(), como="portal"):
        self.listas, self.portal, self.recusar, self.como = list(listas), list(portal), set(recusar), como
        self.log: list[tuple[str, str]] = []
        self.n = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.log.append((req.method, req.url.path))
        if req.method == "GET":
            self.n += 1
            turmas = self.portal
            if req.url.path == S.URL_TURMAS:
                turmas = self.listas.pop(0) if len(self.listas) > 1 else self.listas[0]
            return httpx.Response(200, html=_tela(self.n, turmas))
        corpo = parse_qs(req.content.decode("latin-1"))
        if corpo["javax.faces.ViewState"][0] in self.recusar:
            return httpx.Response(200, html=_tela(99, []) if self.como == "portal" else "<p>O endereço digitado não é válido</p>")
        return httpx.Response(200, html=f"<html><form id='formMenu'></form>turma {corpo['frontEndIdTurma'][0]}</html>")


def _abrir(sigaa: SigaaFalso, *turmas: str, reusar_views: int = 8) -> list[str]:
    async def main():
        c = SigaaClient("http://sigaa.test", transport=httpx.MockTransport(sigaa), min_interval=0, folga=0, reusar_views=reusar_views)
        c.dados["_tv_lista"] = [TurmaVirtualResumo(front_end_id=t) for t in turmas]
        try:
            return [(await S.abrir_turma(c, t)).html for t in turmas]
        finally:
            await c.close()

    return asyncio.run(main())


def test_turmas_seguidas_baixam_a_lista_uma_vez():
    sigaa = SigaaFalso()
    a, b = _abrir(sigaa, "AA", "BB")
    assert "turma AA" in a and "turma BB" in b
    assert sigaa.log == [LISTA, CLIQUE, CLIQUE]


@pytest.mark.parametrize("como", ["portal", "invalido"])
def test_lista_reaproveitada_recusada_baixa_de_novo_e_repete_uma_vez(como):
    class EsqueceDepoisDoPrimeiroClique(SigaaFalso):
        def __call__(self, req):
            r = super().__call__(req)
            if self.log == [LISTA, CLIQUE]:
                self.recusar = {"j_id1"}
            return r

    sigaa = EsqueceDepoisDoPrimeiroClique(como=como)
    _, b = _abrir(sigaa, "AA", "BB")
    assert "turma BB" in b
    assert sigaa.log == [LISTA, CLIQUE, CLIQUE, LISTA, CLIQUE]


def test_turma_fora_da_lista_reaproveitada_baixa_a_lista_de_novo():
    sigaa = SigaaFalso(listas=(["AA"], ["AA", "BB"]))
    _, b = _abrir(sigaa, "AA", "BB")
    assert "turma BB" in b
    assert sigaa.log == [LISTA, CLIQUE, LISTA, CLIQUE]


def test_turma_fora_da_lista_nova_e_procurada_no_portal():
    sigaa = SigaaFalso(listas=(["AA"],), portal=["BB"])
    (b,) = _abrir(sigaa, "BB")
    assert "turma BB" in b
    assert sigaa.log == [LISTA, PORTAL, CLIQUE]


def test_turma_que_nao_esta_em_lugar_nenhum():
    with pytest.raises(NaoEncontrado):
        _abrir(SigaaFalso(listas=(["AA"],)), "BB")


@pytest.mark.parametrize("como", ["portal", "invalido"])
def test_lista_nova_recusada_vira_erro_sem_repetir(como):
    sigaa = SigaaFalso(recusar={"j_id1", "j_id2"}, como=como)
    with pytest.raises(NavegacaoInvalida):
        _abrir(sigaa, "AA")
    assert sigaa.log == [LISTA, CLIQUE]


def test_sem_reuso_baixa_a_lista_a_cada_turma():
    sigaa = SigaaFalso()
    _abrir(sigaa, "AA", "BB", reusar_views=0)
    assert sigaa.log == [LISTA, CLIQUE, LISTA, CLIQUE]
