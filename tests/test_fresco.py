"""``?fresco=true`` e a idade do dado atravessando as duas camadas: resposta HTTP (L1) e serviço compartilhado (L2)."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from api import cache as C
from api.deps import SessaoAtual
from sigaa.cache import Cache, compartilhado, leitura
from tests.test_cache import A, B, _cli, limpo  # noqa: F401

pytestmark = pytest.mark.asyncio

VAGAS, ESTRUTURA = "/v1/consultas/turmas", "/v1/consultas/estruturas/7"
HISTORICO, LOTE = "/v1/consultas/turmas/historico", "/v1/consultas/turmas/historico/lote"
PLANO = "/v1/planejamento/matricula"


def _app(ch: dict[str, int]) -> FastAPI:
    app = FastAPI()
    cliente = SimpleNamespace(cache=C.cache)

    def conta(nome: str) -> int:
        ch[nome] = ch.get(nome, 0) + 1
        return ch[nome]

    @compartilhado(600)
    async def vagas(c) -> int:
        return conta("vagas")

    @compartilhado(86400)
    async def estrutura(c) -> int:
        return conta("estrutura")

    @app.get(VAGAS)
    async def r_vagas(sess: SessaoAtual, x: int = 0):
        return {"vagas": await vagas(cliente)}

    @app.get(ESTRUTURA)
    async def r_estrutura(sess: SessaoAtual):
        return {"estrutura": await estrutura(cliente)}

    @compartilhado(6 * 3600)
    async def historico(c, codigo: str) -> int:
        return conta(codigo)

    @app.get(HISTORICO)
    async def r_historico(sess: SessaoAtual, componente: str):
        return await historico(cliente, componente)

    @app.get(LOTE)
    async def r_lote(sess: SessaoAtual, componentes: str):
        return await asyncio.gather(*(historico(cliente, x) for x in componentes.split(",")))

    @app.get(PLANO)
    async def r_plano(sess: SessaoAtual):
        # como no pool: os serviços rodam em tarefas filhas da requisição
        v, e = await asyncio.gather(vagas(cliente), estrutura(cliente))
        return {"vagas": v, "estrutura": e}

    app.add_middleware(C.CacheHTTP)
    return app


def _envelhecer(segundos: float) -> None:
    for chave, e in C.cache.backend._d.items():
        if chave.startswith("s:"):
            e.criado -= segundos


@pytest.mark.parametrize("rota,campo", [(VAGAS, "vagas"), (ESTRUTURA, "estrutura")])
async def test_fresco_na_consulta_compartilhada_vai_ao_servico_e_atualiza_o_l2(rota, campo):
    ch: dict[str, int] = {}
    async with _cli(_app(ch)) as c:
        assert (await c.get(rota, headers=A)).json() == {campo: 1}
        r = await c.get(f"{rota}?fresco=true", headers=A)
        assert r.headers["x-cache"] == "BYPASS" and r.json() == {campo: 2}
        r = await c.get(f"{rota}?x=1", headers=B)  # outra chave no L1: quem responde é o L2
        assert r.headers["x-cache"] == "MISS" and r.json() == {campo: 2}


async def test_fresco_na_composta_renova_so_o_que_muda_rapido():
    ch: dict[str, int] = {}
    async with _cli(_app(ch)) as c:
        assert (await c.get(PLANO, headers=A)).json() == {"vagas": 1, "estrutura": 1}
        r = await c.get(f"{PLANO}?fresco=true", headers=A)
        assert r.headers["x-cache"] == "BYPASS" and r.json() == {"vagas": 2, "estrutura": 1}


async def test_fresco_no_lote_nao_refaz_cada_componente():
    """Um pedido forçado do lote valia até 80 buscas no SIGAA e contava como 1 no teto por minuto."""
    ch: dict[str, int] = {}
    async with _cli(_app(ch)) as c:
        await c.get(f"{LOTE}?componentes=A,B", headers=A)
        _envelhecer(400)
        r = await c.get(f"{LOTE}?componentes=A,B,C&fresco=true", headers=A)
        assert r.json() == [1, 1, 1] and ch == {"A": 1, "B": 1, "C": 1}  # só o que faltava
        assert int(r.headers["age"]) >= 400  # e a idade não finge que é novo
        r = await c.get(f"{HISTORICO}?componente=A&fresco=true", headers=A)  # um de cada vez: renova
        assert r.json() == 2
        assert (await c.get(f"{LOTE}?componentes=A,B&fresco=true", headers=A)).json() == [2, 1]


async def test_passou_do_teto_de_fresco_nao_fura_o_l2():
    ch: dict[str, int] = {}
    async with _cli(_app(ch)) as c:
        await c.get(VAGAS, headers=A)
        for x in range(C.config.MAX_FRESCO_POR_MIN + 5):  # x diferente: cada pedido falta no L1
            await c.get(f"{VAGAS}?x={x}&fresco=true", headers=A)
    assert ch["vagas"] == 1 + C.config.MAX_FRESCO_POR_MIN


async def test_l1_da_consulta_compartilhada_herda_a_idade_do_l2():
    ch: dict[str, int] = {}
    async with _cli(_app(ch)) as c:
        await c.get(VAGAS, headers=A)
        _envelhecer(400)
        r = await c.get(f"{VAGAS}?x=1", headers=A)
        assert r.headers["x-cache"] == "MISS" and 400 <= int(r.headers["age"]) < 410
        assert 190 <= int(r.headers["cache-control"].split("max-age=")[1].split(",")[0]) <= 200
        r = await c.get(f"{VAGAS}?x=1&fresco=true", headers=A)
        assert int(r.headers["age"]) < 5


async def test_l1_da_composta_conta_a_idade_da_montagem():
    ch: dict[str, int] = {}
    async with _cli(_app(ch)) as c:
        await c.get(VAGAS, headers=A)
        _envelhecer(400)
        r = await c.get(PLANO, headers=A)
        assert r.json()["vagas"] == 1 and int(r.headers["age"]) < 5


async def test_leitura_diz_a_idade_do_dado_mais_antigo():
    @compartilhado(600)
    async def servico(c, x: int) -> int:
        return x

    c = SimpleNamespace(cache=Cache())
    with leitura() as vazia:
        pass
    assert vazia.criado is None
    await servico(c, 1)
    for e in c.cache.backend._d.values():
        e.criado -= 100
    with leitura() as lida:
        await asyncio.gather(servico(c, 1), servico(c, 2))
    assert 100 <= time.time() - lida.criado < 105
