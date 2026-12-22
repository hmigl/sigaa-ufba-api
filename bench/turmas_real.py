#!/usr/bin/env python3
"""Medição LEVE da "consulta de turmas" contra o SIGAA REAL (issue #6): abrir o form × submeter a busca.

1 login, 1 sessão, tudo em série com o ritmo padrão do cliente. Nada sobe: usa a biblioteca direto.

    .venv/bin/python bench/turmas_real.py                      # unidades da issue, período atual
    .venv/bin/python bench/turmas_real.py --unidades 2355,1113 --ano 2026 --periodo 2

Duas passadas por unidade:
  1. COMO HOJE: menu ``buscaTurmaBean.popularBuscaGeral`` (abre o form) → submit (busca). Cada passo cronometrado.
  2. REUSO: submit direto do form re-renderizado na página de resultados anterior (sem abrir o form de novo),
     com os checkboxes da busca anterior desmarcados. Confere se o SIGAA aceita e se a contagem bate com a 1.

A credencial vem de bench/credencial.py e nunca é impressa. Saída: só tempos e contagens de turmas.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "bench"))

from sigaa.client import SigaaClient  # noqa: E402
from sigaa.parsers import consultas as P  # noqa: E402
from sigaa.services import consultas as S  # noqa: E402

UNIDADES = [2355, 2255, 1113, 1318, 1349, 1115, 2031, 1838, 1370]  # as da issue #6


def _filtros(unidade: int, ano: int | None, periodo: int | None) -> dict[str, str]:
    e = {"form:checkAnoPeriodo": "on", "form:checkUnidade": "on", "form:selectUnidade": str(unidade)}
    if ano:
        e["form:inputAno"] = str(ano)
    if periodo:
        e["form:inputPeriodo"] = str(periodo)
    return e


def _checks_antigos(page) -> tuple[str, ...]:
    form = page.form("form")
    if form is None:
        return ()
    return tuple(
        i["name"] for i in form.find_all("input", type="checkbox") if i.get("name", "").startswith("form:check") and i.get("checked")
    )


async def _cronometrar(coro):
    t0 = time.perf_counter()
    r = await coro
    return r, time.perf_counter() - t0


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--unidades", default=",".join(map(str, UNIDADES)))
    ap.add_argument("--ano", type=int, default=None)
    ap.add_argument("--periodo", type=int, default=None)
    a = ap.parse_args()
    unidades = [int(u) for u in a.unidades.split(",") if u.strip()]

    from credencial import credencial  # noqa: PLC0415

    u, s = credencial()
    c = SigaaClient(reusar_views=0)  # reuso do portal desligado: o menu sempre paga o portal, como no pior caso
    try:
        _, t_login = await _cronometrar(c.login(u, s))
        print(f"login: {t_login:.2f} s\n")

        print("## 1. como hoje (portal GET + menu POST = abrir o form; submit = busca)\n")
        print("| unidade | turmas | portal s | menu s | busca s | total s |")
        print("|---|---|---|---|---|---|")
        abrir, buscar, contagem = [], [], {}
        for un in unidades:
            portal, t_portal = await _cronometrar(c.portal())
            form, t_menu = await _cronometrar(c._disparar_menu(portal, "buscaTurmaBean.popularBuscaGeral"))
            res, t_busca = await _cronometrar(S._submit(c, form, "form", _filtros(un, a.ano, a.periodo), botao=("form:buttonBuscar", "Buscar")))
            n = len(P.parse_busca_turmas(res.content))
            contagem[un] = n
            abrir.append(t_portal + t_menu)
            buscar.append(t_busca)
            print(f"| {un} | {n} | {t_portal:.2f} | {t_menu:.2f} | {t_busca:.2f} | {t_portal + t_menu + t_busca:.2f} |")
        print(f"\nmediana abrir (portal+menu): {statistics.median(abrir):.2f} s · mediana busca: {statistics.median(buscar):.2f} s")
        print(f"abrir = {sum(abrir) / (sum(abrir) + sum(buscar)):.0%} do tempo da consulta\n")

        print("## 2. reuso do form da página de resultados (1 submit por consulta)\n")
        print("| unidade | turmas | bate com 1? | url | busca s |")
        print("|---|---|---|---|---|")
        anterior = res
        reuso = []
        for un in unidades:
            if anterior.form("form") is None:
                print(f"| {un} | — | form ausente na página anterior | {anterior.url.split('?')[0]} | — |")
                break
            try:
                r2, t2 = await _cronometrar(
                    S._submit(c, anterior, "form", _filtros(un, a.ano, a.periodo), botao=("form:buttonBuscar", "Buscar"), remover=_checks_antigos(anterior))
                )
            except Exception as exc:  # noqa: BLE001 — medição: registrar e parar
                print(f"| {un} | — | recusado: {type(exc).__name__} | — | — |")
                break
            n2 = len(P.parse_busca_turmas(r2.content))
            reuso.append(t2)
            print(f"| {un} | {n2} | {'sim' if n2 == contagem[un] else 'NÃO'} | {r2.url.split('?')[0].split('/sigaa')[-1]} | {t2:.2f} |")
            anterior = r2
        if reuso:
            print(f"\nmediana busca com reuso: {statistics.median(reuso):.2f} s")
    finally:
        try:
            await c.logout()
        finally:
            await c.close()


if __name__ == "__main__":
    asyncio.run(main())
