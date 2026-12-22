#!/usr/bin/env python3
"""Confere a navegação LOGADA contra o SIGAA REAL, depois das issues #8 a #13. Rode no SEU terminal:

    .venv/bin/python bench/logado_real.py                 # pede usuário e senha (a senha não aparece)
    .venv/bin/python bench/logado_real.py --so-biblioteca # sem a parte da API

Biblioteca (uma sessão, em série):
  #8   buscas com e sem acento e o relatório de salas livres (form com AJAX);
  #9   telas reaproveitadas dão o MESMO resultado que telas novas; e uma tela que o SIGAA já descartou é reaberta;
  #10  sessão derrubada: reloga UMA vez e refaz a consulta; credencial esquecida não loga mais.
API (sobe sozinha em 127.0.0.1, porta livre, no mesmo processo; até 2 sessões do aluno):
  #10  sessão derrubada por baixo da API; logout invalida o token;
  #11  login, rota pública e rota logada pela fábrica de clientes;
  #13  ``?fresco=true`` no planejamento e na consulta de turmas.

Só leitura: não matricula, não envia, não altera nada. São uns 6 logins CORRETOS; senha errada nunca é testada (podia
bloquear a conta) e, se o login for recusado, o roteiro para na hora. A saída tem só contagens, tempos, status e tipos de
erro: nenhum nome, matrícula, turma ou nota, então dá pra colar numa issue. A credencial vem de bench/credencial.py e nunca é impressa.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import socket
import sys
import time
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "bench"))

# antes de importar a API (ela lê o ambiente uma vez): nada em segundo plano, pra contagem de requisições ser só a do passo
os.environ.update({
    "SIGAA_API_PREAQUECER": "false",
    "SIGAA_API_KEEPALIVE": "false",
    "SIGAA_API_POOL_AQUECER": "1",
    "SIGAA_API_POOL_MAX": "2",
    "SIGAA_API_CACHE": "true",
    "SIGAA_API_CACHE_URL": "",
    "SIGAA_API_PERMITIR_LEMBRAR": "true",
})

from credencial import credencial  # noqa: E402
from roteiro import FALHA, INCONCLUSIVO, OK, Interrompido, Roteiro  # noqa: E402

from sigaa.client import URL_PORTAL, SigaaClient  # noqa: E402
from sigaa.config import config  # noqa: E402
from sigaa.credencial import Credencial  # noqa: E402
from sigaa.errors import SessaoExpirada  # noqa: E402
from sigaa.services import consultas, portal, turma_virtual  # noqa: E402

INTERVALO = 0.35
#: o MyFaces do SIGAA guarda as 10 últimas telas da sessão; com 12 no meio, a guardada já saiu
TELAS_NO_MEIO = 12


def sem_acento(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


class Logins:
    """Entrega a credencial e conta quantas vezes ela foi pedida (= relogins)."""

    def __init__(self, usuario: str, senha: str) -> None:
        self._par, self.n = (usuario, senha), 0

    async def __call__(self) -> tuple[str, str]:
        self.n += 1
        return self._par


# ================================================================== biblioteca
async def biblioteca(r: Roteiro, usuario: str, senha: str, unidades: list[int]) -> None:
    logins = Logins(usuario, senha)
    c = SigaaClient(credenciais=logins, reusar_views=8, min_interval=INTERVALO)  # sem cache: tudo vai ao SIGAA

    async def contar(coro):
        antes = c.requisicoes
        res = await coro
        return res, c.requisicoes - antes

    async def envelhecer() -> None:
        """Abre telas até a guardada sair da janela do servidor, e manda o cliente confiar nela assim mesmo."""
        for _ in range(TELAS_NO_MEIO):
            await c.get(URL_PORTAL)
        c.reusar_views = 1000

    def ids(turmas) -> list:
        return sorted(t.id or 0 for t in turmas)

    try:
        r.secao("biblioteca: login")

        async def entrar():
            await c.login(usuario, senha)
            return OK, f"{c.requisicoes} requisições"

        if not await r.passo("login", entrar):
            raise Interrompido("sem login não há o que conferir")

        # ------------------------------------------------------------- #8
        r.secao("#8: formulários pelo submit único")

        async def com_e_sem(nome: str, servico, termo: str) -> None:
            async def fn():
                com = await servico(c, nome=termo)
                sem = await servico(c, nome=sem_acento(termo))
                n = f"{len(com)} com acento, {len(sem)} sem"
                if not com and not sem:
                    return INCONCLUSIVO, n
                iguais = {x.model_dump_json() for x in com} == {x.model_dump_json() for x in sem}
                return OK if iguais else FALHA, n

            await r.passo(nome, fn)

        await com_e_sem("turmas por nome", consultas.buscar_turmas, "cálculo")
        await com_e_sem("componentes por nome", consultas.buscar_componentes, "cálculo")
        await com_e_sem("cursos por nome", consultas.buscar_cursos, "ciência")

        async def salas():
            filtros = await portal.filtros_salas_livres(c)
            predio = next((o.valor for o in filtros.predios if o.valor not in ("", "0", "-1")), None)
            dia = next((o.valor for o in filtros.dias if o.valor not in ("", "0", "-1")), None)
            if predio is None:
                return INCONCLUSIVO, "nenhum prédio no filtro"
            rel = await portal.salas_livres(c, predio, dia=dia)
            return OK if rel.salas else INCONCLUSIVO, f"{len(filtros.predios)} prédios no filtro, {len(rel.salas)} linhas no relatório"

        await r.passo("salas livres (AJAX + relatório)", salas)

        # ------------------------------------------------------------- #9
        r.secao("#9: telas reaproveitadas")

        async def buscas_seguidas():
            novas = {}
            for un in unidades:
                c.esquecer_paginas()
                novas[un] = ids(await consultas.buscar_turmas(c, unidade=un))
            iguais, viagens = 0, []
            for un in unidades:
                res, n = await contar(consultas.buscar_turmas(c, unidade=un))
                iguais += ids(res) == novas[un]
                viagens.append(n)
            total = sum(len(v) for v in novas.values())
            det = f"{iguais}/{len(unidades)} iguais à tela nova, {total} turmas, requisições por busca {viagens}"
            if not total:
                return INCONCLUSIVO, det
            return OK if iguais == len(unidades) and set(viagens) == {1} else FALHA, det

        await r.passo("buscas de turmas seguidas no mesmo form", buscas_seguidas)

        async def menu_seguido():
            c.esquecer_paginas()
            a, n1 = await contar(c.menu("curso.popularBuscaGeral"))
            b, n2 = await contar(c.menu("componenteCurricular.popularBuscaDiscente"))
            certo = a.form("busca") is not None and b.form("formBusca") is not None
            return OK if certo and n2 == 1 else FALHA, f"telas {'certas' if certo else 'ERRADAS'}, requisições {n1} e {n2}"

        await r.passo("dois itens de menu pelo mesmo portal", menu_seguido)

        async def form_vencido():
            c.esquecer_paginas()
            nova = ids(await consultas.buscar_turmas(c, unidade=unidades[0]))
            await envelhecer()
            try:
                res, n = await contar(consultas.buscar_turmas(c, unidade=unidades[0]))
            finally:
                c.reusar_views = 8
            if ids(res) != nova:
                return FALHA, f"resultado diferente depois da tela vencida ({n} requisições)"
            if n == 1:
                return INCONCLUSIVO, "o SIGAA ainda aceitou a tela antiga: a reabertura não foi exercitada"
            return OK if nova else INCONCLUSIVO, f"recusada, reaberta e repetida em {n} requisições, {len(nova)} turmas"

        await r.passo("form de turmas vencido é reaberto", form_vencido)

        turmas: list = []

        async def abrir_varias():
            turmas.extend((await turma_virtual.listar_turmas(c))[:3])
            if len(turmas) < 2:
                return INCONCLUSIVO, f"{len(turmas)} turma(s) virtual(is)"
            viagens, certas = [], 0
            for t in turmas:
                tv, n = await contar(turma_virtual.abrir_turma(c, t.turma_id or t.front_end_id))
                viagens.append(n)
                certas += not t.codigo or t.codigo in tv.html
            det = f"{certas}/{len(turmas)} abriram a turma certa, requisições {viagens}"
            return OK if certas == len(turmas) and set(viagens) == {1} else FALHA, det

        await r.passo("várias turmas virtuais pela mesma lista", abrir_varias)

        async def turma_menu_turma():
            if not turmas:
                return INCONCLUSIVO, "sem turma virtual"
            t = turmas[0]
            await turma_virtual.abrir_turma(c, t.turma_id or t.front_end_id)
            tela = await c.menu("curso.popularBuscaGeral")
            tv = await turma_virtual.abrir_turma(c, t.turma_id or t.front_end_id)
            certo = tela.form("busca") is not None and (not t.codigo or t.codigo in tv.html)
            return OK if certo else FALHA, "telas certas" if certo else "tela ERRADA"

        await r.passo("turma, menu do portal, turma de novo", turma_menu_turma)

        async def lista_vencida():
            if not turmas:
                return INCONCLUSIVO, "sem turma virtual"
            t = turmas[-1]
            await turma_virtual.abrir_turma(c, t.turma_id or t.front_end_id)
            await envelhecer()
            try:
                tv, n = await contar(turma_virtual.abrir_turma(c, t.turma_id or t.front_end_id))
            finally:
                c.reusar_views = 8
            if t.codigo and t.codigo not in tv.html:
                return FALHA, f"abriu outra turma ({n} requisições)"
            if n == 1:
                return INCONCLUSIVO, "o SIGAA ainda aceitou a lista antiga: a reabertura não foi exercitada"
            return OK, f"recusada, reaberta e repetida em {n} requisições"

        await r.passo("lista de turmas vencida é reaberta", lista_vencida)

        # ------------------------------------------------------------- #10
        r.secao("#10: sessão derrubada e relogin")

        async def relogin(fluxo) -> tuple[object, int]:
            antes = logins.n
            await c.logout()  # derruba no SERVIDOR; as telas guardadas e a credencial continuam no cliente
            res = await c.executar(fluxo)
            return res, logins.n - antes

        async def cai_no_portal():
            res, n = await relogin(portal.portal)
            return OK if n == 1 and res is not None else FALHA, f"{n} relogin(s), portal lido"

        await r.passo("consulta depois da queda", cai_no_portal)

        async def cai_com_tela():
            nova = ids(await consultas.buscar_turmas(c, unidade=unidades[0]))
            res, n = await relogin(lambda s: consultas.buscar_turmas(s, unidade=unidades[0]))
            igual = ids(res) == nova
            return OK if n == 1 and igual else FALHA, f"{n} relogin(s), resultado {'igual' if igual else 'DIFERENTE'}"

        await r.passo("queda com tela de busca guardada", cai_com_tela)

        async def esquecida():
            antes = logins.n
            c.credencial.esquecer()
            await c.logout()
            try:
                await c.executar(portal.portal)
            except SessaoExpirada:
                return OK if logins.n == antes else FALHA, f"sessão expirada, {logins.n - antes} relogin(s)"
            return FALHA, "a consulta respondeu sem sessão"

        await r.passo("credencial esquecida não loga de novo", esquecida)
    finally:
        with contextlib.suppress(Exception):
            if c.logado:
                await c.logout()
        await c.close()


# ========================================================================= API
@contextlib.asynccontextmanager
async def api_no_ar():
    """A API de verdade (uvicorn, com o ciclo de vida dela) só em 127.0.0.1, enquanto o bloco durar."""
    import uvicorn

    from api.main import app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(64)
        servidor = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
        tarefa = asyncio.create_task(servidor.serve(sockets=[s]))
        try:
            while not servidor.started:
                if tarefa.done():
                    raise RuntimeError("a API não subiu")
                await asyncio.sleep(0.05)
            yield f"http://127.0.0.1:{s.getsockname()[1]}"
        finally:
            servidor.should_exit = True
            with contextlib.suppress(Exception, SystemExit):
                await tarefa


async def api(r: Roteiro, usuario: str, senha: str, componente: str) -> None:
    import httpx

    from api.sessions import gerenciador

    r.secao("API: login, fábrica de clientes e cache (#10, #11, #13)")
    async with api_no_ar() as base, httpx.AsyncClient(base_url=base, timeout=150, trust_env=False) as h:  # sem proxy: leva a senha
        token = ""

        async def entrar():
            nonlocal token
            resp = await h.post("/v1/auth/login", json={"usuario": usuario, "senha": senha, "lembrar": True})
            if resp.status_code == 200:
                token = resp.json()["token"]
            return OK if token else FALHA, f"HTTP {resp.status_code}"

        if not await r.passo("login pela API", entrar):
            raise Interrompido("a API não logou: não vou tentar de novo")
        sess = gerenciador.espiar(token)
        aut = {"Authorization": f"Bearer {token}"}

        def enviadas() -> int:
            return sum(s.requisicoes for s in sess.pool.sessoes)

        async def pedir(rota: str) -> tuple[httpx.Response, float, int]:
            antes, t0 = enviadas(), time.perf_counter()
            resp = await h.get(rota, headers=aut)
            return resp, time.perf_counter() - t0, enviadas() - antes

        async def frio_e_forcado(nome: str, rota: str, *, menos: bool = False) -> None:
            """Fria → repetida (do cache) → forçada (vai ao SIGAA). ``menos``: forçar tem que custar menos que a fria."""

            async def fn():
                f, tf, nf = await pedir(rota)
                q, _, nq = await pedir(rota)
                novo, tn, nn = await pedir(rota + ("&" if "?" in rota else "?") + "fresco=true")
                st = [x.status_code for x in (f, q, novo)]
                xc = [x.headers.get("x-cache", "-") for x in (f, q, novo)]
                det = f"HTTP {st}, cache {xc}, SIGAA {[nf, nq, nn]} requisições, fria {tf:.1f} s, forçada {tn:.1f} s"
                certo = st == [200] * 3 and nq == 0 and nn > 0 and (not menos or nn < nf)
                return OK if certo else FALHA, det

            await r.passo(nome, fn)

        async def simples(rota: str):
            resp, _, n = await pedir(rota)
            return OK if resp.status_code == 200 else FALHA, f"HTTP {resp.status_code}, {n} requisições na sessão do aluno"

        try:
            await r.passo("rota pública", lambda: simples("/v1/publico/centros"))
            await r.passo("rota logada", lambda: simples("/v1/me"))
            await frio_e_forcado("consulta de turmas com ?fresco=true", f"/v1/consultas/turmas?componente={componente}")
            await frio_e_forcado("planejamento com ?fresco=true", "/v1/planejamento/matricula", menos=True)

            async def queda():
                logins = Logins(usuario, senha)
                sess.credencial._obter = logins  # a mesma Credencial do cliente e do pool: só passa a contar
                for s in list(sess.pool.sessoes):
                    async with s.lock:
                        await s.logout()
                resp, _, _ = await pedir("/v1/me?fresco=true")
                return OK if resp.status_code == 200 and logins.n == 1 else FALHA, f"HTTP {resp.status_code}, {logins.n} relogin(s)"

            await r.passo("sessão derrubada por baixo da API", queda)
        finally:

            async def sair():
                resp = await h.delete("/v1/auth/sessao", headers=aut)
                depois = await h.get("/v1/me", headers=aut)
                certo = resp.status_code == 204 and depois.status_code == 401 and not sess.credencial.disponivel
                return OK if certo else FALHA, f"HTTP {resp.status_code}, depois {depois.status_code}"

            await r.passo("logout invalida o token e esquece a credencial", sair)


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--unidades", default="1113,2355,1318", help="ids de unidades com turmas no período atual")
    ap.add_argument("--componente", default="MATA37", help="código usado na consulta de turmas pela API")
    ap.add_argument("--so-biblioteca", action="store_true")
    ap.add_argument("--so-api", action="store_true")
    a = ap.parse_args()
    unidades = [int(u) for u in a.unidades.split(",") if u.strip()]
    if not unidades:
        ap.error("informe ao menos uma unidade")
    print(f"SIGAA: {config.SIGAA_URL} · com login · só leitura")
    usuario, senha = credencial()

    r, interrompido = Roteiro(), None
    try:
        if not a.so_api:
            await biblioteca(r, usuario, senha, unidades)
        if not a.so_biblioteca:
            await api(r, usuario, senha, a.componente)
    except Interrompido as e:
        interrompido = str(e)
    return r.resumo(interrompido)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
