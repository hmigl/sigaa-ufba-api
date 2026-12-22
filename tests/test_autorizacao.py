"""A leitura única do ``Authorization`` (api/autorizacao.py)."""

import base64
import re
from pathlib import Path

import pytest

from api.autorizacao import BasicMalformado, ler

API = Path(__file__).resolve().parents[1] / "api"


def _b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


def test_bearer_e_ausente():
    assert ler("Bearer abc").token == ler("bEaReR  abc ").token == "abc"
    for vazio in (None, "", "Bearer", "Bearer  ", "Basic abc", "Token abc"):
        assert ler(vazio).token is None
    assert not ler("Bearer abc").basic and not ler("Basic").basic


def test_basic():
    a = ler("Basic " + _b64("fulano:se:nha"))
    assert a.basic and a.credencial() == ("fulano", "se:nha")
    for ruim in ("%%%", _b64("sem-dois-pontos"), _b64(":so-senha"), base64.b64encode(b"\xff:x").decode(), _b64("a:b") + "!"):
        with pytest.raises(BasicMalformado) as e:
            ler("Basic " + ruim).credencial()
        assert e.value.__cause__ is None and ruim not in str(e.value)


def test_repr_nao_mostra_a_credencial():
    assert "segredo" not in repr(ler("Bearer segredo"))


def test_so_um_modulo_interpreta_o_cabecalho_e_so_o_gerenciador_ve_as_sessoes():
    def contem(padrao):
        return {p.name for p in API.rglob("*.py") if re.search(padrao, p.read_text(encoding="utf-8"))}

    assert contem(r"partition\(\" \"\)|== \"b(earer|asic)\"|b\"bearer") == {"autorizacao.py"}
    assert contem(r"\._sessoes\b") == {"sessions.py"}
