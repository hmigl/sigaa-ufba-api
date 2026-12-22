"""Consultas de turmas seguidas reaproveitam o form re-renderizado na página de resultados (issue #6)."""

import asyncio
import re
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from sigaa.client import SigaaClient
from sigaa.services import consultas as S

FX = Path(__file__).parent / "fixtures" / "consultas"
RESULTADO = (FX / "turmas_busca.html").read_text(encoding="latin-1")  # busca por MATA37: checkCodigo marcado, ViewState j_id66

PORTAL = (
    "<html><body><form id='menu:form_menu_discente'>"
    '<input type="hidden" name="javax.faces.ViewState" value="j_id{n}"/></form>'
    "<script>cmDraw([null, 'Turmas', 'menu_form_menu_discente_buscaTurmaBean.popularBuscaGeral', 'menu:form_menu_discente']);</script>"
    "</body></html>"
)
URL_MENU = "/sigaa/portais/discente/discente.jsf"
URL_BUSCA = "/sigaa/ensino/turma/busca_turma.jsf"


class SigaaFalso:
    """Portal → menu (form) → busca. Cada resposta da busca traz um ViewState novo (j_id100, j_id101...).
    ``recusar``: ViewStates que o servidor já descartou; ``como``: o que ele devolve ao recebê-los."""

    def __init__(self, recusar: set[str] = frozenset(), como: str = "invalido"):
        self.log: list[tuple[str, str]] = []
        self.buscas: list[dict[str, list[str]]] = []
        self.recusar, self.como = set(recusar), como
        self.n = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.log.append((req.method, req.url.path))
        self.n += 1
        if req.url.path == "/sigaa/verPortalDiscente.do":
            return httpx.Response(200, html=PORTAL.format(n=self.n))
        if req.url.path == URL_MENU:
            return httpx.Response(200, html=RESULTADO.replace('value="j_id66"', 'value="j_id10"'))
        if req.url.path == URL_BUSCA:
            corpo = parse_qs(req.content.decode("latin-1"), keep_blank_values=True)
            if corpo.get("javax.faces.ViewState", [""])[0] in self.recusar:
                if self.como == "portal":  # view fora da janela: o SIGAA ignora o clique e devolve o portal
                    return httpx.Response(200, html=PORTAL.format(n=99).replace("<body>", '<body><div id="turmas-portal"></div>'))
                return httpx.Response(200, html="<p>O endereço digitado não é válido</p>")
            self.buscas.append(corpo)
            html = RESULTADO.replace('value="j_id66"', f'value="j_id{100 + len(self.buscas) - 1}"')
            for campo in ("form:inputAno", "form:inputPeriodo"):  # como o SIGAA: o form volta com o ano/período buscados
                html = re.sub(rf'(name="{campo}"[^>]*value=")[^"]*', rf"\g<1>{corpo[campo][0]}", html)
            return httpx.Response(200, html=html)
        return httpx.Response(404)


def _cliente(sigaa: SigaaFalso) -> SigaaClient:
    c = SigaaClient("http://sigaa.test", transport=httpx.MockTransport(sigaa), min_interval=0, folga=0, reusar_views=8)
    c._sem_cache_compartilhado = True  # outro teste pode ter instalado o cache compartilhado (sigaa.cache.instalar)
    return c


def test_segunda_consulta_seguida_submete_direto_do_form_dos_resultados():
    async def main():
        sigaa = SigaaFalso()
        c = _cliente(sigaa)
        await S.buscar_turmas(c, codigo="MATA37")
        antes = len(sigaa.log)
        turmas = await S.buscar_turmas(c, unidade=1113)
        assert sigaa.log[antes:] == [("POST", URL_BUSCA)]
        assert sigaa.buscas[-1]["javax.faces.ViewState"] == ["j_id100"]
        assert turmas
        await c.close()

    asyncio.run(main())


@pytest.mark.parametrize("como", ["invalido", "portal"])
def test_viewstate_reaproveitado_recusado_reabre_o_form_pelo_menu_e_repete_uma_vez(como):
    async def main():
        sigaa = SigaaFalso(recusar={"j_id100"}, como=como)
        c = _cliente(sigaa)
        await S.buscar_turmas(c, codigo="MATA37")  # resultado com j_id100, que o servidor "esquece"
        antes = len(sigaa.log)
        turmas = await S.buscar_turmas(c, unidade=1113)
        assert sigaa.log[antes:] == [("POST", URL_BUSCA), ("POST", URL_MENU), ("POST", URL_BUSCA)]
        assert sigaa.buscas[-1]["javax.faces.ViewState"] == ["j_id10"]  # o form recém-aberto pelo menu
        assert sigaa.buscas[-1]["form:selectUnidade"] == ["1113"]
        assert turmas
        await c.close()

    asyncio.run(main())


def test_busca_reaproveitada_nao_leva_os_filtros_da_anterior():
    async def main():
        sigaa = SigaaFalso()
        c = _cliente(sigaa)
        await S.buscar_turmas(c, codigo="MATA37")  # a página de resultados volta com checkCodigo marcado
        await S.buscar_turmas(c, unidade=1113)
        corpo = sigaa.buscas[-1]
        assert corpo["javax.faces.ViewState"] == ["j_id100"]
        assert "form:checkCodigo" not in corpo
        assert corpo["form:checkUnidade"] == ["on"] and corpo["form:selectUnidade"] == ["1113"]
        assert corpo["form:checkAnoPeriodo"] == ["on"]
        await c.close()

    asyncio.run(main())


def test_busca_sem_periodo_nao_herda_o_periodo_explicito_da_anterior():
    async def main():
        sigaa = SigaaFalso()
        c = _cliente(sigaa)
        await S.buscar_turmas(c, codigo="MATA37", ano=2024, periodo=1)  # o form volta com 2024.1
        await S.buscar_turmas(c, unidade=1113)  # sem ano/período: tem que ser o período atual (2026.2)
        assert (sigaa.buscas[-1]["form:inputAno"], sigaa.buscas[-1]["form:inputPeriodo"]) == (["2026"], ["2"])
        await S.buscar_turmas(c, unidade=1114)  # agora há um form com o período atual: reaproveita
        assert sigaa.log[-1] == ("POST", URL_BUSCA) and sigaa.log[-2] != ("POST", URL_MENU)
        assert (sigaa.buscas[-1]["form:inputAno"], sigaa.buscas[-1]["form:inputPeriodo"]) == (["2026"], ["2"])
        await c.close()

    asyncio.run(main())


def test_busca_com_ano_e_periodo_reaproveita_qualquer_form():
    async def main():
        sigaa = SigaaFalso()
        c = _cliente(sigaa)
        await S.buscar_turmas(c, codigo="MATA37", ano=2024, periodo=1)
        antes = len(sigaa.log)
        await S.buscar_turmas(c, unidade=1113, ano=2025, periodo=2)
        assert sigaa.log[antes:] == [("POST", URL_BUSCA)]
        assert (sigaa.buscas[-1]["form:inputAno"], sigaa.buscas[-1]["form:inputPeriodo"]) == (["2025"], ["2"])
        await c.close()

    asyncio.run(main())
