"""O cache do PROCESSO da API (``cache``): o de dado público da biblioteca (``sigaa/cache.py``) mais o que só a API tem —
respostas HTTP prontas e dado de ALUNO.

A fábrica (``api/clientes.py``) injeta ``cache`` nos clientes logados e o middleware (``api/cache.py``) guarda nele as
respostas. Fica num módulo à parte porque os dois precisam dele, e o middleware depende das sessões, que dependem da
fábrica.

Chaves de aluno usam HMAC(segredo, hash do usuário) — nunca o login nem o token em claro. O segredo passa por scrypt
antes de virar chave (HMAC e Fernet com subchaves separadas); segredo com menos de ``SIGAA_API_CACHE_SEGREDO_MIN``
caracteres é recusado (vale o aleatório por processo).
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from sigaa.cache import Cache, Entrada, Memoria, Redis

from .config import config

log = logging.getLogger("sigaa_api.cache")

#: tipos de conteúdo que valem a pena comprimir
COMPRIMIVEIS = ("json", "text/", "xml", "javascript", "calendar")


@dataclass
class Resposta(Entrada):
    """Uma resposta HTTP pronta: o corpo com status, cabeçalhos, ETag e a versão gzip."""

    status: int = 200
    headers: list[tuple[str, str]] = field(default_factory=list)
    etag: str = ""
    _gz: bytes | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not self.etag:
            self.etag = '"' + hashlib.blake2b(self.corpo, digest_size=12).hexdigest() + '"'

    @property
    def tamanho(self) -> int:
        return super().tamanho + (len(self._gz) if self._gz else 0)

    def header(self, nome: str) -> str | None:
        nome = nome.lower()
        return next((v for k, v in self.headers if k.lower() == nome), None)

    def gz(self) -> bytes | None:
        """Corpo comprimido (calculado uma vez e guardado). ``None`` = não compensa."""
        if self._gz is None:
            ct = (self.header("content-type") or "").lower()
            if len(self.corpo) < 800 or not any(t in ct for t in COMPRIMIVEIS):
                self._gz = b""
            else:
                self._gz = gzip.compress(self.corpo, compresslevel=6, mtime=0)
                if len(self._gz) >= len(self.corpo):
                    self._gz = b""
        return self._gz or None

    def _cabecalho(self) -> dict[str, Any]:
        return {**super()._cabecalho(), "st": self.status, "h": self.headers, "e": self.etag}

    @staticmethod
    def _campos(cab: dict[str, Any]) -> dict[str, Any]:
        # o cache de serviço guarda ``Entrada`` no mesmo Redis: sem os campos HTTP, valem os padrões
        http = {"status": cab.get("st", 200), "headers": [tuple(h) for h in cab.get("h", ())], "etag": cab.get("e", "")}
        return {**Entrada._campos(cab), **http}


#: segredo menor que isso é recusado; menor que o recomendado só gera aviso
SEGREDO_RECOMENDADO = 32


def derivar_segredo(seg: bytes) -> bytes:
    """Chave-mestra do cache a partir do ``SIGAA_API_CACHE_SEGREDO``: scrypt (custo de memória),
    pra quem tem uma cópia do Redis não conseguir testar segredos fracos em massa — com o segredo
    em mãos ele recalcularia o HMAC dos logins (matrículas são enumeráveis) e abriria a cifra.
    Sal fixo: todos os workers precisam chegar na mesma chave."""
    return hashlib.scrypt(seg, salt=b"sigaa-api-cache-v1", n=2**14, r=8, p=1, dklen=32)


def _avisar_redis(url: str, com_segredo: bool) -> None:
    u = urlparse(url)
    local = u.scheme == "unix" or (u.hostname or "") in ("localhost", "127.0.0.1", "::1")
    if u.scheme == "redis" and not local:
        log.warning("SIGAA_API_CACHE_URL sem TLS pra um Redis fora desta máquina: use rediss:// (o dado compartilhado e as chaves trafegam em claro)")
    if not u.password and not local:
        log.warning("SIGAA_API_CACHE_URL sem senha: qualquer um que alcance o Redis lê e ENVENENA o cache compartilhado")
    if not com_segredo:
        log.warning("Redis sem SIGAA_API_CACHE_SEGREDO: dado de aluno fica só na memória deste processo (não vai pro Redis)")


class CacheAPI(Cache):
    """Configurado por variáveis de ambiente (ver ``api/config.py``):

    * ``SIGAA_API_CACHE`` (padrão ``true``) — liga/desliga tudo;
    * ``SIGAA_API_CACHE_URL`` — ``redis://...`` pra compartilhar entre workers (padrão: memória);
    * ``SIGAA_API_CACHE_SEGREDO`` — segredo do HMAC das chaves de aluno e da cifra no Redis
      (sem ele: aleatório por processo e dado de aluno nunca sai da memória local);
    * ``SIGAA_API_CACHE_SEGREDO_MIN`` (padrão 16) — segredo mais curto que isso é recusado;
    * ``SIGAA_API_CACHE_MAX_MB`` (padrão 256) — teto da memória.
    """

    def __init__(self) -> None:
        super().__init__()
        self.ligado = config.CACHE
        seg = config.CACHE_SEGREDO
        minimo = config.CACHE_SEGREDO_MIN
        if seg and len(seg) < minimo:
            log.error("SIGAA_API_CACHE_SEGREDO com %d caracteres (mínimo %d): IGNORADO — vale um aleatório por processo", len(seg), minimo)
            seg = ""
        elif seg and len(seg) < SEGREDO_RECOMENDADO:
            log.warning("SIGAA_API_CACHE_SEGREDO curto (%d caracteres): use %d+ aleatórios (ex.: python -c 'import secrets;print(secrets.token_urlsafe(48))')", len(seg), SEGREDO_RECOMENDADO)
        self.segredo_configurado = bool(seg)
        mestre = derivar_segredo(seg.encode()) if seg else secrets.token_bytes(32)
        self.segredo = hmac.new(mestre, b"sigaa-cache-hmac-aluno", hashlib.sha256).digest()  # só o HMAC das chaves
        #: HMAC do aluno → time.time() da última limpeza (logout, DELETE /v1/cache/meu): o que saiu pro
        #: SIGAA ANTES dela não grava depois (ver :meth:`pode_gravar`)
        self._limpo_em: dict[str, float] = {}
        url = config.CACHE_URL
        self.usar(Memoria(config.CACHE_MAX_BYTES))
        if url:
            _avisar_redis(url, bool(seg))
            try:
                self.usar(Redis(url, segredo=mestre if seg else None, tipo=Resposta))
            except Exception as e:  # noqa: BLE001 - sem o pacote redis: segue na memória
                log.warning("SIGAA_API_CACHE_URL ignorado (%s); usando memória", e)
        self.stats = {"hit": 0, "miss": 0, "stale": 0, "bypass": 0, "juntou": 0, "revalidou": 0, **self.stats}

    def aluno(self, usuario_hash: str) -> str:
        """Parte da chave que identifica o aluno: HMAC, não reversível sem o segredo."""
        return hmac.new(self.segredo, usuario_hash.encode(), hashlib.sha256).hexdigest()[:32]

    async def limpar_aluno(self, usuario_hash: str) -> int:
        h, agora = self.aluno(usuario_hash), time.time()
        self._limpo_em[h] = agora
        if len(self._limpo_em) > 10_000:  # só importa enquanto pode haver busca em voo (minutos)
            self._limpo_em = {k: t for k, t in self._limpo_em.items() if agora - t < 900}
        return await self.backend.apagar_prefixo(f"u:{h}:")

    def pode_gravar(self, chave: str, desde: float) -> bool:
        """Uma busca que começou em ``desde`` ainda pode gravar ``chave``? Não, se a chave é de um
        aluno que limpou o cache depois disso (a resposta era de antes do logout/limpeza)."""
        if not chave.startswith("u:"):
            return True
        t = self._limpo_em.get(chave[2:].partition(":")[0])
        return t is None or desde > t


cache = CacheAPI()
