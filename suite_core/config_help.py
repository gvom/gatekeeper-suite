"""Texto de ajuda por configuração: o que ela faz e **o que muda** quando você a altera.

A `description` do registro diz o que a chave *é* — cabe num botão e é o rótulo. Não é suficiente na
hora de decidir: "Teto por backend na cadeia" não diz que baixá-lo faz backends lentos serem pulados
e a decisão cair no próximo, nem que subi-lo consome o orçamento total antes de a cadeia acabar.

Cada entrada aqui responde três coisas, na ordem: **para que serve**, **o que muda se aumentar/ligar**,
e **o risco** quando existe. Frases curtas, porque o destino é uma tela de celular.

Catálogo separado do inventário de propósito: `config_registry` é lido no caminho de decisão do
guardião, e não deve carregar quilos de texto que só a tela usa. Há teste afirmando cobertura de
100% das chaves — ajuda faltando é chave que o usuário não entende, e o objetivo era justamente esse.
"""
from __future__ import annotations

from typing import Dict, Optional

# ── guardião ────────────────────────────────────────────────────────────────
_GUARDIAO = {
    "GATEKEEPER_TIMEOUT":
        "Tempo total que o guardiao pode gastar decidindo uma chamada. Estourado, cai no fallback. "
        "Aumentar da mais chance de a cadeia de backends responder; diminuir devolve o controle "
        "mais rapido, com mais decisoes vindas do fallback.",
    "GATEKEEPER_AUTO_FLOOR":
        "Quanto o guardiao resolve sozinho no modo autonomo. `balanced` (Autonomo) para em "
        "exfiltracao e destruicao fora do projeto e nega quando a analise falha; `open` (Autonomo "
        "total) resolve quase tudo menos mexer no proprio guardiao e libera quando a analise se "
        "esgota. `strict` e legado e vale como `balanced`.",
    "GATEKEEPER_FALLBACK":
        "Decisao de ultimo recurso quando nada mais decide. `ask` pergunta, `deny` bloqueia. "
        "`deny` e mais seguro e trava mais trabalho legitimo quando os backends estao fora.",
    "GATEKEEPER_FALLBACK_ENABLED":
        "Liga o backend de reserva no fim da cadeia. Ligado, uma cadeia inteira fora do ar ainda "
        "produz decisao real em vez de cair no fallback fixo.",
    "GATEKEEPER_FAILOPEN_MAX_RISK":
        "Risco maximo que pode ser auto-aprovado quando a infraestrutura falha. Acima disso, falha "
        "de backend nunca libera. Subir troca seguranca por continuidade.",
    "GATEKEEPER_FAILOPEN_ALARM":
        "Quantos fail-opens acumulados disparam alarme. Nao muda decisao nenhuma: muda quando voce "
        "e avisado de que o guardiao vem liberando por falha em vez de por analise.",
    "GATEKEEPER_DENY_AUTO":
        "Permite negar automaticamente quando existe alternativa acionavel a oferecer. Desligado, "
        "esses casos viram pergunta — mais interrupcao, menos bloqueio automatico.",
    "GATEKEEPER_PARANOID":
        "Eleva o rigor da classificacao: o que seria medio vira alto. Mais perguntas, menos "
        "auto-aprovacao. Util em maquina com dado sensivel.",
    "GATEKEEPER_DEEP_INSPECTION":
        "Analisa o conteudo de uma edicao, nao so o caminho do arquivo. Desligar acelera a decisao "
        "e deixa passar padrao perigoso escrito dentro do arquivo.",
    "GATEKEEPER_SMART_REVIEW":
        "Revisao extra por LLM para edicoes suspeitas. Ligar custa uma chamada a mais por edicao "
        "suspeita e melhora a distincao entre refatoracao e sabotagem.",
    "GATEKEEPER_SMART_REVIEW_TIERS":
        "Quais niveis de risco acionam o Smart Review. Incluir niveis mais baixos cobre mais casos "
        "e multiplica chamadas de LLM em edicoes rotineiras.",
    "GATEKEEPER_SMART_REVIEW_TIMEOUT":
        "Prazo do Smart Review. Estourado, a edicao segue pelo caminho normal. Baixo demais faz a "
        "revisao extra nunca concluir e virar custo sem beneficio.",
    "GATEKEEPER_SMART_REVIEW_MAX_FILES":
        "Quantos arquivos o Smart Review le por decisao. Mais arquivos dao mais contexto e mais "
        "tokens; o teto existe para uma edicao ampla nao virar leitura do projeto inteiro.",
    "GATEKEEPER_SMART_REVIEW_FILE_CHARS":
        "Caracteres lidos de cada arquivo no Smart Review. Baixo demais mostra so o comeco e a "
        "revisao opina sobre trecho; alto demais estoura a janela do modelo.",
    "GATEKEEPER_CONFIDENCE_MIN":
        "Confianca minima para aceitar a decisao do LLM. Abaixo dela a resposta e descartada e o "
        "fluxo continua. Subir gera mais perguntas e menos decisao automatica duvidosa.",
    "GATEKEEPER_CONFIDENCE_MIN_DENY":
        "Confianca minima para um `deny` automatico — mais alta que a de aprovar, de proposito: "
        "negar por engano custa o trabalho. Baixar aumenta bloqueio indevido.",
    "GATEKEEPER_QUICK_SCORE_HIGH":
        "Score do pre-filtro a partir do qual o risco e alto, antes de qualquer LLM. Baixar faz "
        "mais comandos serem tratados como alto risco sem custo de inferencia.",
    "GATEKEEPER_THIRD_PARTY_MINIMAL":
        "Envia apenas metadados a backends de terceiros, nunca corpo de codigo. Desligar melhora a "
        "analise e faz o seu codigo sair da maquina. Mude com consciencia.",
    "GATEKEEPER_CONTENT_ANALYSIS":
        "Analisa o conteudo de scripts inline e arquivos do projeto para julgar o que o codigo FAZ. "
        "`off` desliga; `local` (padrao) usa so backend local; `all` usa qualquer backend, redigindo "
        "antes. `all` faz codigo do projeto sair da maquina.",
    "GATEKEEPER_CONTENT_TIMEOUT":
        "Prazo por chamada de analise de conteudo. Conteudo grande e fatiado em varias chamadas, "
        "entao o custo total e este valor multiplicado pelo numero de fatias.",
    "GATEKEEPER_EXTRACT_CONTEXT":
        "Linhas mostradas ao redor de um trecho de risco quando o guardiao extrai a evidencia. Mais "
        "linhas ajudam a entender, e aumentam o que viaja para o backend.",
    "GATEKEEPER_EXTRACT_HEAD_TAIL":
        "Linhas do inicio e do fim do arquivo incluidas na extracao. E o que da ao modelo a nocao do "
        "arquivo como um todo sem enviar o arquivo inteiro.",
    "GATEKEEPER_EDIT_TIMEOUT":
        "Prazo para decidir uma edicao dentro do projeto. Separado do prazo geral porque edicao de "
        "projeto e o caso mais comum e merece resposta rapida.",
    "GATEKEEPER_SUSPICIOUS_TIMEOUT":
        "Prazo para decidir uma edicao classificada como suspeita. Maior que o de edicao normal, "
        "porque aqui vale gastar mais tempo antes de decidir.",
    "GATEKEEPER_CACHE_TTL":
        "Validade do cache de decisoes. O mesmo comando no mesmo diretorio reusa a decisao por este "
        "periodo. Aumentar economiza inferencia e demora mais a refletir mudanca de configuracao.",
    "GATEKEEPER_SESSION_HISTORY":
        "Quantas decisoes ficam no historico da sessao, usado como contexto. Mais historico da mais "
        "contexto ao backend e aumenta o prompt.",
    "GATEKEEPER_ASYNC_MAX_QUIET_S":
        "Ate quando uma tarefa em segundo plano sem sinal de vida ainda impede o aviso de conclusao "
        "e a retomada automatica. O Claude Code as vezes deixa na lista uma tarefa que ja terminou, e "
        "sem este teto ela cala o verificador para sempre: nesta maquina uma tarefa morta calou 24 "
        "encerramentos seguidos ao longo de dois dias. Tarefa que continua escrevendo na saida nunca "
        "e descartada, por mais que demore. Aumentar tolera tarefas longas e silenciosas; diminuir "
        "recupera o aviso mais cedo.",
    "GATEKEEPER_HOOK_BUDGET":
        "Orcamento total da invocacao do hook, incluindo rede e espera remota. E o teto que impede o "
        "Claude Code de matar o processo no meio — e processo morto libera a ferramenta.",
    "GATEKEEPER_LOG_ENABLED":
        "Grava o log do guardiao. Desligar economiza disco e remove a unica trilha para diagnosticar "
        "por que uma decisao saiu como saiu.",
    "GATEKEEPER_JSON_FORMAT":
        "Pede resposta estruturada em JSON ao backend. Desligar aceita texto livre, o que aumenta "
        "resposta ilegivel e decisao descartada.",
    "GATEKEEPER_INSIDE":
        "Marcador interno: vale 1 quando o processo roda dentro do proprio guardiao. E a guarda "
        "anti-recursao. Nao edite.",
    "GATEKEEPER_PROJECT_CWD":
        "Diretorio do projeto, injetado a cada evento pelo hardener. E o que permite a politica por "
        "projeto ser lida do lugar certo. Nao edite a mao.",
    "GATEKEEPER_SUITE_LAUNCHED_BY":
        "Como a suite foi iniciada (python, npm). Usado em diagnostico e telemetria. Nao muda "
        "comportamento de decisao.",
}

# ── modelos / backends ──────────────────────────────────────────────────────
_BACKENDS = {
    "GATEKEEPER_BACKEND":
        "Backend primario, usado quando nao ha cadeia configurada. Trocar muda quem decide, e com "
        "isso custo, latencia e qualidade da analise.",
    "GATEKEEPER_BACKEND_CHAIN":
        "Cadeia ordenada de backends, separada por virgula. A ordem e tentada de cima para baixo — "
        "ponha o mais barato e rapido primeiro. Um nome invalido derruba toda decisao para `ask`.",
    "GATEKEEPER_FALLBACK_BACKEND":
        "Backend tentado quando nao existe cadeia e o primario falha. Sem isto, falha do primario "
        "vai direto ao fallback fixo.",
    "GATEKEEPER_BACKEND_DISABLED":
        "Backends desativados, separados por virgula. Um backend aqui e pulado em qualquer "
        "decisao, mesmo que apareca na cadeia ou seja pedido explicitamente.",
    "GATEKEEPER_MODEL":
        "Modelo do Ollama local. Modelo maior decide melhor e demora mais em CPU; o pequeno responde "
        "em segundos e erra mais em comando ambiguo.",
    "GATEKEEPER_OLLAMA_URL":
        "Endereco do Ollama. Aponte para outra maquina para tirar a inferencia do seu computador — a "
        "latencia de rede entra no orcamento da decisao.",
    "GATEKEEPER_OLLAMA_NUM_CTX":
        "Janela de contexto do Ollama. Baixo demais faz o servidor TRUNCAR o prompt em silencio, e a "
        "decisao sai de um prompt mutilado. Subir consome memoria.",
    "GATEKEEPER_OLLAMA_NUM_PREDICT":
        "Maximo de tokens gerados. A decisao cabe em poucas dezenas; valor alto so faz o modelo "
        "gastar tempo escrevendo depois de ja ter decidido.",
    "GATEKEEPER_OLLAMA_COMPACT_PROMPT":
        "Usa a versao compacta das regras no modelo local, que tem janela pequena. Medido: reduz o "
        "prompt de ~4.000 para ~970 tokens. Desligar da regras completas e arrisca truncamento.",
    "GATEKEEPER_OLLAMA_HEALTH_TTL":
        "Por quanto tempo um health check do Ollama e considerado valido. Maior evita sondar a cada "
        "decisao; menor descobre mais rapido que o servidor caiu.",
    "GATEKEEPER_OLLAMA_STREAM_READ_TIMEOUT":
        "Teto de leitura do stream do Ollama. Protege contra um modelo que comeca a responder e "
        "trava no meio. Baixo demais corta resposta de modelo lento em CPU.",
    "GATEKEEPER_GEMINI_API_KEY":
        "Credencial do Gemini. Guardada no cofre, nunca transmitida e nunca editavel pelo Telegram.",
    "GATEKEEPER_GEMINI_MODEL":
        "Modelo do Gemini. Trocar muda custo por chamada e qualidade — modelo `flash` e barato e "
        "rapido; o maior analisa melhor comando ambiguo.",
    "GATEKEEPER_GEMINI_URL":
        "Endpoint compativel com OpenAI do Gemini. Altere apenas para proxy ou regiao especifica.",
    "GATEKEEPER_CEREBRAS_API_KEY":
        "Credencial da Cerebras. Guardada no cofre, nunca transmitida e nunca editavel pelo Telegram.",
    "GATEKEEPER_CEREBRAS_MODEL":
        "Modelo da Cerebras. A plataforma e rapida; o modelo determina o quanto ela entende de "
        "comando de shell complexo.",
    "GATEKEEPER_CEREBRAS_URL":
        "Endpoint da Cerebras. Altere apenas para proxy.",
    "GATEKEEPER_CUSTOM_API_KEY":
        "Credencial do backend self-hosted. Guardada no cofre e nunca editavel pelo Telegram.",
    "GATEKEEPER_CUSTOM_URL":
        "Endpoint do backend self-hosted, compativel com a API da OpenAI. E o caminho para usar um "
        "modelo proprio sem o codigo sair da sua rede.",
    "GATEKEEPER_CUSTOM_MODEL":
        "Nome do modelo no backend self-hosted, como ele mesmo o publica.",
    "GATEKEEPER_OLLAMA_MANAGE":
        "Com o Ollama na cadeia, o monitor do governor o inicia quando ha sessao rodando e o para "
        "quando nao ha mais (ou todas pausadas/esperando limite). So para o que ele mesmo iniciou.",
    "GATEKEEPER_OMNIROUTE_MANAGE":
        "Com o OmniRoute na cadeia, o monitor do governor o inicia quando ha sessao rodando e o "
        "para quando nao ha mais. Um OmniRoute iniciado por outro programa nunca e parado.",
    "GATEKEEPER_LOCAL_SERVICE_IDLE_S":
        "Quanto tempo sem sessao rodando antes de parar Ollama/OmniRoute iniciados pela suite. "
        "Evita derrubar e subir de novo entre uma pausa curta e outra.",
    "GATEKEEPER_OMNIROUTE_URL":
        "Endpoint do OmniRoute local (`omniroute serve`). O padrao aponta para a porta 20128 da "
        "propria maquina; o monitor do governor sobe e desce o servico conforme as sessoes.",
    "GATEKEEPER_OMNIROUTE_API_KEY":
        "Chave do OmniRoute (OMNIROUTE_API_KEY do ~/.omniroute/.env). Necessaria quando o "
        "OmniRoute exige chave; sem ela as chamadas voltam 401.",
    "GATEKEEPER_OMNIROUTE_MODEL":
        "Modelo pedido ao OmniRoute. `auto` deixa o proprio OmniRoute escolher e trocar de "
        "provedor quando um falha.",
    "GATEKEEPER_OPENAI_BASE_URL":
        "Endpoint da OpenAI. Altere para proxy ou para um servico compativel.",
    "GATEKEEPER_OPENAI_MODEL":
        "Modelo da OpenAI. Muda custo por decisao e qualidade da analise.",
    "OPENROUTER_API_KEY":
        "Credencial do OpenRouter. Guardada no cofre, nunca transmitida e nunca editavel pelo Telegram.",
    "GATEKEEPER_OPENROUTER_MODEL":
        "Modelo no OpenRouter, no formato `provedor/modelo`. E a via para testar modelos diferentes "
        "sem criar conta em cada provedor.",
    "GATEKEEPER_HF_URL":
        "Endpoint de inferencia do HuggingFace. Vazio desabilita este backend.",
    "GATEKEEPER_CLAUDE_MODEL":
        "Modelo da API Anthropic usado como backend. Muda custo e profundidade da analise.",
    "GATEKEEPER_CLAUDE_CLI":
        "Binario do Claude Code usado no fallback headless. Altere se ele nao estiver no PATH.",
    "GATEKEEPER_CLAUDE_HEADLESS":
        "Usa `claude -p` como ultima tentativa de decisao real, antes do fallback fixo. E a opcao "
        "mais caras da cadeia; desligar deixa a falha total cair direto no fallback.",
    "GATEKEEPER_CLAUDE_HEADLESS_MODEL":
        "Modelo do fallback headless. `haiku` e o barato; modelo maior decide melhor e custa mais "
        "num caminho que so roda quando todo o resto falhou.",
    "GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT":
        "Prazo do fallback headless. Precisa caber no que sobrou do orcamento do hook, senao a "
        "tentativa comeca sem chance de terminar.",
    "GATEKEEPER_CLAUDE_HEADLESS_MIN_BUDGET":
        "Orcamento minimo restante para valer a pena tentar o headless. Abaixo disso ele e pulado — "
        "comecar uma chamada caras que vai ser cortada e gastar sem decidir.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT":
        "Teto de cada backend da cadeia. Baixar faz backend lento ser pulado e a decisao passar ao "
        "proximo; subir pode consumir o orcamento total antes de a cadeia acabar.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA":
        "Teto proprio do Ollama, que roda por ultimo com prazo fora do orcamento da cadeia. "
        "Alto demais segura o hook esperando um modelo local que nao vai responder.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT_OMNIROUTE":
        "Teto proprio do OmniRoute. Ele ja troca de provedor internamente; um teto curto evita "
        "esperar o roteador inteiro quando todos os provedores dele estao lentos.",
    "GATEKEEPER_CHAIN_MIN_ATTEMPT":
        "Tempo minimo restante para valer tentar mais um backend. Evita iniciar uma chamada que vai "
        "morrer no prazo — tentativa cortada custa e nao decide.",
    "GATEKEEPER_CB_THRESHOLD":
        "Falhas consecutivas que abrem o circuito de um backend. Baixar isola um backend instavel "
        "mais rapido; subir insiste mais nele antes de desistir.",
    "GATEKEEPER_CB_RESET":
        "Quanto tempo um backend fica de fora depois de o circuito abrir. Maior protege o orcamento "
        "das decisoes seguintes; menor volta a tentar antes.",
    "GATEKEEPER_CB_PERMANENT_COOLDOWN":
        "Cooldown para erro permanente, como cota estourada ou credencial invalida. Longo de "
        "proposito: reintentar credencial errada gasta prazo para chegar ao mesmo lugar.",
}

# ── rede ────────────────────────────────────────────────────────────────────
_HTTP = {
    "GATEKEEPER_USE_HTTPX":
        "Usa `httpx` quando disponivel, que suporta HTTP/2 e pool de conexoes. Desligar volta ao "
        "cliente da biblioteca padrao — funciona, com mais latencia por chamada.",
    "GATEKEEPER_HTTP_STREAMING":
        "Consome a resposta em stream em vez de esperar o corpo inteiro. Desligar simplifica o "
        "diagnostico e aumenta o tempo ate a primeira palavra da decisao.",
    "GATEKEEPER_HTTP_MAX_RETRIES":
        "Tentativas extras por requisicao. Mais tentativas contornam instabilidade e consomem o "
        "orcamento da decisao; o circuito ainda vale por cima disto.",
    "GATEKEEPER_HTTP_CONNECT_TIMEOUT":
        "Teto para abrir a conexao. Baixo descarta backend inalcancavel depressa; alto demais gasta "
        "o prazo esperando servidor que nao vai responder.",
    "GATEKEEPER_HTTP_READ_TIMEOUT":
        "Teto para ler a resposta. E o que precisa ser generoso com modelo local em CPU, que demora "
        "para gerar.",
    "GATEKEEPER_HTTP_WRITE_TIMEOUT":
        "Teto para enviar a requisicao. So importa com prompt grande em rede lenta.",
    "GATEKEEPER_HTTP_POOL_TIMEOUT":
        "Teto de espera por uma conexao livre do pool. Estourar aqui indica chamadas concorrentes "
        "acima do que o pool suporta.",
    "GATEKEEPER_CONNECT_TIMEOUT":
        "Teto de conexao do caminho sem `httpx`. Vale quando `GATEKEEPER_USE_HTTPX` esta desligado "
        "ou a biblioteca nao esta instalada.",
    "GATEKEEPER_HTTP_BACKOFF_BASE":
        "Base da espera entre tentativas, que cresce a cada falha. Maior alivia o servico do outro "
        "lado e consome mais do prazo da decisao.",
    "GATEKEEPER_HTTP_BACKOFF_JITTER":
        "Aleatoriedade somada ao backoff. Existe para varias sessoes nao reintentarem no mesmo "
        "instante e derrubarem o backend juntas.",
}

# ── limites de uso ──────────────────────────────────────────────────────────
_GOVERNOR = {
    "GOVERNOR_MONITORING_INTERVAL_MS":
        "Intervalo entre leituras de uso. Menor detecta a aproximacao do limite mais cedo e consulta "
        "mais; o daemon precisa reiniciar para o novo valor valer.",
    "GOVERNOR_SAFETY_MARGIN_MS":
        "Piso da margem de seguranca antes do limite. E o que transforma 'vai estourar' em pausa "
        "antes do estouro. Maior pausa mais cedo e desperdica capacidade.",
    "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE":
        "Teto geral de uso para janelas sem teto proprio. Chegar nele pausa a execucao. Subir usa "
        "mais da cota e reduz a folga para o consumo em voo.",
    "GOVERNOR_MAX_USAGE_FIVE_HOUR":
        "Teto da janela de 5 horas — a que produz o 'session limit'. E o limite que mais aparece no "
        "dia a dia; mais baixo pausa antes e protege a sessao.",
    "GOVERNOR_MAX_USAGE_SEVEN_DAY":
        "Teto da janela semanal, que custa DIAS para resetar. Deixe conservador: estourar aqui para "
        "o trabalho por muito mais tempo que a janela de 5h.",
    "GOVERNOR_USAGE_HYSTERESIS":
        "Quanto o uso precisa cair abaixo do teto para retomar. Existe para nao ficar pausando e "
        "retomando em volta do limite. Maior espera mais para voltar.",
    "GOVERNOR_RESUME_HORIZON_FACTOR":
        "Multiplo da margem exigido para soltar uma pausa PREDITIVA. Maior exige folga mais clara "
        "antes de voltar; menor retoma mais cedo e arrisca pausar de novo.",
    "GOVERNOR_PAUSE_MIN_DWELL_MS":
        "Tempo minimo que uma pausa segura, mesmo que o uso caia — exceto em reset confirmado. Evita "
        "que uma leitura oscilante libere a pausa no instante seguinte.",
    "GOVERNOR_RESET_MIN_ADVANCE_MS":
        "Quanto `resets_at` precisa avancar para contar como reset de verdade. Abaixo disso a "
        "mudanca e tratada como ruido da API, nao como janela nova.",
    "GOVERNOR_RESET_MIN_UTILIZATION_DROP":
        "Queda de uso que caracteriza um reset. Junto com o avanco do horario, e o que distingue "
        "reset real de flutuacao de leitura.",
    "GOVERNOR_BURN_RATE_WINDOW_MS":
        "Janela deslizante da tendencia de consumo. Curta reage rapido a rajada; longa e mais estavel "
        "e demora a perceber aceleracao.",
    "GOVERNOR_MINIMUM_SAMPLES_FOR_PREDICTION":
        "Amostras minimas antes de projetar consumo. Poucas amostras produzem previsao nervosa; "
        "muitas atrasam a primeira previsao util.",
    "GOVERNOR_MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST":
        "Piso do custo estimado de cada chamada em voo. E o que impede a conta de ignorar trabalho "
        "que ja saiu e ainda nao apareceu na metrica.",
    "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME":
        "Capacidade livre considerada suficiente para retomar. Maior exige folga confortavel e "
        "mantem a pausa por mais tempo.",
    "GOVERNOR_HEARTBEAT_INTERVAL_MS":
        "Intervalo do aviso de 'ainda pausado'. Menor lembra mais; maior evita encher o Telegram "
        "durante uma pausa longa.",
    "GOVERNOR_HOOK_WAIT_TIMEOUT_MS":
        "Quanto a barreira espera antes de desistir e liberar a chamada. Este e o teto que decide "
        "entre 'esperar o reset' e 'liberar por tempo'.",
    "GOVERNOR_RESET_CHECK_INTERVAL_MS":
        "Frequencia com que a barreira reconsulta o estado enquanto espera. Menor retoma mais rapido "
        "depois do reset e le o disco mais vezes.",
    "GOVERNOR_INFLIGHT_TTL_MS":
        "Validade de um marcador de chamada em voo. E a limpeza para processo morto nao deixar "
        "marcador eterno inflando a estimativa de consumo.",
    "GOVERNOR_METRICS_CACHE_TTL_MS":
        "Validade do cache da leitura de uso. Maior reduz consultas a API; menor toma decisao com "
        "numero mais fresco.",
    "GOVERNOR_METRICS_HTTP_TIMEOUT_MS":
        "Teto da sonda de uso. Estourar repetidamente conta como metrica indisponivel.",
    "GOVERNOR_METRICS_FAILOPEN_AFTER_MS":
        "Tempo sem metricas apos o qual uma pausa e liberada. Sem isto, API de uso fora do ar "
        "manteria a suite pausada indefinidamente. Menor libera mais rapido, com menos protecao.",
    "GOVERNOR_STATE_CHANGE_NOTIFICATION_MODE":
        "Como mudancas de estado sao propagadas para a barreira. `polling` e o modo verificado; "
        "altere apenas com motivo.",
    "GOVERNOR_STATE_FILE_PATH":
        "Arquivo onde o estado do governor e gravado. Mover exige que a barreira e o daemon "
        "concordem no caminho, senao um pausa e o outro nao ve.",
    "GOVERNOR_CHECKPOINT_PATH":
        "Checkpoint da sessao pausada. E o que permite dizer o que foi interrompido depois de uma "
        "pausa longa.",
    "GOVERNOR_LOCK_FILE_PATH":
        "Lock de instancia unica do daemon. Impede dois monitores concorrendo pela mesma leitura.",
    "GOVERNOR_LOG_FILE_PATH":
        "Log do governor. E onde ficam as decisoes de pausa e retomada com o motivo de cada uma.",
    "GOVERNOR_INFLIGHT_DIR_PATH":
        "Diretorio dos marcadores de chamada em voo, usados para estimar consumo ainda nao medido.",
    "GOVERNOR_RECOVERY_DIR_PATH":
        "Diretorio do journal de recuperacao. Cada chamada retida pela barreira ganha um registro "
        "aqui, e e por ele que a sessao interrompida pode ser retomada.",
}

# ── notificações, remoto, interface ─────────────────────────────────────────
_OUTROS = {
    "GATEKEEPER_NOTIFY_PAUSE":
        "Avisa no Telegram quando o governor pausa. Desligar deixa a pausa silenciosa — o trabalho "
        "para e voce descobre depois.",
    "GATEKEEPER_NOTIFY_RESUME":
        "Avisa quando a execucao e retomada. E o par do aviso de pausa: sem ele, voce sabe que parou "
        "e nao sabe que voltou.",
    "GATEKEEPER_NOTIFY_RECOVERY":
        "Avisa quando uma sessao interrompida pode ser retomada. Desligar nao perde o registro de "
        "recuperacao, so o lembrete.",
    "GATEKEEPER_NOTIFY_HEARTBEAT":
        "Avisa periodicamente que a pausa continua ativa. Desligar reduz mensagem durante pausa "
        "longa e remove o sinal de que ela nao foi esquecida.",
    "GATEKEEPER_LIVE":
        "Espelho do terminal no Telegram: cada sessao mantem UMA mensagem com o texto "
        "mais recente (tool calls colapsados), editada in-place e criada em silencio "
        "(sem som/vibracao). Tambem liga/desliga pelo chat com `gk live on|off`. "
        "ESCOPO GLOBAL: ligado, TODO projeto/sessao deste usuario emite para o mesmo "
        "chat — inclusive projetos sensiveis abertos em paralelo.",
    "GATEKEEPER_LIVE_THROTTLE":
        "Intervalo minimo entre edicoes da mensagem live de uma mesma sessao. Menor = "
        "espelho mais fresco e mais chamadas a Bot API; o rate do Telegram e "
        "compartilhado com as permissoes remotas.",
    "GATEKEEPER_SUITE_DISABLED":
        "Interruptor mestre da suite: com true, TODOS os hooks (guardiao, governor, "
        "gates de plano, verificador) devolvem passthrough imediato — nada e analisado, "
        "nada e bloqueado. So editavel pelo CLI local (suite_cli disable/enable); nunca "
        "pelo Telegram, para o canal protegido nao poder desligar o protetor.",
    "GATEKEEPER_NOTIFY_QUIET_START":
        "Hora (0-23) em que comeca a janela de silencio: notificacoes do governor deixam "
        "de ser enviadas ate a hora de fim. Vazio desliga a janela.",
    "GATEKEEPER_NOTIFY_QUIET_END":
        "Hora (0-23) em que termina a janela de silencio das notificacoes. Vazio desliga "
        "a janela.",
    "GATEKEEPER_CONTENT_CHUNKING":
        "Conteudo maior que o orcamento do backend e analisado em partes (chunk semantico "
        "com overlap + pior parte manda) em vez de devolver 'analise inconclusiva' sem "
        "nenhuma chamada. Desligar restaura o teto antigo de 6 fatias.",
    "GATEKEEPER_CONTENT_CHUNK_BUDGET":
        "Orcamento de tokens por parte na analise de conteudo grande, para o backend "
        "local (backends remotos usam 4x). Maior = menos chamadas e mais contexto por "
        "parte; menor = mais chamadas dentro do mesmo teto de tempo.",
    "GATEKEEPER_CONTENT_OVERLAP_LINES":
        "Quantas linhas do fim de uma parte se repetem no comeco da seguinte. E o que "
        "garante que um heredoc ou string atravessando a fronteira apareca inteiro em "
        "pelo menos uma janela de leitura.",
    "GATEKEEPER_NOTIFY_PLAN_READY":
        "Avisa no Telegram quando um plano fica pronto aguardando aprovacao no terminal "
        "(ExitPlanMode). Desligar deixa o plano parado em silencio — voce so descobre "
        "voltando ao terminal. Skill que apenas escreve o arquivo de plano nao emite o "
        "evento: use /plan para garantir o aviso.",
    "GATEKEEPER_QUESTION_CONTEXT_CHARS":
        "Quantos caracteres do texto que PRECEDE uma pergunta de multipla escolha vao "
        "junto dela ao Telegram (citacao expansivel). 0 desliga; a pergunta e as opcoes "
        "nunca sao cortadas por causa do contexto.",
    "GATEKEEPER_NOTIFY_COMPLETION":
        "Avisa quando o verificador confirma que o trabalho terminou. Preferencia propria, separada "
        "do aviso de recuperacao: desligar 'sessao pode ser retomada' nao deveria calar a conclusao.",
    "GATEKEEPER_REMOTE":
        "Canal de aprovacao remota. Com `telegram`, as decisoes vao para o seu celular; vazio deixa "
        "tudo no terminal.",
    "GATEKEEPER_REMOTE_CHAT_ID":
        "Unico chat autorizado a decidir. Alterar aqui trancaria voce fora do canal, por isso a "
        "edicao remota e bloqueada.",
    "GATEKEEPER_REMOTE_TOKEN":
        "Token do bot. Guardado no cofre, nunca transmitido e nunca editavel pelo Telegram.",
    "GATEKEEPER_REMOTE_TIMEOUT":
        "Quanto esperar a sua resposta antes de devolver a decisao ao terminal. Maior da mais tempo "
        "para voce responder e prende a ferramenta esperando. Vale para permissao, pergunta e "
        "elicitacao, nos dois modos.",
    "GATEKEEPER_CLOSE_ON_LOCAL":
        "So no modo legado (o hibrido ja faz isso por padrao): quando voce decide no terminal e a "
        "ferramenta roda, a mensagem que ficou no Telegram e encerrada na hora, em vez de esperar "
        "o prazo expirar com botoes que ja nao destravam nada. Desligado por padrao para o legado "
        "continuar exatamente como sempre foi.",
    "GATEKEEPER_REMOTE_MODE":
        "Fluxo da permissao remota. `legacy` e o comportamento de sempre: a suite envia os botoes e "
        "fica esperando a sua resposta antes de liberar o terminal. `hybrid` abre o dialogo do "
        "terminal na hora e deixa o Telegram responder em paralelo, valendo o primeiro que chegar; "
        "exige broker, channel e uma versao recente do Claude Code, e ainda e experimental. A troca "
        "vale a partir da proxima chamada de ferramenta; um processo ja em curso mantem o modo com "
        "que comecou, para nao trocar de canal no meio de uma operacao. Trocar nao apaga a "
        "configuracao do outro modo.",
    "GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION":
        "Versao minima do Claude Code aceita pelo preflight do hibrido. Abaixo dela a semantica de "
        "decisao interrompida e diferente e o dialogo perdedor nao fecha direito. Baixar este valor "
        "nao conserta o problema, so esconde o aviso.",
    "GATEKEEPER_HYBRID_BROKER_START_TIMEOUT":
        "Quanto esperar o broker subir antes de declarar o hibrido degradado. Maior tolera maquina "
        "lenta e atrasa o primeiro pedido; menor devolve o controle ao terminal mais cedo.",
    "GATEKEEPER_HYBRID_CONTEXT_TTL":
        "Por quanto tempo o contexto que o hook registrou continua elegivel para ser ligado a um "
        "pedido do relay. Curto demais faz a permissao chegar sem o motivo do guardiao; longo "
        "demais aumenta a chance de ligar o contexto de outra ferramenta.",
    "GATEKEEPER_HYBRID_UPDATE_RETENTION":
        "Por quanto tempo o broker guarda um update do Telegram para os consumidores que ainda nao o "
        "leram. Curto demais faz um fluxo lento perder o proprio callback; longo demais so ocupa "
        "memoria, porque o Telegram ja descarta em 24h.",
    "GATEKEEPER_HYBRID_DEGRADED_POLICY":
        "O que fazer quando o hibrido esta ativo e o broker nao responde. `local` registra o aviso e "
        "deixa a decisao com o terminal; `abort` falha alto. Nao existe cair para o legado: isso "
        "comecaria a pescar o Telegram enquanto o broker ainda pode deter o token, e os dois "
        "brigariam por 409. Aprovar nunca e opcao.",
    "GATEKEEPER_UI_LANGUAGE":
        "Idioma da interface: a tela de configuracao, os pedidos de permissao, os avisos do governor "
        "e o relatorio de status. Vale imediatamente.",
    "GATEKEEPER_MINIAPP_ENABLED":
        "Liga a Mini App do Telegram como SEGUNDA forma de usar a suite. Nao remove nada do chat: "
        "os botoes, comandos e mensagens continuam iguais, e a Mini App so acrescenta um botao "
        "'Abrir na Mini App' onde a superficie preferida for miniapp. Sem GATEKEEPER_MINIAPP_STATIC_URL "
        "gravada, ligar aqui nao muda nada. Exige reiniciar o daemon do governor.",
    "GATEKEEPER_MINIAPP_STATIC_URL":
        "Endereco HTTPS da pagina da Mini App (hospedagem estatica). E o destino de todo botao "
        "web_app; por isso so pode ser gravada pelo CLI local — trocar pelo celular seria o vetor "
        "mais barato de phishing. Vazia, a Mini App fica desligada mesmo com o interruptor ligado.",
    "GATEKEEPER_MINIAPP_SURFACE":
        "Preferencia global de superficie. `chat` e o de hoje; `miniapp` acrescenta o botao web_app "
        "nas mensagens dos fluxos habilitados; `auto` usa miniapp so enquanto a API da Mini App esta "
        "batendo (heartbeat de ate 90s) e cai para chat sozinho quando o tunel morre. Nenhum valor "
        "tira botao do chat.",
    "GATEKEEPER_MINIAPP_FLOW_NOTIFY":
        "Superficie das notificacoes do governor (pausa, retomada, heartbeat, conclusao) e do aviso "
        "de plano pronto. `inherit` segue GATEKEEPER_MINIAPP_SURFACE; os outros valores sobrepoem "
        "so para este fluxo. O texto da notificacao nao muda; muda se ha um botao web_app abaixo.",
    "GATEKEEPER_MINIAPP_FLOW_STATUS":
        "Superficie do /status. Com miniapp, a resposta do chat ganha um botao para abrir a tela "
        "de status na Mini App; o texto do chat continua completo. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_CONFIG":
        "Superficie do /config. Com miniapp, a tela paginada do chat continua e ganha um botao "
        "'Abrir no app'; a Mini App mostra as mesmas chaves editaveis. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_PLAN":
        "Superficie do plano: leitura integral (o chat corta em 3000 caracteres) e, a partir da "
        "Fase 6 do arco, decisao. Os botoes Executar/Modificar do chat continuam; quem responder "
        "primeiro vence. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_QUESTION":
        "Superficie do formulario de pergunta (AskUserQuestion). Com miniapp, a primeira pergunta "
        "ganha um botao para abrir o formulario completo; responder pelo chat continua possivel. "
        "`inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_PERMISSION":
        "Superficie do pedido de permissao remota. Com miniapp, a mensagem ganha um botao para ver "
        "detalhes e decidir no app; Allow/Deny/Local do chat continuam e a primeira decisao vence. "
        "Timeout continua caindo no terminal, nunca em negar. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_API_PORT":
        "Porta em 127.0.0.1 onde a API da Mini App escuta. Fixa porque o cliente de tunel precisa "
        "de um destino estavel. Mudar exige reiniciar o daemon do governor e reconfigurar o tunel.",
    "GATEKEEPER_MINIAPP_API_URL":
        "Endereco publico da API quando o tunel tem hostname estavel (cloudflared named tunnel). "
        "Vazia, o daemon usa a URL que o cliente de tunel anunciar — que muda a cada subida em "
        "quick tunnel e mata botoes de mensagens antigas.",
    "GATEKEEPER_MINIAPP_TUNNEL":
        "Qual cliente de tunel o daemon do governor sobe junto com a API. `none` significa que voce "
        "gerencia o tunel por fora (ou usa named tunnel como servico). Reinicio do daemon.",
    "GATEKEEPER_MINIAPP_INITDATA_MAX_AGE":
        "Por quanto tempo um initData assinado pelo Telegram continua aceito. Curto obriga a reabrir "
        "o app com mais frequencia; longo alarga a janela de replay de um initData vazado. So CLI.",
    "GATEKEEPER_MINIAPP_SPAWN":
        "Liga o botao + da Mini App, que abre uma janela do Windows Terminal com uma sessao nova do "
        "Claude Code executando o pedido digitado. E execucao de comando a partir do celular, por "
        "isso so muda pela CLI. A sessao nova nasce em modo manual.",
    "GATEKEEPER_MINIAPP_SPAWN_DIRS":
        "Pastas, separadas por ponto e virgula, que o botao + aceita alem das pastas de sessoes que "
        "ja estiveram abertas nesta maquina. Pasta fora da lista e recusada. So CLI.",
    "GATEKEEPER_MINIAPP_HIDE_CWD":
        "Sessoes cuja pasta contem um destes trechos (separados por ponto e virgula) ficam fora da "
        "Mini App. O padrao esconde as sessoes de observacao do claude-mem.",
    "GATEKEEPER_MINIAPP_POLL_CAP_S":
        "Enquanto existe um card da Mini App aguardando resposta, o laco do hook consulta o Telegram "
        "neste intervalo (em vez de ~25s) para honrar a decisao vinda do app mais rapido. Menor = "
        "mais responsivo e mais chamadas a Bot API durante a espera.",
}

HELP: Dict[str, str] = {}
for _bloco in (_GUARDIAO, _BACKENDS, _HTTP, _GOVERNOR, _OUTROS):
    HELP.update(_bloco)


def help_for(key: str, *, fallback: str = "", lang: str = "en") -> str:
    """Ajuda da chave, ou o `fallback` (normalmente a `description` do registro).

    Nunca levanta e nunca devolve vazio quando há `fallback`: uma tela sem explicação é pior que uma
    explicação curta, e foi a falta dela que motivou este catálogo.

    `lang="en"` (fase 4 do plano 2026-08-20) resolve pelo espelho HELP_EN; tradução
    ausente cai no pt — ajuda faltando é pior que ajuda no idioma errado.
    """
    if str(lang).lower() == "en":
        try:
            from .config_help_en import HELP_EN
            texto = HELP_EN.get(str(key), "") or HELP.get(str(key), "")
            return texto or fallback
        except Exception:
            pass
    texto = HELP.get(str(key), "")
    return texto or fallback


def coverage(keys) -> Dict[str, list]:
    """`{"covered": [...], "missing": [...]}` — usado pelo teste de cobertura."""
    cobertas, faltando = [], []
    for chave in keys:
        (cobertas if chave in HELP else faltando).append(chave)
    return {"covered": cobertas, "missing": faltando}
