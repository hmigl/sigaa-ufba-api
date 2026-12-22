#!/usr/bin/env python3
"""Confere as consultas PÚBLICAS (sem login) contra o SIGAA REAL, depois da issue #8 (todo form pelo ``SigaaClient.submit``).

    .venv/bin/python bench/publico_real.py
    .venv/bin/python bench/publico_real.py --ano 2025 --periodo 2 --unidade 1113

1. Buscas por texto: a mesma busca COM e SEM acento. Antes da #8 várias mandavam sem; agora vai como foi digitado.
   Vazio com acento e cheio sem = o SIGAA não entendeu o acento. Vazio nas duas = inconclusivo (troque o termo).
2. Detalhes abertos a partir de uma busca com acento (o clique reenvia o texto digitado).
3. Formulários sem texto livre que também mudaram de caminho.

Só leitura, em série, uma sessão anônima por busca, 0,35 s entre requisições (umas 100 ao todo, 2 a 3 min). Saída: contagens e tempos.
O endereço é o de ``SIGAA_URL`` (padrão: o da UFBA). Código de saída 1 se algo falhou.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import unicodedata
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "bench"))

from roteiro import FALHA, INCONCLUSIVO, OK, Interrompido, Roteiro  # noqa: E402

from sigaa.client import SigaaClient  # noqa: E402
from sigaa.config import config  # noqa: E402
from sigaa.errors import SigaaError  # noqa: E402
from sigaa.services import consultas_publico as S  # noqa: E402

INTERVALO = 0.35  # o mesmo das rotas públicas da API


def sem_acento(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


async def consultar(servico, *a, **kw):
    """Uma sessão anônima nova por consulta, como a API faz."""
    await asyncio.sleep(INTERVALO)
    async with SigaaClient(min_interval=INTERVALO) as c:
        return await servico(c, *a, **kw)


def _conjunto(itens) -> set[str]:
    return {i.model_dump_json() for i in itens}


async def main() -> int:
    hoje = date.today()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ano", type=int, default=hoje.year)
    ap.add_argument("--periodo", type=int, default=1 if hoje.month <= 7 else 2)
    ap.add_argument("--unidade", type=int, default=1113, help="id de uma unidade com turmas no período")
    a = ap.parse_args()
    print(f"SIGAA: {config.SIGAA_URL} · sem login · período {a.ano}.{a.periodo}")

    r = Roteiro(mensagens=True)  # sem login: a mensagem de erro não tem dado de aluno
    achados: dict[str, list] = {}

    async def com_e_sem(nome: str, servico, campo: str, termo: str, /, **fixos) -> None:
        async def fn():
            com = await consultar(servico, **{campo: termo}, **fixos)
            sem = await consultar(servico, **{campo: sem_acento(termo)}, **fixos)
            achados[nome] = com
            n = f"{len(com)} com acento, {len(sem)} sem"
            if not com and not sem:
                return INCONCLUSIVO, n
            if _conjunto(com) == _conjunto(sem):
                return OK, n
            return FALHA, n + (" (o acento não chegou)" if not com else " (resultados diferentes)")

        await r.passo(nome, fn)

    async def detalhe(nome: str, busca: str, servico, /, **filtros) -> None:
        async def fn():
            alvo = next((i.id for i in achados.get(busca, []) if i.id), None)
            if alvo is None:
                return INCONCLUSIVO, "a busca não trouxe item com id"
            d = await consultar(servico, alvo, **filtros)
            return OK if d.id == alvo else FALHA, "detalhe aberto" if d.id == alvo else "abriu outro item"

        await r.passo(nome, fn)

    async def lista(nome: str, servico, *args, vazio: str = INCONCLUSIVO, **kw) -> list:
        saida: list = []

        async def fn():
            saida.extend(await consultar(servico, *args, **kw))
            return OK if saida else vazio, f"{len(saida)} itens"

        await r.passo(nome, fn)
        return saida

    interrompido = None
    try:
        r.secao("1. buscas por texto, com e sem acento")
        await com_e_sem("acervo por título", S.buscar_acervo, "titulo", "educação", max_paginas=2)
        await com_e_sem("acervo por autor", S.buscar_acervo, "autor", "José", max_paginas=1)
        await com_e_sem("acervo por assunto", S.buscar_acervo, "assunto", "computação", max_paginas=1)
        await com_e_sem("artigos por título", S.buscar_artigos, "titulo", "educação", max_paginas=1)
        await com_e_sem("aquisições por título", S.buscar_aquisicoes, "titulo", "educação")
        await com_e_sem("acordos por instituição", S.listar_acordos_mobilidade, "instituicao", "Católica")
        await com_e_sem("programas de pós por nome", S.listar_programas_pos, "nome", "educação")
        await com_e_sem("componentes por nome", S.buscar_componentes, "nome", "cálculo")
        await com_e_sem("docentes por nome", S.buscar_docentes, "nome", "José")
        await com_e_sem("projetos de pesquisa por título", S.buscar_projetos_pesquisa, "titulo", "educação", ano=a.ano)
        await com_e_sem("bases de pesquisa por nome", S.buscar_bases_pesquisa, "nome", "educação")
        await com_e_sem("laboratórios por nome", S.buscar_laboratorios, "nome", "química")
        await com_e_sem("ações de extensão por título", S.buscar_acoes_extensao, "titulo", "educação", ano=a.ano)
        await com_e_sem("inscrições de extensão por título", S.listar_inscricoes_extensao, "titulo", "educação")
        await com_e_sem("cursos abertos por palavra", S.buscar_cursos_abertos, "palavra_chave", "educação")

        r.secao("2. detalhes abertos a partir da busca com acento")
        await detalhe("título do acervo", "acervo por título", S.titulo_acervo, titulo="educação", max_paginas=2)
        await detalhe("projeto de pesquisa", "projetos de pesquisa por título", S.obter_projeto_pesquisa, titulo="educação", ano=a.ano)
        await detalhe("laboratório", "laboratórios por nome", S.obter_laboratorio, nome="química")
        await detalhe("ação de extensão", "ações de extensão por título", S.obter_acao_extensao, titulo="educação", ano=a.ano)
        await detalhe("curso aberto", "cursos abertos por palavra", S.obter_curso_aberto, palavra_chave="educação")

        r.secao("3. formulários sem texto livre")
        await lista("turmas da unidade", S.buscar_turmas, a.ano, a.periodo, a.unidade)
        cursos = await lista("cursos de graduação", S.listar_cursos, vazio=FALHA)
        if cursos:
            await lista("turmas de um curso", S.turmas_curso, cursos[0].id, a.ano, a.periodo)
        await lista("departamentos", S.listar_departamentos, vazio=FALHA)
        await lista("responsáveis (chefes)", S.responsaveis, vazio=FALHA)

        async def extensao_sem_tipo():
            """A tela vem com 'tipo = PROGRAMA' marcado; sem tipo pedido, o submit tem que desmarcar."""
            itens = await consultar(S.buscar_acoes_extensao, ano=a.ano)
            tipos = {i.tipo for i in itens if i.tipo}
            if not itens:
                return INCONCLUSIVO, "0 itens"
            return OK if len(tipos) > 1 else FALHA, f"{len(itens)} itens de {len(tipos)} tipo(s)"

        await r.passo("extensão sem tipo desmarca o filtro padrão", extensao_sem_tipo)

        async def novas():
            n = await consultar(S.novas_aquisicoes)
            return OK if n.total else INCONCLUSIVO, f"{n.total} aquisições"

        await r.passo("novas aquisições (todas as bibliotecas)", novas)

        centros = await lista("centros de cursos abertos", S.listar_centros_cursos_abertos, vazio=FALHA)
        if centros:
            deps = await lista("departamentos de um centro (AJAX)", S.listar_departamentos_cursos_abertos, centros[0].id)
            dep = next((d.id for d in deps if d.id), None)
            if dep:
                await lista("cursos abertos por centro e departamento", S.buscar_cursos_abertos, centro_id=centros[0].id, departamento_id=dep)

        async def bolsistas():
            try:
                return OK, f"{len(await consultar(S.buscar_bolsistas_pesquisa, orientador='José'))} itens"
            except SigaaError as e:
                if type(e) is SigaaError and "parâmetro de sistema" in str(e):
                    return INCONCLUSIVO, "consulta desligada neste SIGAA"
                raise

        await r.passo("bolsistas de pesquisa", bolsistas)
    except Interrompido as e:
        interrompido = str(e)
    return r.resumo(interrompido)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
