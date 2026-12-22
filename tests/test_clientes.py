"""A fábrica única de ``SigaaClient`` (api/clientes.py) e a leitura única do ambiente (sigaa/config.py) — sem rede."""

import asyncio
import re
from pathlib import Path

import httpx
import pytest

from api import clientes as M
from api.clientes import Clientes
from api.config import config
from api.main import app
from sigaa.config import config as config_lib
from sigaa.errors import SigaaOcupado

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    monkeypatch.setattr(config, "SIGAA_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(config, "MAX_CONCORRENCIA_SIGAA", 1)
    monkeypatch.setattr(config_lib, "ESPERA_MAX_S", 0.05)


def test_anonimo_e_logado_dividem_o_mesmo_teto_global():
    async def main():
        fabrica = Clientes()
        logado = fabrica.logado()
        async with fabrica.anonimo() as anonimo, fabrica.carga:  # a única vaga está ocupada
            for c in (logado, anonimo):
                with pytest.raises(SigaaOcupado):
                    await c.get("/sigaa/qualquer")
        await logado.close()
        assert fabrica.carga.em_voo == 0

    asyncio.run(main())


def test_rota_publica_responde_503_com_o_teto_cheio(monkeypatch):
    async def main():
        fabrica = Clientes()
        monkeypatch.setattr("api.routes.consultas.clientes", fabrica)
        async with fabrica.carga, httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            return await c.get("/v1/publico/cursos", headers={"Cache-Control": "no-cache"})

    r = asyncio.run(main())
    assert r.status_code == 503 and r.json()["erro"]["codigo"] == "sigaa_ocupado"


def test_anonimo_segue_a_config_da_api_e_fecha_no_fim(monkeypatch):
    monkeypatch.setattr(config, "MIN_FOLGA", 0.7)

    async def main():
        async with Clientes().anonimo() as c:
            assert c.base_url == "http://127.0.0.1:9" and c._folga == 0.7
            assert c._min_interval == M.INTERVALO_ANONIMO  # mais lento que o das sessões logadas
            assert not c.credencial.disponivel
        assert c._http.is_closed
        monkeypatch.setattr(config, "MIN_INTERVALO", 2.0)
        async with Clientes().anonimo() as c:
            assert c._min_interval == 2.0

    asyncio.run(main())


def test_no_maximo_n_sessoes_anonimas_ao_mesmo_tempo():
    async def main():
        fabrica = Clientes()
        abertas = pico = 0

        async def uma():
            nonlocal abertas, pico
            async with fabrica.anonimo():
                abertas += 1
                pico = max(pico, abertas)
                await asyncio.sleep(0.01)
                abertas -= 1

        await asyncio.gather(*[uma() for _ in range(M.MAX_ANONIMOS * 3)])
        assert pico == M.MAX_ANONIMOS

    asyncio.run(main())


def _que_contem(padrao: str, *pastas: str) -> set[str]:
    return {str(p.relative_to(RAIZ)) for d in pastas for p in (RAIZ / d).rglob("*.py") if re.search(padrao, p.read_text(encoding="utf-8"))}


def test_so_um_modulo_le_o_ambiente_e_so_a_fabrica_cria_cliente_na_api():
    assert _que_contem(r"os\.(getenv|environ\b(?!``))", "sigaa", "api") == {"sigaa/config.py"}
    assert _que_contem(r"(?<!`)\bSigaaClient\(", "api") == {"api/clientes.py"}
