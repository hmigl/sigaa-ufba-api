"""Cache COMPARTILHADO de serviço: dado público do SIGAA reaproveitado entre alunos.

Quem DECLARA é o serviço, na própria função, com :func:`compartilhado`: diz que a resposta não depende de quem está
logado e por quanto tempo vale. Quem ESCOLHE o cache é quem cria o cliente: ``SigaaClient(cache=Cache())``. Sem
``cache``, toda chamada vai ao SIGAA. Clientes com o mesmo :class:`Cache` dividem o resultado: o ``/planejamento`` do
aluno B reaproveita a oferta e os pré-requisitos que o aluno A do mesmo curso já buscou.

Backends (onde as entradas ficam):

* :class:`Memoria` (padrão): LRU com limite de bytes, por processo.
* :class:`Redis`: compartilhado entre processos. Entrada ``sensivel`` (dado de aluno) só vai pro Redis CIFRADA e a
  cifra leva a própria CHAVE dentro (copiar o valor de um aluno pra chave de outro não serve: é recusado); chave de
  aluno (``u:``) em texto claro no Redis é ignorada. Sem segredo, dado de aluno fica só na memória local.

Quem CHAMA pode pedir dado novo e saber a idade do que recebeu: :func:`leitura`.

A API guarda as respostas HTTP dela no mesmo backend (``api/cache_dados.py``).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import contextvars
import functools
import hashlib
import inspect
import json
import logging
import time
import typing
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Iterator

log = logging.getLogger("sigaa_api.cache")


# ====================================================================== entrada
@dataclass
class Entrada:
    """Um valor serializado guardado no cache."""

    corpo: bytes = field(repr=False)  # pode ser dado de aluno: não vai pra repr/traceback
    criado: float  # time.time() de quando o dado veio do SIGAA
    ttl: float  # segundos de "fresco"
    swr: float = 0.0  # segundos extras em que ainda serve STALE (e revalida em 2º plano)
    sensivel: bool = False
    _tam: int = field(default=0, repr=False)  # tamanho contabilizado quando entrou na memória

    # ------------------------------------------------------------ estado
    def idade(self, agora: float | None = None) -> float:
        return max(0.0, (agora or time.time()) - self.criado)

    def fresca(self, agora: float | None = None) -> bool:
        return self.idade(agora) < self.ttl

    def servivel(self, agora: float | None = None) -> bool:
        return self.idade(agora) < self.ttl + self.swr

    @property
    def tamanho(self) -> int:
        return len(self.corpo) + 200

    # ------------------------------------------------------ serialização
    def _cabecalho(self) -> dict[str, Any]:
        return {"c": self.criado, "t": self.ttl, "s": self.swr, "x": self.sensivel}

    @staticmethod
    def _campos(cab: dict[str, Any]) -> dict[str, Any]:
        return {"criado": cab["c"], "ttl": cab["t"], "swr": cab["s"], "sensivel": cab["x"]}

    def para_bytes(self) -> bytes:
        cab = json.dumps(self._cabecalho(), separators=(",", ":")).encode()
        return len(cab).to_bytes(4, "big") + cab + self.corpo

    @classmethod
    def de_bytes(cls, dados: bytes) -> typing.Self:
        n = int.from_bytes(dados[:4], "big")
        return cls(corpo=dados[4 + n :], **cls._campos(json.loads(dados[4 : 4 + n])))


# ===================================================================== backends
class Backend:
    nome = "?"

    async def obter(self, chave: str) -> Entrada | None:  # pragma: no cover - interface
        raise NotImplementedError

    async def gravar(self, chave: str, e: Entrada) -> None:  # pragma: no cover
        raise NotImplementedError

    async def apagar_prefixo(self, prefixo: str) -> int:  # pragma: no cover
        raise NotImplementedError

    async def limpar(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def info(self) -> dict[str, Any]:
        return {"backend": self.nome}

    async def fechar(self) -> None:
        pass


class Memoria(Backend):
    """LRU por bytes. Leitura/escrita O(1), sem lock (asyncio é single-thread)."""

    nome = "memoria"

    def __init__(self, max_bytes: int = 256 * 1024 * 1024, max_itens: int = 100_000) -> None:
        self.max_bytes, self.max_itens = max_bytes, max_itens
        self._d: OrderedDict[str, Entrada] = OrderedDict()
        self.bytes = 0
        self.despejos = 0

    async def obter(self, chave: str) -> Entrada | None:
        e = self._d.get(chave)
        if e is None:
            return None
        if not e.servivel():
            self._remover(chave)
            return None
        self._d.move_to_end(chave)
        return e

    def obter_sync(self, chave: str) -> Entrada | None:
        e = self._d.get(chave)
        if e is not None and e.servivel():
            self._d.move_to_end(chave)
            return e
        return None

    async def gravar(self, chave: str, e: Entrada) -> None:
        e._tam = e.tamanho
        if e._tam > self.max_bytes // 4:
            return
        self._remover(chave)
        self._d[chave] = e
        self.bytes += e._tam
        while self._d and (self.bytes > self.max_bytes or len(self._d) > self.max_itens):
            velho, ev = self._d.popitem(last=False)
            self.bytes -= ev._tam
            self.despejos += 1

    def _remover(self, chave: str) -> None:
        ev = self._d.pop(chave, None)
        if ev is not None:
            self.bytes -= ev._tam

    async def apagar_prefixo(self, prefixo: str) -> int:
        alvo = [k for k in self._d if k.startswith(prefixo)]
        for k in alvo:
            self._remover(k)
        return len(alvo)

    async def limpar(self) -> None:
        self._d.clear()
        self.bytes = 0

    def info(self) -> dict[str, Any]:
        return {"backend": self.nome, "itens": len(self._d), "bytes": self.bytes, "max_bytes": self.max_bytes, "despejos": self.despejos}


class Redis(Backend):
    """Redis (``redis.asyncio``) com cifragem das entradas sensíveis.

    Por cima dele fica uma :class:`Memoria` pequena (L0, por processo) pra que o HIT quente não
    pague nem a ida ao Redis; o L0 vive pouco (``l0_ttl``) pra não divergir entre workers.
    ``tipo``: a classe das entradas lidas de volta (quem guarda uma subclasse de :class:`Entrada` passa a dela)."""

    nome = "redis"

    def __init__(self, url: str, *, segredo: bytes | None, prefixo: str = "sigaa:", l0_bytes: int = 64 * 1024 * 1024, l0_ttl: float = 5.0,
                 tipo: type[Entrada] = Entrada) -> None:
        import redis.asyncio as aioredis  # dependência opcional

        self._r = aioredis.from_url(url, socket_timeout=2.0, socket_connect_timeout=2.0)
        self.prefixo, self._tipo = prefixo, tipo
        self._fernet = None
        if segredo:
            from cryptography.fernet import Fernet

            chave = base64.urlsafe_b64encode(hashlib.sha256(b"sigaa-cache-fernet\x00" + segredo).digest())
            self._fernet = Fernet(chave)
        self.l0 = Memoria(l0_bytes)
        self.l0_ttl = l0_ttl
        self._l0_quando: dict[str, float] = {}
        self.erros = 0
        self.local_sensivel = Memoria(l0_bytes)  # dado de aluno quando não há segredo

    async def obter(self, chave: str) -> Entrada | None:
        e = await self.l0.obter(chave)
        if e is not None and time.monotonic() - self._l0_quando.get(chave, 0) < self.l0_ttl:
            return e
        if self._fernet is None:
            e2 = await self.local_sensivel.obter(chave)
            if e2 is not None:
                return e2
        try:
            dados = await self._r.get(self.prefixo + chave)
        except Exception as ex:  # noqa: BLE001 - Redis fora do ar não derruba a API
            self.erros += 1
            log.warning("redis get falhou: %s", ex)
            return e
        if dados is None:
            return None
        if dados[:1] == b"F":
            if self._fernet is None:
                return None
            try:
                claro = self._fernet.decrypt(dados[1:])
            except Exception:  # noqa: BLE001 - segredo trocado: trata como ausente
                return None
            n = int.from_bytes(claro[:4], "big")
            if claro[4 : 4 + n] != chave.encode():  # valor cifrado de OUTRA chave (de outro aluno) copiado pra cá
                self.erros += 1
                log.warning("redis: entrada cifrada fora da sua chave — ignorada")
                return None
            dados = claro[4 + n :]
        elif chave.startswith("u:"):
            return None  # dado de aluno só existe cifrado: em claro numa chave de aluno = injetado
        else:
            dados = dados[1:]
        e = self._tipo.de_bytes(dados)
        if not e.servivel():
            return None
        await self.l0.gravar(chave, e)
        self._l0_quando[chave] = time.monotonic()
        return e

    async def gravar(self, chave: str, e: Entrada) -> None:
        await self.l0.gravar(chave, e)
        self._l0_quando[chave] = time.monotonic()
        if e.sensivel and self._fernet is None:
            await self.local_sensivel.gravar(chave, e)  # nunca vai pro Redis em claro
            return
        dados = e.para_bytes()
        if e.sensivel:  # a chave vai DENTRO da cifra: o valor só vale nesta chave
            ck = chave.encode()
            dados = b"F" + self._fernet.encrypt(len(ck).to_bytes(4, "big") + ck + dados)
        else:
            dados = b"P" + dados
        try:
            await self._r.set(self.prefixo + chave, dados, ex=max(1, int(e.ttl + e.swr) + 1))
        except Exception as ex:  # noqa: BLE001
            self.erros += 1
            log.warning("redis set falhou: %s", ex)

    async def apagar_prefixo(self, prefixo: str) -> int:
        n = await self.l0.apagar_prefixo(prefixo) + await self.local_sensivel.apagar_prefixo(prefixo)
        try:
            async for k in self._r.scan_iter(match=self.prefixo + prefixo + "*", count=500):
                await self._r.delete(k)
                n += 1
        except Exception as ex:  # noqa: BLE001
            self.erros += 1
            log.warning("redis delete falhou: %s", ex)
        return n

    async def limpar(self) -> None:
        await self.apagar_prefixo("")

    def info(self) -> dict[str, Any]:
        return {"backend": self.nome, "cifrado": self._fernet is not None, "l0": self.l0.info(), "erros": self.erros}

    async def fechar(self) -> None:
        try:
            await self._r.aclose()
        except Exception:  # noqa: BLE001 - fechar no desligamento é melhor esforço  # nosec B110
            pass


# ================================================================== singleflight
_FALHOU = object()


class Singleflight:
    """Pedidos iguais ao mesmo tempo = UMA execução; os outros esperam o mesmo resultado."""

    def __init__(self) -> None:
        self._voo: dict[str, asyncio.Future] = {}
        self.juntados = 0

    def em_voo(self, chave: str) -> asyncio.Future | None:
        f = self._voo.get(chave)
        return f if f is not None and not f.done() else None

    def iniciar(self, chave: str) -> asyncio.Future:
        f = asyncio.get_running_loop().create_future()
        self._voo[chave] = f
        return f

    def terminar(self, chave: str, f: asyncio.Future, valor: Any = None, erro: BaseException | None = None) -> None:
        if self._voo.get(chave) is f:
            del self._voo[chave]
        if not f.done():
            if isinstance(erro, Exception):
                f.set_exception(erro)
                f.exception()  # marca como "lida" (sem warning se ninguém esperava)
            else:  # sucesso, ou o líder foi cancelado (BaseException): seguidores recebem o valor/_FALHOU
                f.set_result(_FALHOU if erro is not None else valor)

    async def fazer(self, chave: str, fn: Callable[[], Awaitable[Any]]) -> Any:
        f = self.em_voo(chave)
        if f is not None:
            self.juntados += 1
            try:
                v = await asyncio.shield(f)
                if v is not _FALHOU:
                    return v
            except Exception:  # noqa: BLE001 - o líder falhou (ex.: a sessão DELE caiu): tenta por conta própria  # nosec B110
                pass
        f = self.iniciar(chave)
        try:
            v = await fn()
        except BaseException as e:
            self.terminar(chave, f, erro=e)
            raise
        self.terminar(chave, f, v)
        return v


# ==================================================================== o cache
class Cache:
    """Um backend + singleflight + contadores. Passe o MESMO pros clientes que devem dividir o dado público."""

    def __init__(self, backend: Backend | None = None) -> None:
        self.ligado = True
        self.backend: Backend = backend or Memoria()
        self.sf = Singleflight()
        self.stats: dict[str, int] = {"l2_hit": 0, "l2_miss": 0}

    def usar(self, backend: Backend) -> None:
        self.backend = backend

    def info(self) -> dict[str, Any]:
        return {"ligado": self.ligado, **self.backend.info(), "contadores": dict(self.stats), "singleflight_juntados": self.sf.juntados}


# ============================================================= quem está lendo
@dataclass
class Leitura:
    """O que um bloco :func:`leitura` pediu ao cache compartilhado e o que recebeu dele."""

    renovar_ate: float = 0.0
    criado: float | None = None  # time.time() do dado MAIS ANTIGO recebido; None = nada compartilhado foi lido

    def _anotar(self, criado: float) -> None:
        self.criado = criado if self.criado is None else min(self.criado, criado)


_leitura: contextvars.ContextVar[Leitura | None] = contextvars.ContextVar("sigaa_cache_leitura", default=None)


@contextlib.contextmanager
def leitura(renovar_ate: float = 0.0) -> Iterator[Leitura]:
    """Os serviços ``@compartilhado`` chamados neste bloco — inclusive nas tarefas criadas nele — com TTL de até
    ``renovar_ate`` segundos vão ao SIGAA mesmo com entrada fresca, e regravam o cache (``math.inf`` = todos;
    0 = nenhum). Uma busca igual já em andamento conta como nova. O objeto devolvido diz a idade do que foi lido."""
    lida = Leitura(renovar_ate)
    tok = _leitura.set(lida)
    try:
        yield lida
    finally:
        _leitura.reset(tok)


# ======================================================= declaração no serviço
@dataclass(frozen=True)
class Compartilhada:
    """O que o serviço declarou (em ``funcao.compartilhada``). A API tira daqui o escopo e o TTL da rota."""

    ttl: float
    quando: Callable[[dict[str, Any]], bool] | None = None

    def vale(self, args: dict[str, Any]) -> bool:
        """Com estes argumentos a resposta é a mesma pra qualquer aluno?"""
        return self.quando is None or self.quando(args)


_adaptadores: dict[Any, Any] = {}


def _adaptador(tipo):
    from pydantic import TypeAdapter

    a = _adaptadores.get(tipo)
    if a is None:
        a = _adaptadores[tipo] = TypeAdapter(tipo)
    return a


def _arg_chave(v: Any) -> str:
    if v is None or isinstance(v, (str, int, float, bool)):
        return repr(v)
    return repr(sorted(v.items())) if isinstance(v, dict) else repr(v)


def compartilhado(ttl: float, *, quando: Callable[[dict[str, Any]], bool] | None = None):
    """Declara que ``async def servico(c: SigaaClient, *args)`` devolve DADO PÚBLICO: o resultado fica em ``c.cache``
    por ``ttl`` segundos, SEM o aluno na chave, e vale pra qualquer cliente com o mesmo cache. Serializado em JSON
    pelo tipo de retorno anotado — cada HIT devolve um objeto NOVO (ninguém altera o objeto do outro) e o mesmo
    valor serve no Redis.

    ``quando``: recebe os argumentos (sem o cliente, com os padrões) e diz se ESTA chamada é pública; pra função que
    só depende do aluno quando falta um filtro.

    Só use em função cuja resposta NÃO depende de quem está logado."""

    def deco(fn):
        sig = inspect.signature(fn)
        try:
            tipo = typing.get_type_hints(fn).get("return", Any)
        except Exception:  # noqa: BLE001
            tipo = Any
        rotulo = f"{fn.__module__.rsplit('.', 1)[-1]}.{fn.__name__}"
        declaracao = Compartilhada(ttl, quando)

        @functools.wraps(fn)
        async def wrapper(c, *args, **kwargs):
            cache: Cache | None = c.cache
            if cache is None or not cache.ligado:
                return await fn(c, *args, **kwargs)
            ba = sig.bind(c, *args, **kwargs)
            ba.apply_defaults()
            argumentos = dict(list(ba.arguments.items())[1:])
            if not declaracao.vale(argumentos):
                return await fn(c, *args, **kwargs)
            partes = [f"{k}={_arg_chave(v)}" for k, v in argumentos.items()]
            chave = f"s:{rotulo}:" + hashlib.blake2b("|".join(partes).encode(), digest_size=12).hexdigest()
            lida = _leitura.get()
            renovar = lida is not None and ttl <= lida.renovar_ate
            e = None if renovar else await cache.backend.obter(chave)

            async def buscar() -> Entrada:
                corpo = _adaptador(tipo).dump_json(await fn(c, *args, **kwargs))
                nova = Entrada(corpo=corpo, criado=time.time(), ttl=ttl)
                await cache.backend.gravar(chave, nova)
                return nova

            if e is not None and e.fresca():
                cache.stats["l2_hit"] += 1
            else:
                cache.stats["l2_miss"] += 1
                e = await cache.sf.fazer(chave, buscar)
            if lida is not None:
                lida._anotar(e.criado)
            return _adaptador(tipo).validate_json(e.corpo)

        wrapper.compartilhada = declaracao
        return wrapper

    return deco
