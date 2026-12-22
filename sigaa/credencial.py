"""O dono da credencial de UM aluno: um objeto só, dividido entre a sessão do login, as extras e o pool.

Ninguém copia usuário e senha: quem precisa relogar pede aqui, na hora. Por isso ``esquecer()`` vale
pra todos de uma vez — logout, expiração, senha recusada.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from .errors import SessaoExpirada

LoginCallback = Callable[[], Awaitable[tuple[str, str]]]


class Credencial:
    """``obter``: função que devolve (usuário, senha), chamada a cada login; None = nada guardado.
    Quem guarda a senha cifrada decifra dentro dela: esquecer solta a função e, com ela, a cifrada."""

    def __init__(self, obter: LoginCallback | None = None) -> None:
        self._obter = obter

    @property
    def disponivel(self) -> bool:
        return self._obter is not None

    async def obter(self) -> tuple[str, str]:
        """(usuário, senha) para um login agora. ``SessaoExpirada`` se não há credencial ou ela foi esquecida."""
        if self._obter is None:
            raise SessaoExpirada("Sessão expirada e sem credenciais guardadas.")
        return await self._obter()

    def esquecer(self) -> None:
        """Definitivo. A partir daqui ninguém que tenha este objeto consegue logar de novo."""
        self._obter = None

    def __repr__(self) -> str:
        return f"<Credencial disponivel={self.disponivel}>"
