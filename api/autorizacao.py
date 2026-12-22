"""A leitura do cabeçalho ``Authorization``. Rotas, cache HTTP e limites usam ESTA: se cada um lesse do seu jeito, o
cache poderia identificar um aluno e a rota responder como outro."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field


class BasicMalformado(ValueError):
    """O valor do Basic não é ``base64(usuario:senha)``."""


@dataclass(frozen=True)
class Autorizacao:
    esquema: str  # minúsculo: "bearer", "basic"... ("" = sem cabeçalho)
    valor: str = field(repr=False)  # token ou credencial: não vai pra repr/traceback

    @property
    def token(self) -> str | None:
        """O token do Bearer; None nos outros esquemas."""
        return self.valor if self.esquema == "bearer" and self.valor else None

    @property
    def basic(self) -> bool:
        return self.esquema == "basic" and bool(self.valor)

    def credencial(self) -> tuple[str, str]:
        """(usuário, senha) do Basic, ou ``BasicMalformado``."""
        try:
            usuario, sep, senha = base64.b64decode(self.valor, validate=True).decode("utf-8").partition(":")
        except ValueError:  # sem encadear: o traceback teria a credencial
            raise BasicMalformado from None
        if not sep or not usuario:
            raise BasicMalformado
        return usuario, senha


def ler(cabecalho: str | None) -> Autorizacao:
    esquema, _, valor = (cabecalho or "").partition(" ")
    return Autorizacao(esquema.lower(), valor.strip())
