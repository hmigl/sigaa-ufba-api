"""Configuração da API por variáveis de ambiente (todas opcionais). As da biblioteca — tetos de resposta e
parse — ficam em ``sigaa/config.py``, o único que lê ``os.environ``."""

from __future__ import annotations

from sigaa.config import booleano, cru, lista, numero, texto
from sigaa.config import config as _lib


class Config:
    #: endereço do SIGAA (troque pra usar com outra instituição que roda SIGAA)
    SIGAA_URL: str = _lib.SIGAA_URL
    #: vida máxima de um token da API (horas)
    TOKEN_TTL_HORAS: float = numero("SIGAA_API_TOKEN_TTL_HORAS", 12)
    #: token sem uso por mais que isso é descartado (minutos)
    TOKEN_OCIOSO_MIN: float = numero("SIGAA_API_TOKEN_OCIOSO_MIN", 120)
    #: manter a sessão do SIGAA viva enquanto o token estiver em uso recente
    KEEPALIVE: bool = booleano("SIGAA_API_KEEPALIVE", True)
    #: intervalo do keep-alive (minutos) — o SIGAA derruba a sessão com ~30 min sem uso
    KEEPALIVE_MIN: float = numero("SIGAA_API_KEEPALIVE_MIN", 10)
    #: só mantém viva a sessão usada nos últimos N minutos
    KEEPALIVE_JANELA_MIN: float = numero("SIGAA_API_KEEPALIVE_JANELA_MIN", 60)
    #: permitir "lembrar" (guardar a senha cifrada em memória pra relogar sozinho)
    PERMITIR_LEMBRAR: bool = booleano("SIGAA_API_PERMITIR_LEMBRAR", True)
    #: aceitar Authorization: Basic usuario:senha (cria/reaproveita sessão por credencial). Desligado por
    #: padrão: a senha viaja em TODA requisição (logs de proxy, histórico do shell, apps que guardam o
    #: header). Pra scripts locais, religue com SIGAA_API_PERMITIR_BASIC=true.
    PERMITIR_BASIC: bool = booleano("SIGAA_API_PERMITIR_BASIC", False)
    #: limites de sessões
    MAX_SESSOES: int = int(numero("SIGAA_API_MAX_SESSOES", 500))
    MAX_SESSOES_POR_USUARIO: int = int(numero("SIGAA_API_MAX_SESSOES_POR_USUARIO", 5))
    #: tentativas de login por IP numa janela de 10 min (anti força-bruta)
    MAX_LOGINS_POR_IP: int = int(numero("SIGAA_API_MAX_LOGINS_POR_IP", 20))
    #: IPs que NÃO entram nos limites POR IP (login por IP e concorrência por IP) — ex.: o backend de um
    #: sistema que chama a API em nome de muitos alunos (todas as chamadas saem do mesmo IP). Vazio por
    #: padrão: NÃO ponha 127.0.0.1 se a API estiver atrás de um proxy no mesmo host sem proxy-headers
    #: (aí todo cliente pareceria 127.0.0.1). Os limites POR USUÁRIO, por token e o global continuam valendo.
    IPS_CONFIAVEIS: frozenset[str] = frozenset(lista("SIGAA_API_IPS_CONFIAVEIS"))
    #: logins ERRADOS por usuário (qualquer IP) dentro da janela abaixo; estourou = 429 sem ir ao SIGAA
    #: (força bruta distribuída não chega à conta do aluno). 0 = sem limite por usuário
    MAX_FALHAS_POR_USUARIO: int = int(numero("SIGAA_API_MAX_FALHAS_POR_USUARIO", 5))
    JANELA_FALHAS_USUARIO_MIN: float = numero("SIGAA_API_JANELA_FALHAS_USUARIO_MIN", 15)
    #: no boot: sem core dump e sem ptrace de outro processo (a memória tem tokens e senhas cifradas)
    SEM_CORE_DUMP: bool = booleano("SIGAA_API_SEM_CORE_DUMP", True)
    # ---- pool de sessões SIGAA por aluno (navegação em paralelo) ----
    #: máximo de sessões SIGAA (JSESSIONIDs) simultâneas por token. 1 = sem paralelismo (como antes).
    POOL_MAX: int = int(numero("SIGAA_API_POOL_MAX", 4))
    #: quantas sessões deixar prontas logo após o login (abertas em segundo plano; inclui a do login)
    POOL_AQUECER: int = int(numero("SIGAA_API_POOL_AQUECER", 2))
    #: no paralelo, só abre sessão nova se houver ao menos N fluxos na fila por sessão nova
    POOL_TAREFAS_POR_SESSAO: int = int(numero("SIGAA_API_POOL_TAREFAS_POR_SESSAO", 2))
    #: só abre sessão extra se o SIGAA estiver com menos que esta fração do teto global em voo
    POOL_PRESSAO_MAX: float = numero("SIGAA_API_POOL_PRESSAO_MAX", 0.5)
    #: quantas navegações a página do portal/turmas.jsf pode ser reaproveitada antes de ser baixada de
    #: novo (o MyFaces do SIGAA UFBA guarda as 10 últimas views da sessão: uma página sobrevive a 9
    #: navegações e morre na 10ª; 8 deixa margem). 0 = sempre baixa (comportamento antigo).
    REUSAR_VIEWS: int = int(numero("SIGAA_API_REUSAR_VIEWS", 8))
    #: ritmo de UMA sessão: intervalo mínimo entre o INÍCIO de duas requisições (s) — teto de ~3 req/s
    MIN_INTERVALO: float = numero("SIGAA_API_MIN_INTERVALO", 0.3)
    #: ... e pausa mínima entre o FIM de uma e o início da próxima (s). Antes era 0,25 s contado do fim
    #: (somava 250 ms a cada viagem); 0,15 s é o mínimo combinado pro SIGAA real.
    MIN_FOLGA: float = numero("SIGAA_API_MIN_FOLGA", 0.15)
    #: teto GLOBAL de requisições simultâneas ao SIGAA (todas as sessões de todos os alunos)
    MAX_CONCORRENCIA_SIGAA: int = int(numero("SIGAA_API_MAX_CONCORRENCIA_SIGAA", 64))
    #: UMA piscina de conexões pra todas as sessões em vez de uma por sessão. Só pra comparação: a piscina
    #: do httpcore degrada com muita requisição simultânea (ver docs/perf/sessoes.md). Deixe false.
    TRANSPORTE_COMPARTILHADO: bool = booleano("SIGAA_API_TRANSPORTE_COMPARTILHADO", False)
    #: conexões HTTP keep-alive de CADA sessão (uma sessão navega uma tela por vez; >1 só pra GETs simultâneos)
    CONEXOES_POR_SESSAO: int = int(numero("SIGAA_API_CONEXOES_POR_SESSAO", 4))
    #: negociar HTTP/2 com o SIGAA (o da UFBA só fala HTTP/1.1; deixe false)
    HTTP2: bool = booleano("SIGAA_API_HTTP2", False)
    #: prazo total de uma requisição na API (s); estourou = 504 e a navegação é cancelada
    TIMEOUT_REQUISICAO_S: float = numero("SIGAA_API_TIMEOUT_S", 120)
    #: /v1/status é público e faz um GET no SIGAA a cada chamada; sem isto um atacante usa a API pra
    #: martelar a UFBA. O resultado da sondagem fica em cache por N segundos (0 = sem cache).
    STATUS_CACHE_S: float = numero("SIGAA_API_STATUS_CACHE_S", 10)
    # ---- limites de concorrência da API (anti-DoS por abuso; ver api/limites.py) ----
    #: máximo de requisições EM VOO ao mesmo tempo por token (ou por IP nas rotas logadas sem Bearer);
    #: excedeu → 429 muitas_tentativas. 0 = desliga.
    CONC_POR_TOKEN: int = int(numero("SIGAA_API_CONC_POR_TOKEN", 6))
    #: máximo de requisições em voo por IP nas rotas públicas /v1/publico/*; excedeu → 429. 0 = desliga.
    CONC_POR_IP: int = int(numero("SIGAA_API_CONC_POR_IP", 8))
    #: máximo de requisições em voo na API inteira; a mais espera CONC_ESPERA_S e senão → 503. 0 = desliga.
    CONC_GLOBAL: int = int(numero("SIGAA_API_CONC_GLOBAL", 128))
    #: quanto uma requisição espera por vaga no teto global antes de 503 sigaa_ocupado (s)
    CONC_ESPERA_S: float = numero("SIGAA_API_CONC_ESPERA_S", 20)
    #: comprimir respostas JSON maiores que isso (bytes) com gzip quando o cliente aceita; 0 = desliga
    GZIP_MIN_BYTES: int = int(numero("SIGAA_API_GZIP_MIN_BYTES", 2048))
    #: limiares do coletor de lixo (gc.set_threshold) — o padrão do Python é 700,10,10
    GC_LIMIARES: tuple[int, ...] = tuple(int(x) for x in lista("SIGAA_API_GC_LIMIARES", "50000,20,20"))
    #: /v1/status (sem login) mostra os contadores internos (sessões ativas, conexões ao SIGAA em uso,
    #: processos de parse)? Desligado eles vêm null: é informação de operação, não de cliente, e ajuda
    #: quem ataca a medir o efeito de uma rajada. Ligue pra monitorar (de preferência atrás de rede privada).
    STATUS_DETALHADO: bool = booleano("SIGAA_API_STATUS_DETALHADO", False)
    # ---- cache (ver api/cache_dados.py) ----
    #: liga/desliga tudo
    CACHE: bool = booleano("SIGAA_API_CACHE", True)
    #: ``redis://...`` pra compartilhar entre workers; vazio = memória
    CACHE_URL: str = texto("SIGAA_API_CACHE_URL")
    #: segredo do HMAC das chaves de aluno e da cifra no Redis; vazio = aleatório por processo, e dado de
    #: aluno nunca sai da memória local. Vai cru (sem tirar espaços): é o mesmo texto em todos os workers
    CACHE_SEGREDO: str = cru("SIGAA_API_CACHE_SEGREDO")
    #: segredo mais curto que isso é recusado
    CACHE_SEGREDO_MIN: int = int(numero("SIGAA_API_CACHE_SEGREDO_MIN", 16))
    #: teto da memória
    CACHE_MAX_BYTES: int = int(numero("SIGAA_API_CACHE_MAX_MB", 256) * 1024 * 1024)
    #: quando um token EXPIRA (TTL/ociosidade), apagar o cache do aluno (L1/L2) junto, como no logout —
    #: senão o dado pessoal fica até o TTL+stale de cada entrada (até dias). false = mantém (login seguinte
    #: já acha o cache quente). Ver docs/seguranca/privacidade.md
    CACHE_APAGAR_AO_EXPIRAR: bool = booleano("SIGAA_API_CACHE_APAGAR_AO_EXPIRAR", True)
    # ---- cache HTTP (ver api/cache.py e docs/cache.md) ----
    #: buscar sozinho, logo depois do login, as rotas que o aluno costuma abrir
    PREAQUECER: bool = booleano("SIGAA_API_PREAQUECER", True)
    #: o que o app costuma pedir logo depois do login (na ordem)
    PREAQUECER_ROTAS: list[str] = lista("SIGAA_API_PREAQUECER_ROTAS", ",".join([
        "/v1/portal",
        "/v1/me",
        "/v1/turmas",
        "/v1/grade-horaria",
        "/v1/historico",
        "/v1/indices",
        "/v1/integralizacao",
        "/v1/matricula",
    ]))
    #: começa tantos segundos depois do login
    PREAQUECER_ESPERA: float = numero("SIGAA_API_PREAQUECER_ESPERA", 0.4)
    #: e só usa a sessão depois de o aluno ficar esse tempo sem requisição (s)
    PREAQUECER_SILENCIO: float = numero("SIGAA_API_PREAQUECER_SILENCIO", 0.3)
    #: ``?fresco=true``/``no-cache`` por aluno (ou IP, no público) por minuto. 0 = sem teto
    MAX_FRESCO_POR_MIN: int = int(numero("SIGAA_API_MAX_FRESCO_POR_MIN", 20))
    # ---- camada HTTP (ver docs/seguranca/http.md) ----
    #: origens liberadas no CORS (vírgula). Vazio (padrão) = nenhuma: a API é chamada de servidor/script/app,
    #: não do navegador de outro site. "*" libera qualquer origem (nunca junto com credenciais: a API não usa cookie).
    CORS: list[str] = lista("SIGAA_API_CORS")
    #: maior corpo de requisição aceito (bytes); passou = 413. 0 = sem limite
    MAX_CORPO_BYTES: int = int(numero("SIGAA_API_MAX_CORPO_BYTES", 64 * 1024))
    #: ... exceto nos uploads (PUT /v1/me/foto da frente de ações: foto de 2 MB em base64 ≈ 2,7 MB)
    MAX_CORPO_UPLOAD_BYTES: int = int(numero("SIGAA_API_MAX_CORPO_UPLOAD_BYTES", 4 * 1024 * 1024))
    #: maior caminho+query aceito (bytes); passou = 414. 0 = sem limite
    MAX_URL_BYTES: int = int(numero("SIGAA_API_MAX_URL_BYTES", 8 * 1024))
    #: cabeçalhos da requisição: soma de bytes e quantidade; passou = 431. 0 = sem limite
    MAX_CABECALHOS_BYTES: int = int(numero("SIGAA_API_MAX_CABECALHOS_BYTES", 32 * 1024))
    MAX_CABECALHOS: int = int(numero("SIGAA_API_MAX_CABECALHOS", 100))
    #: Strict-Transport-Security: "auto" = só quando a requisição chegou por HTTPS (scope.scheme; atrás de
    #: proxy, rode o uvicorn com --proxy-headers e --forwarded-allow-ips do proxy); "true" = sempre; "false" = nunca
    HSTS: str = texto("SIGAA_API_HSTS", "auto")
    #: hosts aceitos no cabeçalho Host (vírgula; "*.exemplo.br" vale). Vazio (padrão) = qualquer um
    HOSTS: list[str] = lista("SIGAA_API_HOSTS")
    #: publicar /docs, /redoc e /openapi.json (desligue em produção se não quiser expor o mapa da API)
    DOCS: bool = booleano("SIGAA_API_DOCS", True)
    #: maior foto repassada por /v1/fotos e /v1/me/foto (bytes); passou = 502
    FOTO_MAX_BYTES: int = int(numero("SIGAA_API_FOTO_MAX_BYTES", 2 * 1024 * 1024))
    # ---- transporte da senha (ver api/login_seguro.py) ----
    #: login/Basic por HTTP puro: "auto" (padrão) = só do próprio host (loopback); "true" = só HTTPS; "false" = aceita
    EXIGIR_HTTPS: str = texto("SIGAA_API_EXIGIR_HTTPS", "auto")
    #: aceitar login com corpo cifrado (chave pública em GET /v1/auth/chave)
    LOGIN_CIFRADO: bool = booleano("SIGAA_API_LOGIN_CIFRADO", True)
    #: validade do "ts" de um login cifrado (s); cada envelope vale uma vez só
    LOGIN_CIFRADO_JANELA_S: float = numero("SIGAA_API_LOGIN_CIFRADO_JANELA_S", 300)


config = Config()
