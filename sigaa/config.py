"""Configuração por variáveis de ambiente. SÓ este módulo lê ``os.environ``.

Tudo é lido UMA vez, no import: defina as variáveis antes de importar ``sigaa``. A API declara as dela em
``api/config.py`` com os mesmos conversores. Teste muda o valor no objeto ``config``, não no ambiente.
"""

from __future__ import annotations

import os


def texto(nome: str, padrao: str = "") -> str:
    return os.getenv(nome, padrao).strip()


def booleano(nome: str, padrao: bool) -> bool:
    v = os.getenv(nome)
    return padrao if v is None else v.strip().lower() in ("1", "true", "sim", "yes", "on")


def numero(nome: str, padrao: float) -> float:
    """Vazia ou inválida vale o padrão."""
    v = os.getenv(nome)
    try:
        return float(v) if v else padrao
    except ValueError:
        return padrao


def lista(nome: str, padrao: str = "") -> list[str]:
    """Itens separados por vírgula. Definida e vazia = lista vazia (não o padrão)."""
    return [i.strip() for i in os.getenv(nome, padrao).split(",") if i.strip()]


class Config:
    #: endereço do SIGAA (troque pra usar com outra instituição que roda SIGAA). Vale pra TODO ``SigaaClient``
    #: criado sem ``base_url`` — senão um teste contra o SIGAA simulado vazaria pro SIGAA real.
    SIGAA_URL: str = (texto("SIGAA_URL") or "https://sigaa.ufba.br").rstrip("/")
    #: quanto uma requisição espera por vaga no teto global (``Carga``) antes de desistir com
    #: ``SigaaOcupado`` (503 + Retry-After) — falha em vez de empilhar quando o SIGAA está lento
    ESPERA_MAX_S: float = numero("SIGAA_ESPERA_MAX_S", 20)
    #: teto de bytes de UMA resposta do SIGAA, já DESCOMPRIMIDA, lido em streaming. Sem isso o httpx
    #: carrega o corpo inteiro na memória e descomprime gzip/deflate/brotli SEM limite: um upstream
    #: comprometido/mal-intencionado (ou um MITM) devolveria um corpo gigante ou uma "bomba" de
    #: compressão (poucos KB → vários GB) e derrubaria o processo da API por falta de memória. O teto é
    #: por tipo (HTML × PDF) e a leitura aborta assim que passa, sem materializar o resto.
    MAX_RESP_HTML: int = int(numero("SIGAA_MAX_RESP_HTML_MB", 20) * 1024 * 1024)
    MAX_RESP_PDF: int = int(numero("SIGAA_MAX_RESP_PDF_MB", 50) * 1024 * 1024)
    # ---- parse fora do event loop (ver sigaa/cpu.py) ----
    #: processos do pool de parse. Negativo (padrão) = núcleos-1 (1 a 8); 0 = desliga
    PARSE_PROCESSOS: int = int(numero("SIGAA_PARSE_PROCESSOS", -1))
    #: um parse que não volta em tanto tempo = pool travado: recria e faz no próprio processo
    PARSE_PRAZO_S: float = numero("SIGAA_PARSE_PRAZO_S", 30)
    #: abaixo disso (soma dos str/bytes dos argumentos) o parse é tão rápido que ir e voltar
    #: do outro processo custa mais do que parsear aqui
    PARSE_LIMIAR_BYTES: int = int(numero("SIGAA_PARSE_LIMIAR_BYTES", 1500))
    # ---- cache (ver sigaa/cache.py) ----
    #: liga/desliga tudo
    CACHE: bool = booleano("SIGAA_API_CACHE", True)
    #: ``redis://...`` pra compartilhar entre workers; vazio = memória
    CACHE_URL: str = texto("SIGAA_API_CACHE_URL")
    #: segredo do HMAC das chaves de aluno e da cifra no Redis; vazio = aleatório por processo, e dado de
    #: aluno nunca sai da memória local. Vai cru (sem tirar espaços): é o mesmo texto em todos os workers
    CACHE_SEGREDO: str = os.getenv("SIGAA_API_CACHE_SEGREDO", "")
    #: segredo mais curto que isso é recusado
    CACHE_SEGREDO_MIN: int = int(numero("SIGAA_API_CACHE_SEGREDO_MIN", 16))
    #: teto da memória
    CACHE_MAX_BYTES: int = int(numero("SIGAA_API_CACHE_MAX_MB", 256) * 1024 * 1024)


config = Config()
