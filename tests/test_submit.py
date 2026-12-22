"""``SigaaClient.submit``: o único lugar que monta o POST de um formulário JSF (issue #8)."""

import asyncio

import httpx
import pytest

from sigaa.client import Page, SigaaClient
from sigaa.errors import NavegacaoInvalida
from sigaa.services import consultas_publico as CP

TELA = """<html><body><form id="form" action="/sigaa/busca.jsf">
<input type="checkbox" name="form:checkAno" checked="checked"/>
<input type="text" name="form:ano" value="2026"/>
<input type="text" name="form:nome" value=""/>
<input type="submit" name="form:buscar" value="Buscar"/>
<input type="hidden" name="javax.faces.ViewState" value="j_id7"/>
</form></body></html>"""


def _submeter(*args, **kw) -> tuple[str, bytes]:
    """(url, corpo cru) do POST que ``c.submit`` manda a partir de ``TELA``."""
    vistos: list[httpx.Request] = []

    def sigaa(req: httpx.Request) -> httpx.Response:
        vistos.append(req)
        return httpx.Response(200, html="<p>ok</p>")

    async def main():
        c = SigaaClient("http://sigaa.test", transport=httpx.MockTransport(sigaa), min_interval=0, folga=0)
        page = Page(url="http://sigaa.test/sigaa/tela.jsf", status=200, content=TELA.encode("latin-1"), content_type="text/html")
        try:
            await c.submit(page, *args, **kw)
        finally:
            await c.close()

    asyncio.run(main())
    assert len(vistos) == 1
    return str(vistos[0].url), vistos[0].content


def test_remover_tira_o_campo_que_o_navegador_nao_mandaria():
    url, corpo = _submeter("form", {"form:nome": "x"}, botao=("form:buscar", "Buscar"), remover=("form:checkAno", "nao:existe"))
    assert url == "http://sigaa.test/sigaa/busca.jsf"
    assert corpo == b"form%3Aano=2026&form%3Anome=x&javax.faces.ViewState=j_id7&form%3Abuscar=Buscar"


def test_extra_e_botao_valem_sobre_remover():
    """A busca de turmas tira TODOS os checkboxes de filtro e marca de novo só os desta busca."""
    _, corpo = _submeter("form", {"form:checkAno": "on"}, botao=("form:nome", "b"), remover=("form:checkAno", "form:nome"))
    assert corpo == b"form%3Aano=2026&javax.faces.ViewState=j_id7&form%3Anome=b&form%3AcheckAno=on"


def test_acento_vai_em_latin1():
    _, corpo = _submeter("form", {"form:nome": "LÓGICA – ção"})
    # o travessão não existe em latin-1: vai como referência numérica, igual ao navegador
    assert b"form%3Anome=L%D3GICA+%26%238211%3B+%E7%E3o" in corpo


def test_formulario_ausente():
    with pytest.raises(NavegacaoInvalida, match="outro"):
        _submeter("outro", remover=("form:ano",))


def test_busca_publica_manda_o_texto_com_acento():
    """Antes os serviços da biblioteca e da pós tiravam o acento ('computacao') pra fugir do UTF-8."""
    corpos: list[bytes] = []

    def sigaa(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            corpos.append(req.content)
        return httpx.Response(200, html=TELA)

    async def main():
        c = SigaaClient("http://sigaa.test", transport=httpx.MockTransport(sigaa), min_interval=0, folga=0)
        await CP.listar_programas_pos(c, nome="computação")
        await c.close()

    asyncio.run(main())
    assert b"form%3AnomePrograma=computa%E7%E3o" in corpos[0]
