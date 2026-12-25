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

from typing import Dict

# ── guardião ────────────────────────────────────────────────────────────────
_GUARDIAO = {
    "GATEKEEPER_TIMEOUT":
        "Tempo total que o guardião pode gastar decidindo uma chamada. Estourado, cai no fallback. "
        "Aumentar dá mais chance de a cadeia de backends responder; diminuir devolve o controle "
        "mais rápido, com mais decisões vindas do fallback.",
    "GATEKEEPER_AUTO_FLOOR":
        "Quanto o guardião resolve sozinho no modo autônomo. `balanced` (Autônomo) para em "
        "exfiltração e destruição fora do projeto e nega quando a análise falha; `open` (Autônomo "
        "total) resolve quase tudo menos mexer no próprio guardião e libera quando a análise se "
        "esgota. `strict` é legado e vale como `balanced`.",
    "GATEKEEPER_FALLBACK":
        "Decisão de último recurso quando nada mais decide. `ask` pergunta, `deny` bloqueia. "
        "`deny` é mais seguro e trava mais trabalho legítimo quando os backends estão fora.",
    "GATEKEEPER_FALLBACK_ENABLED":
        "Liga o backend de reserva no fim da cadeia. Ligado, uma cadeia inteira fora do ar ainda "
        "produz decisão real em vez de cair no fallback fixo.",
    "GATEKEEPER_FAILOPEN_MAX_RISK":
        "Risco máximo que pode ser auto-aprovado quando a infraestrutura falha. Acima disso, falha "
        "de backend nunca libera. Subir troca segurança por continuidade.",
    "GATEKEEPER_FAILOPEN_ALARM":
        "Quantos fail-opens acumulados disparam alarme. Não muda decisão nenhuma: muda quando você "
        "é avisado de que o guardião vem liberando por falha em vez de por análise.",
    "GATEKEEPER_DENY_AUTO":
        "Permite negar automaticamente quando existe alternativa acionável a oferecer. Desligado, "
        "esses casos viram pergunta — mais interrupção, menos bloqueio automático.",
    "GATEKEEPER_PARANOID":
        "Eleva o rigor da classificação: o que seria médio vira alto. Mais perguntas, menos "
        "auto-aprovação. Útil em máquina com dado sensível.",
    "GATEKEEPER_DEEP_INSPECTION":
        "Analisa o conteúdo de uma edição, não só o caminho do arquivo. Desligar acelera a decisão "
        "e deixa passar padrão perigoso escrito dentro do arquivo.",
    "GATEKEEPER_SMART_REVIEW":
        "Revisão extra por LLM para edições suspeitas. Ligar custa uma chamada a mais por edição "
        "suspeita e melhora a distinção entre refatoração e sabotagem.",
    "GATEKEEPER_SMART_REVIEW_TIERS":
        "Quais níveis de risco acionam o Smart Review. Incluir níveis mais baixos cobre mais casos "
        "e multiplica chamadas de LLM em edições rotineiras.",
    "GATEKEEPER_SMART_REVIEW_TIMEOUT":
        "Prazo do Smart Review. Estourado, a edição segue pelo caminho normal. Baixo demais faz a "
        "revisão extra nunca concluir e virar custo sem benefício.",
    "GATEKEEPER_SMART_REVIEW_MAX_FILES":
        "Quantos arquivos o Smart Review lê por decisão. Mais arquivos dão mais contexto e mais "
        "tokens; o teto existe para uma edição ampla não virar leitura do projeto inteiro.",
    "GATEKEEPER_SMART_REVIEW_FILE_CHARS":
        "Caracteres lidos de cada arquivo no Smart Review. Baixo demais mostra só o começo e a "
        "revisão opina sobre trecho; alto demais estoura a janela do modelo.",
    "GATEKEEPER_CONFIDENCE_MIN":
        "Confiança mínima para aceitar a decisão do LLM. Abaixo dela a resposta é descartada e o "
        "fluxo continua. Subir gera mais perguntas e menos decisão automática duvidosa.",
    "GATEKEEPER_CONFIDENCE_MIN_DENY":
        "Confiança mínima para um `deny` automático — mais alta que a de aprovar, de propósito: "
        "negar por engano custa o trabalho. Baixar aumenta bloqueio indevido.",
    "GATEKEEPER_QUICK_SCORE_HIGH":
        "Score do pre-filtro a partir do qual o risco é alto, antes de qualquer LLM. Baixar faz "
        "mais comandos serem tratados como alto risco sem custo de inferência.",
    "GATEKEEPER_THIRD_PARTY_MINIMAL":
        "Na análise de risco, envia a backends de terceiros só metadados e linhas suspeitas, não o "
        "arquivo inteiro. O autônomo e a revisão de plano ainda enviam o trecho julgado, com segredos "
        "mascarados. Desligar melhora a análise e envia mais código para fora.",
    "GATEKEEPER_CONTENT_ANALYSIS":
        "Analisa o conteúdo de scripts inline e arquivos do projeto para julgar o que o código FAZ. "
        "`off` desliga; `local` (padrão) usa só backend local; `all` usa qualquer backend, redigindo "
        "antes. `all` faz código do projeto sair da máquina.",
    "GATEKEEPER_CONTENT_TIMEOUT":
        "Prazo por chamada de análise de conteúdo. Conteúdo grande é fatiado em várias chamadas, "
        "então o custo total é este valor multiplicado pelo número de fatias.",
    "GATEKEEPER_EXTRACT_CONTEXT":
        "Linhas mostradas ao redor de um trecho de risco quando o guardião extrai a evidência. Mais "
        "linhas ajudam a entender, e aumentam o que viaja para o backend.",
    "GATEKEEPER_EXTRACT_HEAD_TAIL":
        "Linhas do início e do fim do arquivo incluídas na extração. E o que da ao modelo a noção do "
        "arquivo como um todo sem enviar o arquivo inteiro.",
    "GATEKEEPER_EDIT_TIMEOUT":
        "Prazo para decidir uma edição dentro do projeto. Separado do prazo geral porque edição de "
        "projeto é o caso mais comum e merece resposta rápida.",
    "GATEKEEPER_SUSPICIOUS_TIMEOUT":
        "Prazo para decidir uma edição classificada como suspeita. Maior que o de edição normal, "
        "porque aqui vale gastar mais tempo antes de decidir.",
    "GATEKEEPER_CACHE_TTL":
        "Validade do cache de decisões. O mesmo comando no mesmo diretório reusa a decisão por este "
        "período. Aumentar economiza inferência e demora mais a refletir mudança de configuração.",
    "GATEKEEPER_SESSION_HISTORY":
        "Quantas decisões ficam no histórico da sessão, usado como contexto. Mais histórico dá mais "
        "contexto ao backend e aumenta o prompt.",
    "GATEKEEPER_ASYNC_MAX_QUIET_S":
        "Até quando uma tarefa em segundo plano sem sinal de vida ainda impede o aviso de conclusão "
        "e a retomada automática. O Claude Code às vezes deixa na lista uma tarefa que já terminou, e "
        "sem este teto ela cala o verificador para sempre: nesta máquina uma tarefa morta calou 24 "
        "encerramentos seguidos ao longo de dois dias. Tarefa que continua escrevendo na saída nunca "
        "é descartada, por mais que demore. Aumentar tolera tarefas longas e silenciosas; diminuir "
        "recupera o aviso mais cedo.",
    "GATEKEEPER_HOOK_BUDGET":
        "Orçamento total da invocação do hook, incluindo rede e espera remota. E o teto que impede o "
        "Claude Code de matar o processo no meio — e processo morto libera a ferramenta.",
    "GATEKEEPER_LOG_ENABLED":
        "Grava o log do guardião. Desligar economiza disco e remove a única trilha para diagnosticar "
        "por que uma decisão saiu como saiu.",
    "GATEKEEPER_JSON_FORMAT":
        "Pede resposta estruturada em JSON ao backend. Desligar aceita texto livre, o que aumenta "
        "resposta ilegível e decisão descartada.",
    "GATEKEEPER_INSIDE":
        "Marcador interno: vale 1 quando o processo roda dentro do próprio guardião. E a guarda "
        "anti-recursão. Não edite.",
    "GATEKEEPER_REVIEW_CHILD":
        "Marcador interno: vale 1 no processo que a revisão de planos abre, para ele não ser tratado "
        "como uma sessão sua. Não edite.",
    "GATEKEEPER_PROJECT_CWD":
        "Diretório do projeto, gravado a cada evento. É o que permite a política por "
        "projeto ser lida do lugar certo. Não edite a mao.",
    "GATEKEEPER_SUITE_LAUNCHED_BY":
        "Como a suíte foi iniciada (python, npm). Usado em diagnóstico e telemetria. Não muda "
        "comportamento de decisão.",
}

# ── modelos / backends ──────────────────────────────────────────────────────
_BACKENDS = {
    "GATEKEEPER_BACKEND":
        "Backend primário, usado quando não ha cadeia configurada. Trocar muda quem decide, e com "
        "isso custo, latência e qualidade da análise.",
    "GATEKEEPER_BACKEND_CHAIN":
        "Cadeia ordenada de backends, separada por vírgula. A ordem é tentada de cima para baixo — "
        "ponha o mais barato e rápido primeiro. Um nome inválido derruba toda decisão para `ask`.",
    "GATEKEEPER_FALLBACK_BACKEND":
        "Backend tentado quando não existe cadeia e o primário falha. Sem isto, falha do primário "
        "vai direto ao fallback fixo.",
    "GATEKEEPER_BACKEND_DISABLED":
        "Backends desativados, separados por vírgula. Um backend aqui é pulado em qualquer "
        "decisão, mesmo que apareca na cadeia ou seja pedido explicitamente.",
    "GATEKEEPER_MODEL":
        "Modelo do Ollama local. Modelo maior decide melhor e demora mais em CPU; o pequeno responde "
        "em segundos e erra mais em comando ambíguo.",
    "GATEKEEPER_OLLAMA_URL":
        "Endereço do Ollama. Aponte para outra máquina para tirar a inferência do seu computador — a "
        "latência de rede entra no orçamento da decisão.",
    "GATEKEEPER_OLLAMA_NUM_CTX":
        "Janela de contexto do Ollama. Baixo demais faz o servidor TRUNCAR o prompt em silêncio, e a "
        "decisão sai de um prompt mutilado. Subir consome memória.",
    "GATEKEEPER_OLLAMA_NUM_PREDICT":
        "Máximo de tokens gerados. A decisão cabe em poucas dezenas; valor alto só faz o modelo "
        "gastar tempo escrevendo depois de já ter decidido.",
    "GATEKEEPER_OLLAMA_COMPACT_PROMPT":
        "Usa a versão compacta das regras no modelo local, que tem janela pequena. Medido: reduz o "
        "prompt de ~4.000 para ~970 tokens. Desligar da regras completas e arrisca truncamento.",
    "GATEKEEPER_OLLAMA_HEALTH_TTL":
        "Por quanto tempo um health check do Ollama é considerado válido. Maior evita sondar a cada "
        "decisão; menor descobre mais rápido que o servidor caiu.",
    "GATEKEEPER_OLLAMA_STREAM_READ_TIMEOUT":
        "Teto de leitura do stream do Ollama. Protege contra um modelo que começa a responder e "
        "trava no meio. Baixo demais corta resposta de modelo lento em CPU.",
    "GATEKEEPER_GEMINI_API_KEY":
        "Credencial do Gemini. Guardada no cofre, nunca transmitida e nunca editável pelo Telegram.",
    "GATEKEEPER_GEMINI_MODEL":
        "Modelo do Gemini. Trocar muda custo por chamada e qualidade — modelo `flash` é barato e "
        "rápido; o maior analisa melhor comando ambíguo.",
    "GATEKEEPER_GEMINI_URL":
        "Endpoint compatível com OpenAI do Gemini. Altere apenas para proxy ou região específica.",
    "GATEKEEPER_CEREBRAS_API_KEY":
        "Credencial da Cerebras. Guardada no cofre, nunca transmitida e nunca editável pelo Telegram.",
    "GATEKEEPER_CEREBRAS_MODEL":
        "Modelo da Cerebras. A plataforma é rápida; o modelo determina o quanto ela entende de "
        "comando de shell complexo.",
    "GATEKEEPER_CEREBRAS_URL":
        "Endpoint da Cerebras. Altere apenas para proxy.",
    "GATEKEEPER_CUSTOM_API_KEY":
        "Credencial do backend self-hosted. Guardada no cofre e nunca editável pelo Telegram.",
    "GATEKEEPER_CUSTOM_URL":
        "Endpoint do backend self-hosted, compatível com a API da OpenAI. E o caminho para usar um "
        "modelo próprio sem o código sair da sua rede.",
    "GATEKEEPER_CUSTOM_MODEL":
        "Nome do modelo no backend self-hosted, como ele mesmo o publica.",
    "GATEKEEPER_OLLAMA_MANAGE":
        "Com o Ollama na cadeia, o monitor do governor o inicia quando há sessão rodando e o para "
        "quando não ha mais (ou todas pausadas/esperando limite). Só para o que ele mesmo iniciou.",
    "GATEKEEPER_OMNIROUTE_MANAGE":
        "Com o OmniRoute na cadeia, o monitor do governor o inicia quando há sessão rodando e o "
        "para quando não ha mais. Um OmniRoute iniciado por outro programa nunca é parado.",
    "GATEKEEPER_LOCAL_SERVICE_IDLE_S":
        "Quanto tempo sem sessão rodando antes de parar Ollama/OmniRoute iniciados pela suíte. "
        "Evita derrubar e subir de novo entre uma pausa curta e outra.",
    "GATEKEEPER_OMNIROUTE_URL":
        "Endpoint do OmniRoute local (`omniroute serve`). O padrão aponta para a porta 20128 da "
        "própria máquina; o monitor do governor sobe e desce o serviço conforme as sessões.",
    "GATEKEEPER_OMNIROUTE_API_KEY":
        "Chave do OmniRoute (OMNIROUTE_API_KEY do ~/.omniroute/.env). Necessária quando o "
        "OmniRoute exige chave; sem ela as chamadas voltam 401.",
    "GATEKEEPER_OMNIROUTE_MODEL":
        "Modelo pedido ao OmniRoute. `auto` deixa o próprio OmniRoute escolher e trocar de "
        "provedor quando um falha.",
    "GATEKEEPER_OPENAI_BASE_URL":
        "Endpoint da OpenAI. Altere para proxy ou para um serviço compatível.",
    "GATEKEEPER_OPENAI_MODEL":
        "Modelo da OpenAI. Muda custo por decisão e qualidade da análise.",
    "OPENROUTER_API_KEY":
        "Credencial do OpenRouter. Guardada no cofre, nunca transmitida e nunca editável pelo Telegram.",
    "GATEKEEPER_OPENROUTER_MODEL":
        "Modelo no OpenRouter, no formato `provedor/modelo`. E a via para testar modelos diferentes "
        "sem criar conta em cada provedor.",
    "GATEKEEPER_HF_URL":
        "Endpoint de inferência do HuggingFace. Vazio desabilita este backend.",
    "GATEKEEPER_CLAUDE_MODEL":
        "Modelo da API Anthropic usado como backend. Muda custo e profundidade da análise.",
    "GATEKEEPER_CLAUDE_CLI":
        "Binário do Claude Code usado no fallback headless. Altere se ele não estiver no PATH.",
    "GATEKEEPER_CLAUDE_HEADLESS":
        "Usa `claude -p` como última tentativa de decisão real, antes do fallback fixo. E a opção "
        "mais caras da cadeia; desligar deixa a falha total cair direto no fallback.",
    "GATEKEEPER_CLAUDE_HEADLESS_MODEL":
        "Modelo do fallback headless. `haiku` é o barato; modelo maior decide melhor e custa mais "
        "num caminho que só roda quando todo o resto falhou.",
    "GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT":
        "Prazo do fallback headless. Precisa caber no que sobrou do orçamento do hook, senão a "
        "tentativa começa sem chance de terminar.",
    "GATEKEEPER_CLAUDE_HEADLESS_MIN_BUDGET":
        "Orçamento mínimo restante para valer a pena tentar o headless. Abaixo disso ele é pulado — "
        "começar uma chamada caras que vai ser cortada e gastar sem decidir.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT":
        "Teto de cada backend da cadeia. Baixar faz backend lento ser pulado e a decisão passar ao "
        "próximo; subir pode consumir o orçamento total antes de a cadeia acabar.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA":
        "Teto próprio do Ollama, que roda por último com prazo fora do orçamento da cadeia. "
        "Alto demais segura o hook esperando um modelo local que não vai responder.",
    "GATEKEEPER_PER_BACKEND_TIMEOUT_OMNIROUTE":
        "Teto próprio do OmniRoute. Ele já troca de provedor internamente; um teto curto evita "
        "esperar o roteador inteiro quando todos os provedores dele estão lentos.",
    "GATEKEEPER_CHAIN_MIN_ATTEMPT":
        "Tempo mínimo restante para valer tentar mais um backend. Evita iniciar uma chamada que vai "
        "morrer no prazo — tentativa cortada custa e não decide.",
    "GATEKEEPER_CB_THRESHOLD":
        "Falhas consecutivas que abrem o circuito de um backend. Baixar isola um backend instável "
        "mais rápido; subir insiste mais nele antes de desistir.",
    "GATEKEEPER_CB_RESET":
        "Quanto tempo um backend fica de fora depois de o circuito abrir. Maior protege o orçamento "
        "das decisões seguintes; menor volta a tentar antes.",
    "GATEKEEPER_CB_PERMANENT_COOLDOWN":
        "Cooldown para erro permanente, como cota estourada ou credencial inválida. Longo de "
        "propósito: reintentar credencial errada gasta prazo para chegar ao mesmo lugar.",
}

# ── rede ────────────────────────────────────────────────────────────────────
_HTTP = {
    "GATEKEEPER_USE_HTTPX":
        "Usa `httpx` quando disponível, que suporta HTTP/2 e pool de conexões. Desligar volta ao "
        "cliente da biblioteca padrão — funciona, com mais latência por chamada.",
    "GATEKEEPER_HTTP_STREAMING":
        "Consome a resposta em stream em vez de esperar o corpo inteiro. Desligar simplifica o "
        "diagnóstico e aumenta o tempo até a primeira palavra da decisão.",
    "GATEKEEPER_HTTP_MAX_RETRIES":
        "Tentativas extras por requisição. Mais tentativas contornam instabilidade e consomem o "
        "orçamento da decisão; o circuito ainda vale por cima disto.",
    "GATEKEEPER_HTTP_CONNECT_TIMEOUT":
        "Teto para abrir a conexão. Baixo descarta backend inalcançável depressa; alto demais gasta "
        "o prazo esperando servidor que não vai responder.",
    "GATEKEEPER_HTTP_READ_TIMEOUT":
        "Teto para ler a resposta. E o que precisa ser generoso com modelo local em CPU, que demora "
        "para gerar.",
    "GATEKEEPER_HTTP_WRITE_TIMEOUT":
        "Teto para enviar a requisição. Só importa com prompt grande em rede lenta.",
    "GATEKEEPER_HTTP_POOL_TIMEOUT":
        "Teto de espera por uma conexão livre do pool. Estourar aqui indica chamadas concorrentes "
        "acima do que o pool suporta.",
    "GATEKEEPER_CONNECT_TIMEOUT":
        "Teto de conexão do caminho sem `httpx`. Vale quando `GATEKEEPER_USE_HTTPX` está desligado "
        "ou a biblioteca não está instalada.",
    "GATEKEEPER_HTTP_BACKOFF_BASE":
        "Base da espera entre tentativas, que cresce a cada falha. Maior alivia o serviço do outro "
        "lado e consome mais do prazo da decisão.",
    "GATEKEEPER_HTTP_BACKOFF_JITTER":
        "Aleatoriedade somada ao backoff. Existe para várias sessões não reintentarem no mesmo "
        "instante e derrubarem o backend juntas.",
}

# ── limites de uso ──────────────────────────────────────────────────────────
_GOVERNOR = {
    "GOVERNOR_ENABLED":
        "Ligado, a suíte pausa as sessões antes de o limite de uso estourar e retoma no reset. "
        "Desligado, nada pausa por uso e o Claude Code pode parar no meio de uma tarefa; a pausa que "
        "você faz por sessão, o Telegram e a Mini App continuam funcionando. Vale na hora.",
    "GOVERNOR_MONITORING_INTERVAL_MS":
        "Intervalo entre leituras de uso. Menor detecta a aproximação do limite mais cedo e consulta "
        "mais; o daemon precisa reiniciar para o novo valor valer.",
    "GOVERNOR_SAFETY_MARGIN_MS":
        "Piso da margem de segurança antes do limite. E o que transforma 'vai estourar' em pausa "
        "antes do estouro. Maior pausa mais cedo e desperdiça capacidade.",
    "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE":
        "Teto geral de uso para janelas sem teto próprio. Chegar nele pausa a execução. Subir usa "
        "mais da cota e reduz a folga para o consumo em voo.",
    "GOVERNOR_MAX_USAGE_FIVE_HOUR":
        "Teto da janela de 5 horas — a que produz o 'session limit'. E o limite que mais aparece no "
        "dia a dia; mais baixo pausa antes e protege a sessão.",
    "GOVERNOR_MAX_USAGE_SEVEN_DAY":
        "Teto da janela semanal, que custa DIAS para resetar. Deixe conservador: estourar aqui para "
        "o trabalho por muito mais tempo que a janela de 5h.",
    "GOVERNOR_USAGE_HYSTERESIS":
        "Quanto o uso precisa cair abaixo do teto para retomar. Existe para não ficar pausando e "
        "retomando em volta do limite. Maior espera mais para voltar.",
    "GOVERNOR_RESUME_HORIZON_FACTOR":
        "Múltiplo da margem exigido para soltar uma pausa PREDITIVA. Maior exige folga mais clara "
        "antes de voltar; menor retoma mais cedo e arrisca pausar de novo.",
    "GOVERNOR_PAUSE_MIN_DWELL_MS":
        "Tempo mínimo que uma pausa segura, mesmo que o uso caia — exceto em reset confirmado. Evita "
        "que uma leitura oscilante libere a pausa no instante seguinte.",
    "GOVERNOR_RESET_MIN_ADVANCE_MS":
        "Quanto `resets_at` precisa avançar para contar como reset de verdade. Abaixo disso a "
        "mudança é tratada como ruído da API, não como janela nova.",
    "GOVERNOR_RESET_MIN_UTILIZATION_DROP":
        "Queda de uso que caracteriza um reset. Junto com o avanço do horário, é o que distingue "
        "reset real de flutuação de leitura.",
    "GOVERNOR_BURN_RATE_WINDOW_MS":
        "Janela deslizante da tendência de consumo. Curta reage rápido a rajada; longa e mais estável "
        "e demora a perceber aceleração.",
    "GOVERNOR_MINIMUM_SAMPLES_FOR_PREDICTION":
        "Amostras mínimas antes de projetar consumo. Poucas amostras produzem previsão nervosa; "
        "muitas atrasam a primeira previsão útil.",
    "GOVERNOR_MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST":
        "Piso do custo estimado de cada chamada em voo. E o que impede a conta de ignorar trabalho "
        "que já saiu e ainda não apareceu na métrica.",
    "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME":
        "Capacidade livre considerada suficiente para retomar. Maior exige folga confortável e "
        "mantém a pausa por mais tempo.",
    "GOVERNOR_HEARTBEAT_INTERVAL_MS":
        "Intervalo do aviso de 'ainda pausado'. Menor lembra mais; maior evita encher o Telegram "
        "durante uma pausa longa.",
    "GOVERNOR_HOOK_WAIT_TIMEOUT_MS":
        "Quanto a barreira espera antes de desistir e liberar a chamada. Este e o teto que decide "
        "entre 'esperar o reset' e 'liberar por tempo'.",
    "GOVERNOR_RESET_CHECK_INTERVAL_MS":
        "Frequência com que a barreira reconsulta o estado enquanto espera. Menor retoma mais rápido "
        "depois do reset e lê o disco mais vezes.",
    "GOVERNOR_INFLIGHT_TTL_MS":
        "Validade de um marcador de chamada em voo. E a limpeza para processo morto não deixar "
        "marcador eterno inflando a estimativa de consumo.",
    "GOVERNOR_METRICS_CACHE_TTL_MS":
        "Validade do cache da leitura de uso. Maior reduz consultas a API; menor toma decisão com "
        "número mais fresco.",
    "GOVERNOR_METRICS_HTTP_TIMEOUT_MS":
        "Teto da sonda de uso. Estourar repetidamente conta como métrica indisponível.",
    "GOVERNOR_METRICS_FAILOPEN_AFTER_MS":
        "Tempo sem métricas após o qual uma pausa é liberada. Sem isto, API de uso fora do ar "
        "manteria a suíte pausada indefinidamente. Menor libera mais rápido, com menos proteção.",
    "GOVERNOR_STATE_FILE_PATH":
        "Arquivo onde o estado do governor é gravado. Mover exige que a barreira e o daemon "
        "concordem no caminho, senão um pausa e o outro não ve.",
    "GOVERNOR_CHECKPOINT_PATH":
        "Checkpoint da sessão pausada. E o que permite dizer o que foi interrompido depois de uma "
        "pausa longa.",
    "GOVERNOR_LOCK_FILE_PATH":
        "Lock de instância única do daemon. Impede dois monitores concorrendo pela mesma leitura.",
    "GOVERNOR_LOG_FILE_PATH":
        "Log do governor. E onde ficam as decisões de pausa e retomada com o motivo de cada uma.",
    "GOVERNOR_INFLIGHT_DIR_PATH":
        "Diretório dos marcadores de chamada em voo, usados para estimar consumo ainda não medido.",
    "GOVERNOR_RECOVERY_DIR_PATH":
        "Diretório do journal de recuperação. Cada chamada retida pela barreira ganha um registro "
        "aqui, e é por ele que a sessão interrompida pode ser retomada.",
}

# ── notificações, remoto, interface ─────────────────────────────────────────
_OUTROS = {
    "GATEKEEPER_NOTIFY_PAUSE":
        "Avisa no Telegram quando o governor pausa. Desligar deixa a pausa silenciosa — o trabalho "
        "para e você descobre depois.",
    "GATEKEEPER_NOTIFY_RESUME":
        "Avisa quando a execução é retomada. E o par do aviso de pausa: sem ele, você sabe que parou "
        "e não sabe que voltou.",
    "GATEKEEPER_NOTIFY_RECOVERY":
        "Avisa quando uma sessão interrompida pode ser retomada. Desligar não perde o registro de "
        "recuperação, só o lembrete.",
    "GATEKEEPER_NOTIFY_HEARTBEAT":
        "Avisa periodicamente que a pausa continua ativa. Desligar reduz mensagem durante pausa "
        "longa e remove o sinal de que ela não foi esquecida.",
    "GATEKEEPER_LIVE":
        "Espelho do terminal no Telegram: cada sessão mantém UMA mensagem com o texto "
        "mais recente (tool calls colapsados), editada in-place e criada em silêncio "
        "(sem som/vibração). Também liga/desliga pelo chat com `gk live on|off`. "
        "ESCOPO GLOBAL: ligado, TODO projeto/sessao deste usuário emite para o mesmo "
        "chat — inclusive projetos sensíveis abertos em paralelo.",
    "GATEKEEPER_LIVE_THROTTLE":
        "Intervalo mínimo entre edições da mensagem live de uma mesma sessão. Menor = "
        "espelho mais fresco e mais chamadas a Bot API; o rate do Telegram é "
        "compartilhado com as permissões remotas.",
    "GATEKEEPER_SUITE_DISABLED":
        "Interruptor mestre da suíte: com true, TODOS os hooks (guardião, governor, "
        "gates de plano, verificador) devolvem passthrough imediato — nada é analisado, "
        "nada é bloqueado. Só editável pelo CLI local (suite_cli disable/enable); nunca "
        "pelo Telegram, para o canal protegido não poder desligar o protetor.",
    "GATEKEEPER_NOTIFY_QUIET_START":
        "Hora (0-23) em que começa o horário de silêncio. Dentro dele, o que espera resposta sua "
        "(permissão, pergunta, plano) chega sem som, e os demais avisos e sugestões ficam guardados "
        "para um resumo na hora de fim. Vazio desliga.",
    "GATEKEEPER_NOTIFY_QUIET_END":
        "Hora (0-23) em que termina o horário de silêncio e chega o resumo do que ficou guardado. "
        "Igual à hora de início, o silêncio vale o dia todo: tudo chega na hora, sem som. "
        "Vazio desliga.",
    "GATEKEEPER_CONTENT_CHUNKING":
        "Conteúdo maior que o orçamento do backend é analisado em partes (chunk semântico "
        "com overlap + pior parte manda) em vez de devolver 'análise inconclusiva' sem "
        "nenhuma chamada. Desligar restaura o teto antigo de 6 fatias.",
    "GATEKEEPER_CONTENT_CHUNK_BUDGET":
        "Orçamento de tokens por parte na análise de conteúdo grande, para o backend "
        "local (backends remotos usam 4x). Maior = menos chamadas e mais contexto por "
        "parte; menor = mais chamadas dentro do mesmo teto de tempo.",
    "GATEKEEPER_CONTENT_OVERLAP_LINES":
        "Quantas linhas do fim de uma parte se repetem no começo da seguinte. E o que "
        "garante que um heredoc ou string atravessando a fronteira apareca inteiro em "
        "pelo menos uma janela de leitura.",
    "GATEKEEPER_NOTIFY_PLAN_READY":
        "Avisa no Telegram quando um plano fica pronto aguardando aprovação no terminal "
        "(ExitPlanMode). Desligar deixa o plano parado em silêncio — você só descobre "
        "voltando ao terminal. Skill que apenas escreve o arquivo de plano não emite o "
        "evento: use /plan para garantir o aviso.",
    "GATEKEEPER_QUESTION_CONTEXT_CHARS":
        "Quantos caracteres do texto que PRECEDE uma pergunta de múltipla escolha vão "
        "junto dela ao Telegram (citação expansível). 0 desliga; a pergunta e as opções "
        "nunca são cortadas por causa do contexto.",
    "GATEKEEPER_NOTIFY_COMPLETION":
        "Avisa quando o verificador confirma que o trabalho terminou. Preferência própria, separada "
        "do aviso de recuperação: desligar 'sessão pode ser retomada' não deveria calar a conclusão.",
    "GATEKEEPER_REMOTE":
        "Canal de aprovação remota. Com `telegram`, as decisões vão para o seu celular; vazio deixa "
        "tudo no terminal.",
    "GATEKEEPER_REMOTE_CHAT_ID":
        "Único chat autorizado a decidir. Alterar aqui trancaria você fora do canal, por isso a "
        "edição remota é bloqueada.",
    "GATEKEEPER_REMOTE_TOKEN":
        "Token do bot. Guardado no cofre, nunca transmitido e nunca editável pelo Telegram.",
    "GATEKEEPER_REMOTE_TIMEOUT":
        "Quanto esperar a sua resposta antes de devolver a decisão ao terminal. Maior dá mais tempo "
        "para você responder e prende a ferramenta esperando. Vale para permissão, pergunta e "
        "elicitação, nos dois modos.",
    "GATEKEEPER_DUAL_SURFACE":
        "Abre a pergunta, a permissão ou o plano no terminal na hora e manda a mesma pergunta ao "
        "Telegram e à Mini App. Vale a primeira resposta, e os outros lugares fecham sozinhos. Não há "
        "prazo na prática (até 96 horas). Precisa do modo híbrido e vale para sessões abertas depois "
        "da mudança. Desligado, a suíte espera primeiro o celular e só depois abre o terminal.",
    "GATEKEEPER_CLOSE_ON_LOCAL":
        "Só no modo legado (o híbrido já faz isso por padrão): quando você decide no terminal e a "
        "ferramenta roda, a mensagem que ficou no Telegram é encerrada na hora, em vez de esperar "
        "o prazo expirar com botões que já não destravam nada. Desligado por padrão para o legado "
        "continuar exatamente como sempre foi.",
    "GATEKEEPER_REMOTE_MODE":
        "Fluxo da permissão remota. `legacy` é o comportamento de sempre: a suíte envia os botões e "
        "fica esperando a sua resposta antes de liberar o terminal. `hybrid` tem um só "
        "leitor do Telegram para todas as sessões, então pedidos simultâneos não se atrapalham. Para "
        "responder no terminal e no celular ao mesmo tempo, ligue também `GATEKEEPER_DUAL_SURFACE`; "
        "exige broker, channel e uma versão recente do Claude Code, e ainda é experimental. A troca "
        "vale a partir da próxima chamada de ferramenta; um processo já em curso mantém o modo com "
        "que começou, para não trocar de canal no meio de uma operação. Trocar não apaga a "
        "configuração do outro modo.",
    "GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION":
        "Versão mínima do Claude Code aceita pelo preflight do híbrido. Abaixo dela a semântica de "
        "decisão interrompida é diferente e o diálogo perdedor não fecha direito. Baixar este valor "
        "não conserta o problema, só esconde o aviso.",
    "GATEKEEPER_HYBRID_BROKER_START_TIMEOUT":
        "Quanto esperar o broker subir antes de declarar o híbrido degradado. Maior tolera máquina "
        "lenta e atrasa o primeiro pedido; menor devolve o controle ao terminal mais cedo.",
    "GATEKEEPER_HYBRID_CONTEXT_TTL":
        "Por quanto tempo o contexto que o hook registrou continua elegível para ser ligado a um "
        "pedido do relay. Curto demais faz a permissão chegar sem o motivo do guardião; longo "
        "demais aumenta a chance de ligar o contexto de outra ferramenta.",
    "GATEKEEPER_HYBRID_UPDATE_RETENTION":
        "Por quanto tempo o broker guarda um update do Telegram para os consumidores que ainda não o "
        "leram. Curto demais faz um fluxo lento perder o próprio callback; longo demais só ocupa "
        "memória, porque o Telegram já descarta em 24h.",
    "GATEKEEPER_HYBRID_DEGRADED_POLICY":
        "O que fazer quando o híbrido está ativo e o broker não responde. `local` registra o aviso e "
        "deixa a decisão com o terminal; `abort` falha alto. Não existe cair para o legado: isso "
        "começaria a pescar o Telegram enquanto o broker ainda pode deter o token, e os dois "
        "brigariam por 409. Aprovar nunca é opção.",
    "GATEKEEPER_UI_LANGUAGE":
        "Idioma da interface: a tela de configuração, os pedidos de permissão, os avisos do governor "
        "e o relatório de status. Vale imediatamente.",
    "GATEKEEPER_MINIAPP_ENABLED":
        "Liga a Mini App do Telegram como SEGUNDA forma de usar a suíte. Não remove nada do chat: "
        "os botões, comandos e mensagens continuam iguais, e a Mini App só acrescenta um botão "
        "'Abrir na Mini App' onde a superfície preferida for miniapp. Sem GATEKEEPER_MINIAPP_STATIC_URL "
        "gravada, ligar aqui não muda nada. Exige reiniciar o daemon do governor.",
    "GATEKEEPER_MINIAPP_STATIC_URL":
        "Endereço HTTPS da página da Mini App (hospedagem estática). E o destino de todo botão "
        "web_app; por isso só pode ser gravada pelo CLI local — trocar pelo celular seria o vetor "
        "mais barato de phishing. Vazia, a Mini App fica desligada mesmo com o interruptor ligado.",
    "GATEKEEPER_MINIAPP_SURFACE":
        "Preferência global de superfície. `chat` é o de hoje; `miniapp` acrescenta o botão web_app "
        "nas mensagens dos fluxos habilitados; `auto` usa miniapp só enquanto a API da Mini App está "
        "batendo (heartbeat de até 90s) e cai para chat sozinho quando o túnel morre. Nenhum valor "
        "tira botão do chat.",
    "GATEKEEPER_MINIAPP_FLOW_NOTIFY":
        "Superfície das notificações do governor (pausa, retomada, heartbeat, conclusão) e do aviso "
        "de plano pronto. `inherit` segue GATEKEEPER_MINIAPP_SURFACE; os outros valores sobrepõem "
        "só para este fluxo. O texto da notificação não muda; muda se ha um botão web_app abaixo.",
    "GATEKEEPER_MINIAPP_FLOW_STATUS":
        "Superfície do /status. Com miniapp, a resposta do chat ganha um botão para abrir a tela "
        "de status na Mini App; o texto do chat continua completo. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_CONFIG":
        "Superfície do /config. Com miniapp, a tela paginada do chat continua e ganha um botão "
        "'Abrir no app'; a Mini App mostra as mesmas chaves editáveis. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_PLAN":
        "Superfície do plano: leitura integral (o chat corta em 3000 caracteres) e, a partir da "
        "Fase 6 do arco, decisão. Os botões Executar/Modificar do chat continuam; quem responder "
        "primeiro vence. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_QUESTION":
        "Superfície do formulário de pergunta (AskUserQuestion). Com miniapp, a primeira pergunta "
        "ganha um botão para abrir o formulário completo; responder pelo chat continua possível. "
        "`inherit` segue a global.",
    "GATEKEEPER_MINIAPP_FLOW_PERMISSION":
        "Superfície do pedido de permissão remota. Com miniapp, a mensagem ganha um botão para ver "
        "detalhes e decidir no app; Allow/Deny/Local do chat continuam e a primeira decisão vence. "
        "Timeout continua caindo no terminal, nunca em negar. `inherit` segue a global.",
    "GATEKEEPER_MINIAPP_API_PORT":
        "Porta em 127.0.0.1 onde a API da Mini App escuta. Fixa porque o cliente de túnel precisa "
        "de um destino estável. Mudar exige reiniciar o daemon do governor e reconfigurar o túnel.",
    "GATEKEEPER_MINIAPP_API_URL":
        "Endereço público da API quando o túnel tem hostname estável (cloudflared named tunnel). "
        "Vazia, o daemon usa a URL que o cliente de túnel anunciar — que muda a cada subida em "
        "quick tunnel e mata botões de mensagens antigas.",
    "GATEKEEPER_MINIAPP_TUNNEL":
        "Qual cliente de túnel o daemon do governor sobe junto com a API. `none` significa que você "
        "gerencia o túnel por fora (ou usa named tunnel como serviço). Reinício do daemon.",
    "GATEKEEPER_MINIAPP_INITDATA_MAX_AGE":
        "Por quanto tempo um initData assinado pelo Telegram continua aceito. Curto obriga a reabrir "
        "o app com mais frequência; longo alarga a janela de replay de um initData vazado. Só CLI.",
    "GATEKEEPER_MINIAPP_SPAWN":
        "Liga o botão + da Mini App, que abre uma janela do Windows Terminal com uma sessão nova do "
        "Claude Code executando o pedido digitado. E execução de comando a partir do celular, por "
        "isso só muda pela CLI. A sessão nova nasce em modo manual.",
    "GATEKEEPER_MINIAPP_SPAWN_DIRS":
        "Pastas, separadas por ponto e vírgula, que o botão + aceita além das pastas de sessões que "
        "já estiveram abertas nesta máquina. Pasta fora da lista é recusada. Só CLI.",
    "GATEKEEPER_MINIAPP_HIDE_CWD":
        "Sessões cuja pasta contém um destes trechos (separados por ponto e vírgula) ficam fora da "
        "Mini App. O padrão esconde as sessões de observação do claude-mem.",
    "GATEKEEPER_MINIAPP_POLL_CAP_S":
        "Enquanto existe um card da Mini App aguardando resposta, o laco do hook consulta o Telegram "
        "neste intervalo (em vez de ~25s) para honrar a decisão vinda do app mais rápido. Menor = "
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
