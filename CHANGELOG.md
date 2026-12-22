# Changelog

O que mudou em cada versão, da mais nova para a mais antiga.

Antes da 1.0, uma versão que muda o número do meio (0.4 → 0.5) pode quebrar compatibilidade. Quando quebra, a seção
**Quebra compatibilidade** diz o que trocar.

## [0.5.0] - 2026-12-22

### Quebra compatibilidade

Para quem usa a biblioteca `sigaa` direto:

- `guardar_pagina`, `usar_pagina_guardada`, `descartar_pagina` e `portal_cache` saíram do `SigaaClient`: use `reusar` ([#9]).
- `PoolSigaa` não recebe mais `credenciais`: passe-as ao `SigaaClient` principal ([#10]).
- `sigaa.services.consultas.cliente_anonimo` saiu: use `SigaaClient()` ([#11]).
- `BASE_URL`, `ESPERA_MAX_S` e `MAX_RESP_*` (de `sigaa.client`) e `PRAZO_S` e `LIMIAR_BYTES` (de `sigaa.cpu`) agora ficam em
  `sigaa.config` ([#11]).
- `SIGAA_URL` só é lida ao importar `sigaa`: para trocar o endereço depois, passe `base_url` ao cliente ([#11]).
- `instalar()`, `REGISTRO_COMPARTILHADO` e o `sigaa.cache.cache` global saíram. O `SigaaClient` só guarda consultas em cache
  se receber um: `SigaaClient(cache=...)` ([#12]).

### Mudou na API

- As rotas `/v1/publico` agora contam no limite global de acessos ao SIGAA e respondem 503 `sigaa_ocupado` quando ele enche ([#11]).
- `/v1/consultas/componentes` vale por 12 h no cache HTTP, em vez de 24 h ([#12]).
- Um número inválido numa variável de ambiente cai no valor padrão ([#11]).

### Corrigido

- `?fresco=true` agora renova também o cache compartilhado das consultas. Antes podia devolver dado antigo com
  `X-Cache: BYPASS`. Nas rotas do aluno, só renova o que muda rápido, como oferta e vagas ([#13]).
- Nas rotas compartilhadas, `Age` mostra a idade real do dado ([#13]).
- `/v1/consultas/turmas/historico/lote` com `?fresco=true` busca só os componentes que faltam no cache, em vez de refazer todos.
- Texto com acento vai para o SIGAA como foi digitado, em todas as buscas ([#8]).
- Quando o SIGAA recusa a lista de turmas reaproveitada, ela é reaberta e a turma é tentada mais uma vez, em vez de dar erro ([#9]).
- Senha recusada pelo SIGAA é esquecida, em vez de ser tentada de novo a cada requisição ([#10]).

## [0.4.0] - 2026-12-21

### Novo

- Consultas de turmas seguidas na mesma sessão reaproveitam o formulário da busca anterior e economizam de 1,3 a 2,4 s cada ([#6]).

## [0.3.1] - 2026-12-21

### Segurança

- `opentelemetry-api` 1.46.2 (CVE-2026-126360) e `soupsieve` 4.1.6 (CVE-2026-126190).

## [0.3.0] - 2026-12-21

### Novo

- `planejamento()` aceita `oferta_extra`, com turmas oferecidas sem reserva para o curso. `TurmaCandidata` ganha `com_reserva`, e
  `oferta_da_unidade` filtra a oferta de uma unidade por componente ([#5]).

### Corrigido

- Em máquina recém-ligada, o pool de sessões não crescia e `/v1/status` pulava a checagem do SIGAA.

## [0.2.0] - 2026-12-20

### Novo

- `SigaaClient(user_agent=...)` define o User-Agent ([#1]).
- `SigaaClient(ao_responder=...)` recebe cada página lida, inclusive as que viram erro ([#2]).

## [0.1.0-pareeava] - 2026-10-20

Primeira versão marcada com tag.

[0.5.0]: https://github.com/hmigl/sigaa-ufba-api/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/hmigl/sigaa-ufba-api/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/hmigl/sigaa-ufba-api/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/hmigl/sigaa-ufba-api/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/hmigl/sigaa-ufba-api/compare/v0.1.0-pareeava...v0.2.0
[0.1.0-pareeava]: https://github.com/hmigl/sigaa-ufba-api/tree/v0.1.0-pareeava
[#1]: https://github.com/hmigl/sigaa-ufba-api/issues/1
[#2]: https://github.com/hmigl/sigaa-ufba-api/issues/2
[#5]: https://github.com/hmigl/sigaa-ufba-api/issues/5
[#6]: https://github.com/hmigl/sigaa-ufba-api/issues/6
[#8]: https://github.com/hmigl/sigaa-ufba-api/issues/8
[#9]: https://github.com/hmigl/sigaa-ufba-api/issues/9
[#10]: https://github.com/hmigl/sigaa-ufba-api/issues/10
[#11]: https://github.com/hmigl/sigaa-ufba-api/issues/11
[#12]: https://github.com/hmigl/sigaa-ufba-api/issues/12
[#13]: https://github.com/hmigl/sigaa-ufba-api/issues/13
