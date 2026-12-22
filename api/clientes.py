"""A fábrica dos ``SigaaClient`` da API: logados e anônimos saem daqui, com a MESMA política.

Endereço, ritmo, conexões e o teto GLOBAL de requisições simultâneas (``Carga``) valem pros dois. Nenhum outro
lugar da API cria ``SigaaClient``: um criado por fora escaparia do teto que protege o SIGAA.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx

from sigaa.client import Carga, SigaaClient, transporte
from sigaa.credencial import Credencial

from .cache_dados import cache
from .config import config

#: no máximo N sessões anônimas navegando ao mesmo tempo (as rotas públicas não têm token:
#: sem isso, um cliente qualquer poderia martelar o SIGAA abrindo sessões em paralelo)
MAX_ANONIMOS = 4
#: intervalo mínimo entre pedidos de uma sessão anônima (s); vale o maior entre este e o ``MIN_INTERVALO``
INTERVALO_ANONIMO = 0.35


class Clientes:
    def __init__(self) -> None:
        #: o teto global: uma vaga por requisição em voo, somando alunos e rotas públicas
        self.carga = Carga(config.MAX_CONCORRENCIA_SIGAA)
        self._anonimos = asyncio.Semaphore(MAX_ANONIMOS)
        self._transporte_unico: httpx.AsyncHTTPTransport | None = None  # só com TRANSPORTE_COMPARTILHADO (ver config)

    def logado(self, credencial: Credencial | None = None) -> SigaaClient:
        """Um cliente pra sessão de um aluno, ainda SEM login. Quem pede faz o login e fecha. Só ele recebe o cache
        de dado público: o anônimo não lê o que exige login."""
        return self._novo(credenciais=credencial, min_interval=config.MIN_INTERVALO, reusar_views=config.REUSAR_VIEWS, cache=cache)

    @asynccontextmanager
    async def anonimo(self) -> AsyncIterator[SigaaClient]:
        """Um cliente SEM login, criado por requisição e fechado no fim (rotas /v1/publico).

        Cada requisição pública abre a sua própria sessão: o JSF do SIGAA guarda o estado da tela no
        servidor, então duas requisições não podem dividir a mesma. Acima de ``MAX_ANONIMOS``, espera."""
        async with self._anonimos:
            c = self._novo(min_interval=max(INTERVALO_ANONIMO, config.MIN_INTERVALO))
            try:
                yield c
            finally:
                await c.close()

    def _novo(self, **kw: Any) -> SigaaClient:
        if config.TRANSPORTE_COMPARTILHADO and self._transporte_unico is None:
            n = max(config.MAX_CONCORRENCIA_SIGAA * 2, 64)
            self._transporte_unico = transporte(http2=config.HTTP2, max_conexoes=n, keepalive=n)
        return SigaaClient(
            config.SIGAA_URL,
            transport=self._transporte_unico,
            folga=config.MIN_FOLGA,
            http2=config.HTTP2,
            conexoes=config.CONEXOES_POR_SESSAO,
            limite=self.carga,
            **kw,
        )

    async def fechar(self) -> None:
        if self._transporte_unico is not None:
            await self._transporte_unico.aclose()
            self._transporte_unico = None


clientes = Clientes()
