"""O dono único da credencial da sessão (sigaa/credencial.py) e o relogin único do cliente e do pool — sem rede."""

import asyncio

import pytest

from sigaa.client import URL_PORTAL, Page, SigaaClient
from sigaa.errors import CredenciaisInvalidas, SessaoExpirada
from sigaa.pool import PoolSigaa


class Falso(SigaaClient):
    """Login sem rede; a senha ``errada`` é recusada. ``tentativas`` soma as de todas as sessões do teste."""

    tentativas: list[str] = []

    def __init__(self, **kw):
        super().__init__("http://sigaa.invalid", **kw)

    async def login(self, usuario, senha):
        Falso.tentativas.append(senha)
        await asyncio.sleep(0)
        if senha == "errada":
            raise CredenciaisInvalidas("Usuário e/ou senha inválidos.")
        self.logado = True

    async def logout(self):
        self.logado = False


@pytest.fixture(autouse=True)
def zerar():
    Falso.tentativas = []


def _senha(valor):
    async def obter():
        return "aluno", valor

    return obter


async def _caida(s):
    raise SessaoExpirada("caiu")


def _cai_uma_vez():
    vezes = []

    async def fluxo(s):
        vezes.append(s)
        if len(vezes) == 1:
            raise SessaoExpirada("caiu")
        return "ok"

    return fluxo


def test_senha_recusada_no_relogin_nao_e_tentada_de_novo():
    async def main():
        c = Falso(credenciais=_senha("errada"))
        with pytest.raises(CredenciaisInvalidas):
            await c.executar(_caida)
        with pytest.raises(SessaoExpirada):
            await c.executar(_caida)
        await c.close()

    asyncio.run(main())
    assert Falso.tentativas == ["errada"]


def test_fluxo_pelo_pool_solta_a_soup_do_portal_guardado():
    async def main():
        c = Falso()
        pool = PoolSigaa(c, Falso, maximo=1)
        page = Page(url="http://sigaa.invalid" + URL_PORTAL, status=200, content=b"<html><p>oi</p></html>", content_type="text/html")
        c._guardar(URL_PORTAL, page)

        async def fluxo(s):
            assert page.soup.p.text == "oi"

        await c.executar(fluxo)
        assert page._soup is None
        await pool.fechar()

    asyncio.run(main())


def test_credencial_esquecida_nao_entrega_mais_a_senha_nem_aparece_no_repr():
    from sigaa.credencial import Credencial

    async def main():
        cred = Credencial(_senha("segredo"))
        assert cred.disponivel and await cred.obter() == ("aluno", "segredo")
        assert "segredo" not in repr(cred) and "aluno" not in repr(cred)
        cred.esquecer()
        cred.esquecer()  # repetir não é erro
        assert not cred.disponivel
        with pytest.raises(SessaoExpirada):
            await cred.obter()
        assert not Credencial().disponivel

    asyncio.run(main())


def test_esquecer_vale_pra_principal_pras_extras_e_pro_pool():
    from sigaa.credencial import Credencial

    async def main():
        cred = Credencial(_senha("boa"))
        pool = PoolSigaa(Falso(credenciais=cred), Falso, maximo=3)
        await pool.aquecer(2)
        assert pool.tamanho == 2
        assert await pool.executar(_cai_uma_vez()) == "ok"  # reloga
        antes = len(Falso.tentativas)

        cred.esquecer()
        for s in list(pool.sessoes):
            with pytest.raises(SessaoExpirada):
                await s.relogar()
        assert pool.crescer(1) == 0
        with pytest.raises(SessaoExpirada):
            await pool.executar(_caida)
        assert len(Falso.tentativas) == antes
        await pool.fechar()

    asyncio.run(main())


def test_senha_recusada_ao_abrir_sessao_extra_vale_pra_principal():
    async def main():
        principal = Falso(credenciais=_senha("errada"))
        pool = PoolSigaa(principal, Falso, maximo=2)
        await pool.aquecer(2)
        assert pool.tamanho == 1
        assert await principal.executar(lambda s: asyncio.sleep(0, "ok")) == "ok"  # a sessão viva segue
        with pytest.raises(SessaoExpirada):
            await principal.executar(_caida)
        await pool.fechar()

    asyncio.run(main())
    assert Falso.tentativas == ["errada"]
