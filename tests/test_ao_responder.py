"""Gancho público ``ao_responder``: quem usa o cliente vê cada página recebida (ex.: pra guardar a página
que quebrou um parser e transformá-la em fixture)."""

import asyncio

import httpx
import pytest

from sigaa.client import SigaaClient
from sigaa.errors import SigaaError
from sigaa.pool import PoolSigaa


def _transporte() -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/quebrada"):
            return httpx.Response(200, html="<html>Comportamento Inesperado</html>")
        return httpx.Response(200, html=f"<html>{req.method} {req.url.path}</html>")

    return httpx.MockTransport(handler)


def _cliente(**kw) -> SigaaClient:
    return SigaaClient("http://sigaa.test", transport=_transporte(), min_interval=0, folga=0, **kw)


def test_o_gancho_ve_toda_pagina_em_ordem_inclusive_o_login():
    vistas: list[str] = []

    async def main():
        c = _cliente(ao_responder=lambda p: vistas.append(p.url))
        try:
            await c.login("aluno", "senha")
        except SigaaError:  # a página falsa não é um login de verdade; só importa o que o gancho viu
            pass
        n_login = len(vistas)
        await c.get("/sigaa/a")
        await c.get("/sigaa/b")
        await c.close()
        return n_login

    n_login = asyncio.run(main())
    assert n_login >= 1
    assert vistas[n_login:] == ["http://sigaa.test/sigaa/a", "http://sigaa.test/sigaa/b"]


def test_o_gancho_ve_a_pagina_de_erro_antes_da_excecao():
    vistas: list[str] = []

    async def main():
        c = _cliente(ao_responder=lambda p: vistas.append(p.html))
        with pytest.raises(SigaaError):
            await c.get("/sigaa/quebrada")
        await c.close()

    asyncio.run(main())
    assert vistas == ["<html>Comportamento Inesperado</html>"]


def test_erro_no_gancho_nao_quebra_a_requisicao():
    def gancho(page):
        raise RuntimeError("bug de quem chamou")

    async def main():
        c = _cliente(ao_responder=gancho)
        page = await c.get("/sigaa/a")
        await c.close()
        return page

    assert "GET /sigaa/a" in asyncio.run(main()).html


def test_sessoes_novas_do_pool_chamam_o_gancho_da_principal():
    vistas: list[str] = []

    async def cred():
        return "aluno", "senha"

    async def main():
        principal = _cliente(ao_responder=lambda p: vistas.append(p.url))
        pool = PoolSigaa(principal, _cliente, maximo=2, credenciais=cred)
        await pool._nova_sessao()  # noqa: SLF001 - abre a sessão extra sem depender da heurística do paralelo
        await principal.close()

    asyncio.run(main())
    assert vistas  # as páginas do login da sessão extra passaram pelo gancho
