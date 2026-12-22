"""O que os dois roteiros contra o SIGAA REAL têm em comum: rodar um passo por vez, anotar e resumir.

Cada passo devolve ``(estado, detalhe)``. O detalhe só pode ter contagens, tempos e status: nunca texto vindo do SIGAA
(fora a mensagem de erro no roteiro sem login).
"""

from __future__ import annotations

import time
from typing import Awaitable, Callable

from sigaa.errors import CredenciaisInvalidas, SistemaIndisponivel

OK, FALHA, INCONCLUSIVO = "ok", "FALHA", "inconclusivo"
Resultado = tuple[str, str]


class Interrompido(Exception):
    """Não vale continuar: senha recusada ou SIGAA fora do ar."""


class Roteiro:
    def __init__(self, *, mensagens: bool = False) -> None:
        self.mensagens = mensagens  # mostrar o texto dos erros; só no roteiro sem login
        self.linhas: list[tuple[str, str]] = []
        self._fora_do_ar = 0

    def secao(self, titulo: str) -> None:
        print(f"\n## {titulo}\n", flush=True)

    async def passo(self, nome: str, fn: Callable[[], Awaitable[Resultado]]) -> bool:
        """Roda e anota. Um passo que falha não derruba os outros; do erro sai só o TIPO (a
        mensagem pode ter dado pessoal), a não ser com ``mensagens``."""
        t0 = time.perf_counter()
        parar = None
        try:
            estado, detalhe = await fn()
            self._fora_do_ar = 0
        except CredenciaisInvalidas:
            estado, detalhe, parar = FALHA, "login recusado", "login recusado: não vou tentar de novo"
        except SistemaIndisponivel:
            self._fora_do_ar += 1
            estado, detalhe = INCONCLUSIVO, "SIGAA não respondeu"
            if self._fora_do_ar >= 2:
                parar = "SIGAA não respondeu duas vezes seguidas"
        except Exception as e:  # noqa: BLE001 - roteiro: anota e segue
            self._fora_do_ar = 0
            estado, detalhe = FALHA, f"erro {type(e).__name__}" + (f": {e}"[:200] if self.mensagens else "")
        self.linhas.append((nome, estado))
        print(f"[{estado:12s}] {nome}: {detalhe} ({time.perf_counter() - t0:.1f} s)", flush=True)
        if parar:
            raise Interrompido(parar)
        return estado == OK

    def resumo(self, interrompido: str | None = None) -> int:
        """Imprime o placar e devolve o código de saída: 0 só se nada falhou e o roteiro chegou ao fim."""
        n = {e: sum(1 for _, x in self.linhas if x == e) for e in (OK, FALHA, INCONCLUSIVO)}
        print(f"\n## resumo: {n[OK]} ok · {n[FALHA]} falha(s) · {n[INCONCLUSIVO]} inconclusivo(s)")
        for nome, estado in self.linhas:
            if estado != OK:
                print(f"- {estado}: {nome}")
        if interrompido:
            print(f"- INTERROMPIDO: {interrompido}")
        return 1 if n[FALHA] or interrompido else 0
