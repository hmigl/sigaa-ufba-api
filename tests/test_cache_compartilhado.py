"""O cache compartilhado (L2) é DECLARADO no serviço e INJETADO no cliente — sem rede e sem trocar atributo de módulo."""

import asyncio
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from sigaa.cache import Cache, compartilhado
from sigaa.client import SigaaClient
from sigaa.pool import PoolSigaa
from sigaa.services import consultas as S

RAIZ = Path(__file__).resolve().parents[1]


def _cliente(log: list[str], cache: Cache | None = None) -> SigaaClient:
    def responder(req: httpx.Request) -> httpx.Response:
        log.append(req.url.path)
        return httpx.Response(200, html="<html><body>ok</body></html>")

    return SigaaClient("http://sigaa.test", transport=httpx.MockTransport(responder), min_interval=0, folga=0, cache=cache)


@compartilhado(60)
async def _servico(c: SigaaClient, x: int) -> list[int]:
    await c.get("/sigaa/tela")
    return [x]


@compartilhado(60, quando=lambda a: bool(a["ano"]))
async def _depende(c: SigaaClient, ano: int | None = None) -> int:
    await c.get("/sigaa/tela")
    return ano or 0


def test_importar_a_api_nao_mexe_nos_servicos():
    codigo = (
        "import importlib, pkgutil, sigaa.services as p\n"
        "mods = [importlib.import_module(m.name) for m in pkgutil.iter_modules(p.__path__, 'sigaa.services.')]\n"
        "antes = [dict(vars(m)) for m in mods]\n"
        "import api.main\n"
        "print([(m.__name__, k) for m, a in zip(mods, antes) for k, v in vars(m).items() if a.get(k) is not v and not hasattr(v, '__path__')])\n"
    )
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"


def test_sem_cache_injetado_cada_chamada_vai_ao_sigaa():
    async def main():
        log: list[str] = []
        async with _cliente(log) as c:
            assert c.cache is None
            assert await _servico(c, 1) == await _servico(c, 1) == [1]
        assert len(log) == 2

    asyncio.run(main())


def test_clientes_com_o_mesmo_cache_dividem_e_com_outro_nao():
    async def main():
        log: list[str] = []
        cache = Cache()
        async with _cliente(log, cache) as a, _cliente(log, cache) as b, _cliente(log, Cache()) as outro:
            assert await _servico(a, 1) == await _servico(b, 1) == [1]
            assert len(log) == 1 and cache.stats["l2_hit"] == 1
            await _servico(outro, 1)
            assert len(log) == 2
            cache.ligado = False
            await _servico(b, 1)
            assert len(log) == 3

    asyncio.run(main())


def test_quando_separa_o_que_depende_do_aluno():
    async def main():
        log: list[str] = []
        cache = Cache()
        async with _cliente(log, cache) as a, _cliente(log, cache) as b:
            await _depende(a)
            await _depende(b)
            assert len(log) == 2  # sem ano a resposta é do aluno: nunca entra
            await _depende(a, 2026)
            await _depende(b, ano=2026)
            assert len(log) == 3

    asyncio.run(main())


def test_calendario_so_e_publico_com_periodo_ou_id():
    vale = S.calendario.compartilhada.vale
    base = {"ano": None, "periodo": None, "ead": False, "id_calendario": None}
    assert not vale(base) and not vale({**base, "ano": 2026})
    assert vale({**base, "ano": 2026, "periodo": 1}) and vale({**base, "id_calendario": 7})


def test_sessao_extra_do_pool_usa_o_cache_da_principal():
    async def main():
        cache = Cache()
        principal, extra = _cliente([], cache), _cliente([])
        pool = PoolSigaa(principal, lambda: extra)
        pool._adotar(extra)
        assert extra.cache is cache
        await principal.close()
        await extra.close()

    asyncio.run(main())


def test_fabrica_da_api_injeta_o_cache_so_no_logado():
    from api.cache_dados import cache
    from api.clientes import Clientes

    async def main():
        fabrica = Clientes()
        logado = fabrica.logado()
        assert logado.cache is cache
        await logado.close()
        async with fabrica.anonimo() as c:  # o compartilhado exige login: o anônimo não lê nem grava
            assert c.cache is None

    asyncio.run(main())


def test_politica_http_le_a_declaracao_do_servico():
    from api import cache as C
    from sigaa.services import oferta as O

    for path, fn in {
        "/v1/consultas/turmas": S.buscar_turmas, "/v1/consultas/turmas/7": S.turma, "/v1/consultas/turmas/7/processamento": S.processamento_turma,
        "/v1/consultas/turmas/filtros": S.opcoes_turmas, "/v1/consultas/turmas/historico": O.turmas_do_componente,
        "/v1/consultas/componentes": S.buscar_componentes, "/v1/consultas/componentes/filtros": S.opcoes_componentes,
        "/v1/consultas/componentes/7": S.componente, "/v1/consultas/estruturas": S.buscar_estruturas, "/v1/consultas/estruturas/7": S.estrutura,
        "/v1/consultas/cursos": S.buscar_cursos, "/v1/consultas/cursos/ids": S.cursos_com_id, "/v1/consultas/unidades": S.buscar_unidades,
        "/v1/consultas/unidades/tipos": S.tipos_unidade, "/v1/calendario/lista": S.listar_calendarios,
    }.items():
        pol = C.politica(path, {})
        assert (pol.escopo, pol.ttl) == (C.COMPARTILHADO, fn.compartilhada.ttl), path


def test_rota_compartilhada_sobre_servico_nao_declarado_falha_no_import():
    from api import cache as C

    with pytest.raises(TypeError, match="declaracao_prazo_maximo"):  # documento emitido PRO ALUNO
        C._do_servico(S.declaracao_prazo_maximo, swr=60)
