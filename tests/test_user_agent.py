"""User-Agent configurável no SigaaClient (e herdado pelas sessões do pool)."""

import asyncio

import httpx

from sigaa.client import USER_AGENT, SigaaClient
from sigaa.pool import PoolSigaa


def _transporte(vistos: list[str]) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        vistos.append(req.headers["user-agent"])
        return httpx.Response(200, html="<html>página</html>")

    return httpx.MockTransport(handler)


def _cliente(vistos: list[str], **kw) -> SigaaClient:
    return SigaaClient("http://sigaa.test", transport=_transporte(vistos), min_interval=0, folga=0, **kw)


def test_user_agent_informado_vai_em_toda_requisicao_inclusive_no_login():
    vistos: list[str] = []

    async def main():
        c = _cliente(vistos, user_agent="meu-app/1.0")
        try:
            await c.login("aluno", "senha")
        except Exception:  # a página falsa não é um login de verdade; só importa o cabeçalho enviado
            pass
        await c.get("/sigaa/qualquer")
        await c.close()

    asyncio.run(main())
    assert len(vistos) >= 2 and set(vistos) == {"meu-app/1.0"}


def test_sem_user_agent_continua_o_padrao():
    vistos: list[str] = []

    async def main():
        c = _cliente(vistos)
        await c.get("/sigaa/qualquer")
        await c.close()

    asyncio.run(main())
    assert vistos == [USER_AGENT]


def test_sessoes_novas_do_pool_herdam_o_user_agent_da_principal():
    vistos: list[str] = []

    async def cred():
        return "aluno", "senha"

    async def main():
        principal = _cliente(vistos, user_agent="meu-app/1.0")
        pool = PoolSigaa(principal, lambda: _cliente(vistos), maximo=2, credenciais=cred)
        await pool._nova_sessao()  # noqa: SLF001 - abre a sessão extra sem depender da heurística do paralelo
        await principal.close()

    asyncio.run(main())
    assert vistos and set(vistos) == {"meu-app/1.0"}
