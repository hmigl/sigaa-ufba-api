"""sigaa — cliente Python (não oficial, somente leitura) do SIGAA da UFBA."""

__version__ = "0.4.0"

from .cache import Cache  # noqa: E402,F401
from .client import Page, SigaaClient  # noqa: E402,F401
from .credencial import Credencial  # noqa: E402,F401
from .errors import (  # noqa: E402,F401
    AcessoNegado,
    CredenciaisInvalidas,
    NaoEncontrado,
    NavegacaoInvalida,
    SessaoExpirada,
    SigaaError,
    SistemaIndisponivel,
)
