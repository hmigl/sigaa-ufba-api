# Consulta de turmas contra o SIGAA REAL: abrir o form × buscar (issue #6)

Medido em 2026-12-21 com `bench/turmas_real.py`: 1 login, 1 sessão, tudo em série, ritmo padrão do cliente,
`reusar_views=0` (o menu sempre paga o GET do portal, o pior caso). Só tempos e contagens.

## 1. como hoje (portal GET + menu POST = abrir o form; submit = busca)

| unidade | turmas | portal s | menu s | busca s | total s |
|---|---|---|---|---|---|
| 2355 | 379 | 1.23 | 1.48 | 10.30 | 13.01 |
| 2255 | 64 | 0.70 | 1.23 | 5.90 | 7.82 |
| 1113 | 129 | 0.99 | 1.33 | 9.11 | 11.43 |
| 1318 | 154 | 1.11 | 1.14 | 7.25 | 9.50 |
| 1349 | 68 | 1.15 | 1.23 | 4.21 | 6.59 |
| 1115 | 49 | 1.03 | 1.14 | 6.63 | 8.80 |
| 2031 | 161 | 1.30 | 1.56 | 8.89 | 11.75 |
| 1838 | 147 | 0.95 | 1.47 | 7.36 | 9.79 |
| 1370 | 92 | 1.14 | 1.80 | 4.30 | 7.24 |

mediana abrir (portal+menu): 2.38 s · mediana busca: 7.25 s
abrir = 26% do tempo da consulta

## 2. reuso do form da página de resultados (1 submit por consulta)

| unidade | turmas | bate com 1? | url | busca s |
|---|---|---|---|---|
| 2355 | 379 | sim | /ensino/turma/busca_turma.jsf | 10.53 |
| 2255 | 64 | sim | /ensino/turma/busca_turma.jsf | 5.21 |
| 1113 | 129 | sim | /ensino/turma/busca_turma.jsf | 7.90 |
| 1318 | 154 | sim | /ensino/turma/busca_turma.jsf | 7.41 |
| 1349 | 68 | sim | /ensino/turma/busca_turma.jsf | 3.99 |
| 1115 | 49 | sim | /ensino/turma/busca_turma.jsf | 5.88 |
| 2031 | 161 | sim | /ensino/turma/busca_turma.jsf | 8.28 |
| 1838 | 147 | sim | /ensino/turma/busca_turma.jsf | 5.66 |
| 1370 | 92 | sim | /ensino/turma/busca_turma.jsf | 3.41 |

mediana busca com reuso: 5.88 s

## Conclusão

* Abrir o form custa ~26% da consulta (mediana 2,4 s: portal ~1,1 s + menu ~1,3 s); a busca em si domina (~7 s).
  Com `reusar_views` ligado, o portal costuma vir da memória e abrir o form fica no menu (~1,3 s, ~15%).
* A página de resultados re-renderiza o form `form` com ViewState próprio, e o SIGAA aceita submeter a próxima
  busca dele: mesmas contagens em todas as unidades. Por isso `buscar_turmas()` passou a reaproveitar o form
  (com `reusar_views`), desmarcando os filtros da busca anterior e reabrindo pelo menu se o ViewState for recusado.
