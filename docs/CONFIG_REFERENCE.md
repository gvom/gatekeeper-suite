# Referência de configuração

Arquivo gerado por `scripts/gen_config_reference.py`; não edite à mão. Para escolher por objetivo, leia o [Manual](MANUAL.md).

São 162 chaves. **Essencial**: as que valem a pena conhecer. **Crítica**: muda a segurança ou o canal de aprovação, e pede confirmação.

## Interface

### `GATEKEEPER_UI_LANGUAGE`

Idioma da interface: a tela de configuração, os pedidos de permissão, os avisos do governor e o relatório de status. Vale imediatamente.

- **Padrão:** `en`
- **Valores:** `pt`, `en`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial

### `GATEKEEPER_SUITE_DISABLED`

Interruptor mestre da suíte: com true, TODOS os hooks (guardião, governor, gates de plano, verificador) devolvem passthrough imediato — nada é analisado, nada é bloqueado. Só editável pelo CLI local (suite_cli disable/enable); nunca pelo Telegram, para o canal protegido não poder desligar o protetor.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

## Guardião (decisões)

### `GATEKEEPER_AUTO_FLOOR`

Quanto o guardião resolve sozinho no modo autônomo. `balanced` (Autônomo) para em exfiltração e destruição fora do projeto e nega quando a análise falha; `open` (Autônomo total) resolve quase tudo menos mexer no próprio guardião e libera quando a análise se esgota. `strict` é legado e vale como `balanced`.

- **Padrão:** `balanced`
- **Valores:** `balanced`, `open`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial, crítica

### `GATEKEEPER_CONTENT_ANALYSIS`

Analisa o conteúdo de scripts inline e arquivos do projeto para julgar o que o código FAZ. `off` desliga; `local` (padrão) usa só backend local; `all` usa qualquer backend, redigindo antes. `all` faz código do projeto sair da máquina.

- **Padrão:** `local`
- **Valores:** `off`, `local`, `all`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** essencial, crítica

### `GATEKEEPER_FAILOPEN_MAX_RISK`

Risco máximo que pode ser auto-aprovado quando a infraestrutura falha. Acima disso, falha de backend nunca libera. Subir troca segurança por continuidade.

- **Padrão:** `medium`
- **Valores:** `off`, `zero`, `low`, `medium`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** essencial, crítica

### `GATEKEEPER_SMART_REVIEW`

Revisão extra por LLM para edições suspeitas. Ligar custa uma chamada a mais por edição suspeita e melhora a distinção entre refatoração e sabotagem.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial

### `GATEKEEPER_ASYNC_MAX_QUIET_S`

Até quando uma tarefa em segundo plano sem sinal de vida ainda impede o aviso de conclusão e a retomada automática. O Claude Code às vezes deixa na lista uma tarefa que já terminou, e sem este teto ela cala o verificador para sempre: nesta máquina uma tarefa morta calou 24 encerramentos seguidos ao longo de dois dias. Tarefa que continua escrevendo na saída nunca é descartada, por mais que demore. Aumentar tolera tarefas longas e silenciosas; diminuir recupera o aviso mais cedo.

- **Padrão:** `1800`
- **Valores:** segundos, de 120 a 86400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CACHE_TTL`

Validade do cache de decisões. O mesmo comando no mesmo diretório reusa a decisão por este período. Aumentar economiza inferência e demora mais a refletir mudança de configuração.

- **Padrão:** `3600`
- **Valores:** segundos, de 0 a 86400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CONFIDENCE_MIN`

Confiança mínima para aceitar a decisão do LLM. Abaixo dela a resposta é descartada e o fluxo continua. Subir gera mais perguntas e menos decisão automática duvidosa.

- **Padrão:** `0.5`
- **Valores:** número, de 0 a 1
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CONFIDENCE_MIN_DENY`

Confiança mínima para um `deny` automático — mais alta que a de aprovar, de propósito: negar por engano custa o trabalho. Baixar aumenta bloqueio indevido.

- **Padrão:** `0.85`
- **Valores:** número, de 0 a 1
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_CONTENT_CHUNKING`

Conteúdo maior que o orçamento do backend é analisado em partes (chunk semântico com overlap + pior parte manda) em vez de devolver 'análise inconclusiva' sem nenhuma chamada. Desligar restaura o teto antigo de 6 fatias.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CONTENT_CHUNK_BUDGET`

Orçamento de tokens por parte na análise de conteúdo grande, para o backend local (backends remotos usam 4x). Maior = menos chamadas e mais contexto por parte; menor = mais chamadas dentro do mesmo teto de tempo.

- **Padrão:** `2500`
- **Valores:** número inteiro, de 500 a 20000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CONTENT_OVERLAP_LINES`

Quantas linhas do fim de uma parte se repetem no começo da seguinte. E o que garante que um heredoc ou string atravessando a fronteira apareca inteiro em pelo menos uma janela de leitura.

- **Padrão:** `10`
- **Valores:** número inteiro, de 0 a 50
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CONTENT_TIMEOUT`

Prazo por chamada de análise de conteúdo. Conteúdo grande é fatiado em várias chamadas, então o custo total é este valor multiplicado pelo número de fatias.

- **Padrão:** `180`
- **Valores:** segundos, de 30 a 600
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_DEEP_INSPECTION`

Analisa o conteúdo de uma edição, não só o caminho do arquivo. Desligar acelera a decisão e deixa passar padrão perigoso escrito dentro do arquivo.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_DENY_AUTO`

Permite negar automaticamente quando existe alternativa acionável a oferecer. Desligado, esses casos viram pergunta — mais interrupção, menos bloqueio automático.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_EDIT_TIMEOUT`

Prazo para decidir uma edição dentro do projeto. Separado do prazo geral porque edição de projeto é o caso mais comum e merece resposta rápida.

- **Padrão:** `180`
- **Valores:** segundos, de 10 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_EXTRACT_CONTEXT`

Linhas mostradas ao redor de um trecho de risco quando o guardião extrai a evidência. Mais linhas ajudam a entender, e aumentam o que viaja para o backend.

- **Padrão:** `3`
- **Valores:** número inteiro, de 0 a 50
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_EXTRACT_HEAD_TAIL`

Linhas do início e do fim do arquivo incluídas na extração. E o que da ao modelo a noção do arquivo como um todo sem enviar o arquivo inteiro.

- **Padrão:** `40`
- **Valores:** número inteiro, de 0 a 500
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_FAILOPEN_ALARM`

Quantos fail-opens acumulados disparam alarme. Não muda decisão nenhuma: muda quando você é avisado de que o guardião vem liberando por falha em vez de por análise.

- **Padrão:** `20`
- **Valores:** número inteiro, de 1 a 1000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_FALLBACK`

Decisão de último recurso quando nada mais decide. `ask` pergunta, `deny` bloqueia. `deny` é mais seguro e trava mais trabalho legítimo quando os backends estão fora.

- **Padrão:** `ask`
- **Valores:** `ask`, `deny`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_HOOK_BUDGET`

Orçamento total da invocação do hook, incluindo rede e espera remota. E o teto que impede o Claude Code de matar o processo no meio — e processo morto libera a ferramenta.

- **Padrão:** `380`
- **Valores:** segundos, de 30 a 420
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_INSIDE`

Marcador interno: vale 1 quando o processo roda dentro do próprio guardião. E a guarda anti-recursão. Não edite.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_JSON_FORMAT`

Pede resposta estruturada em JSON ao backend. Desligar aceita texto livre, o que aumenta resposta ilegível e decisão descartada.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_LOG_ENABLED`

Grava o log do guardião. Desligar economiza disco e remove a única trilha para diagnosticar por que uma decisão saiu como saiu.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_PARANOID`

Eleva o rigor da classificação: o que seria médio vira alto. Mais perguntas, menos auto-aprovação. Útil em máquina com dado sensível.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_PROJECT_CWD`

Diretório do projeto, injetado a cada evento pelo hardener. E o que permite a política por projeto ser lida do lugar certo. Não edite a mao.

- **Padrão:** (vazio)
- **Valores:** caminho
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_QUICK_SCORE_HIGH`

Score do pre-filtro a partir do qual o risco é alto, antes de qualquer LLM. Baixar faz mais comandos serem tratados como alto risco sem custo de inferência.

- **Padrão:** `100`
- **Valores:** número inteiro, de 1 a 1000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_REVIEW_CHILD`

Marcador interno: vale 1 no processo que a revisão de planos abre, para ele não ser tratado como uma sessão sua. Não edite.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_SESSION_HISTORY`

Quantas decisões ficam no histórico da sessão, usado como contexto. Mais histórico dá mais contexto ao backend e aumenta o prompt.

- **Padrão:** `20`
- **Valores:** número inteiro, de 0 a 500
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_SMART_REVIEW_FILE_CHARS`

Caracteres lidos de cada arquivo no Smart Review. Baixo demais mostra só o começo e a revisão opina sobre trecho; alto demais estoura a janela do modelo.

- **Padrão:** `800`
- **Valores:** número inteiro, de 100 a 20000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_SMART_REVIEW_MAX_FILES`

Quantos arquivos o Smart Review lê por decisão. Mais arquivos dão mais contexto e mais tokens; o teto existe para uma edição ampla não virar leitura do projeto inteiro.

- **Padrão:** `3`
- **Valores:** número inteiro, de 1 a 20
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_SMART_REVIEW_TIERS`

Quais níveis de risco acionam o Smart Review. Incluir níveis mais baixos cobre mais casos e multiplica chamadas de LLM em edições rotineiras.

- **Padrão:** `suspicious`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_SMART_REVIEW_TIMEOUT`

Prazo do Smart Review. Estourado, a edição segue pelo caminho normal. Baixo demais faz a revisão extra nunca concluir e virar custo sem benefício.

- **Padrão:** `180`
- **Valores:** segundos, de 10 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_SUITE_LAUNCHED_BY`

Como a suíte foi iniciada (python, npm). Usado em diagnóstico e telemetria. Não muda comportamento de decisão.

- **Padrão:** `python`
- **Valores:** `python`, `npm`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_SUSPICIOUS_TIMEOUT`

Prazo para decidir uma edição classificada como suspeita. Maior que o de edição normal, porque aqui vale gastar mais tempo antes de decidir.

- **Padrão:** `180`
- **Valores:** segundos, de 10 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_THIRD_PARTY_MINIMAL`

Envia apenas metadados a backends de terceiros, nunca corpo de código. Desligar melhora a análise e faz o seu código sair da máquina. Mude com consciência.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_TIMEOUT`

Tempo total que o guardião pode gastar decidindo uma chamada. Estourado, cai no fallback. Aumentar dá mais chance de a cadeia de backends responder; diminuir devolve o controle mais rápido, com mais decisões vindas do fallback.

- **Padrão:** `180`
- **Valores:** segundos, de 30 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_FALLBACK_ENABLED`

**Obsoleta:** use `GATEKEEPER_BACKEND_CHAIN`.

Liga o backend de reserva no fim da cadeia. Ligado, uma cadeia inteira fora do ar ainda produz decisão real em vez de cair no fallback fixo.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

## Modelos e provedores

### `GATEKEEPER_BACKEND_CHAIN`

Cadeia ordenada de backends, separada por vírgula. A ordem é tentada de cima para baixo — ponha o mais barato e rápido primeiro. Um nome inválido derruba toda decisão para `ask`.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial, crítica

### `GATEKEEPER_MODEL`

Modelo do Ollama local. Modelo maior decide melhor e demora mais em CPU; o pequeno responde em segundos e erra mais em comando ambíguo.

- **Padrão:** `qwen2.5`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial

### `GATEKEEPER_BACKEND_DISABLED`

Backends desativados, separados por vírgula. Um backend aqui é pulado em qualquer decisão, mesmo que apareca na cadeia ou seja pedido explicitamente.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_CB_PERMANENT_COOLDOWN`

Cooldown para erro permanente, como cota estourada ou credencial inválida. Longo de propósito: reintentar credencial errada gasta prazo para chegar ao mesmo lugar.

- **Padrão:** `1800`
- **Valores:** segundos, de 60 a 86400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CB_RESET`

Quanto tempo um backend fica de fora depois de o circuito abrir. Maior protege o orçamento das decisões seguintes; menor volta a tentar antes.

- **Padrão:** `60`
- **Valores:** segundos, de 5 a 3600
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CB_THRESHOLD`

Falhas consecutivas que abrem o circuito de um backend. Baixar isola um backend instável mais rápido; subir insiste mais nele antes de desistir.

- **Padrão:** `3`
- **Valores:** número inteiro, de 1 a 20
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CEREBRAS_API_KEY`

Credencial da Cerebras. Guardada no cofre, nunca transmitida e nunca editável pelo Telegram.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`); guardada no cofre de segredos
- **Vale:** na hora

### `GATEKEEPER_CEREBRAS_MODEL`

Modelo da Cerebras. A plataforma é rápida; o modelo determina o quanto ela entende de comando de shell complexo.

- **Padrão:** `gpt-oss-120b`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CEREBRAS_URL`

Endpoint da Cerebras. Altere apenas para proxy.

- **Padrão:** `https://api.cerebras.ai/v1`
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_CHAIN_MIN_ATTEMPT`

Tempo mínimo restante para valer tentar mais um backend. Evita iniciar uma chamada que vai morrer no prazo — tentativa cortada custa e não decide.

- **Padrão:** `8`
- **Valores:** segundos, de 1 a 120
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CLAUDE_CLI`

Binário do Claude Code usado no fallback headless. Altere se ele não estiver no PATH.

- **Padrão:** `claude`
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_CLAUDE_HEADLESS`

Usa `claude -p` como última tentativa de decisão real, antes do fallback fixo. E a opção mais caras da cadeia; desligar deixa a falha total cair direto no fallback.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CLAUDE_HEADLESS_MIN_BUDGET`

Orçamento mínimo restante para valer a pena tentar o headless. Abaixo disso ele é pulado — começar uma chamada caras que vai ser cortada e gastar sem decidir.

- **Padrão:** `45`
- **Valores:** segundos, de 30 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CLAUDE_HEADLESS_MODEL`

Modelo do fallback headless. `haiku` é o barato; modelo maior decide melhor e custa mais num caminho que só roda quando todo o resto falhou.

- **Padrão:** `haiku`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT`

Prazo do fallback headless. Precisa caber no que sobrou do orçamento do hook, senão a tentativa começa sem chance de terminar.

- **Padrão:** `60`
- **Valores:** segundos, de 30 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CLAUDE_MODEL`

Modelo da API Anthropic usado como backend. Muda custo e profundidade da análise.

- **Padrão:** `claude-haiku-4-5-20251001`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CUSTOM_API_KEY`

Credencial do backend self-hosted. Guardada no cofre e nunca editável pelo Telegram.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`); guardada no cofre de segredos
- **Vale:** na hora

### `GATEKEEPER_CUSTOM_MODEL`

Nome do modelo no backend self-hosted, como ele mesmo o publica.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_CUSTOM_URL`

Endpoint do backend self-hosted, compatível com a API da OpenAI. E o caminho para usar um modelo próprio sem o código sair da sua rede.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_GEMINI_API_KEY`

Credencial do Gemini. Guardada no cofre, nunca transmitida e nunca editável pelo Telegram.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`); guardada no cofre de segredos
- **Vale:** na hora

### `GATEKEEPER_GEMINI_MODEL`

Modelo do Gemini. Trocar muda custo por chamada e qualidade — modelo `flash` é barato e rápido; o maior analisa melhor comando ambíguo.

- **Padrão:** `gemini-flash-latest`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_GEMINI_URL`

Endpoint compatível com OpenAI do Gemini. Altere apenas para proxy ou região específica.

- **Padrão:** `https://generativelanguage.googleapis.com/v1beta/openai`
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_HF_URL`

Endpoint de inferência do HuggingFace. Vazio desabilita este backend.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_LOCAL_SERVICE_IDLE_S`

Quanto tempo sem sessão rodando antes de parar Ollama/OmniRoute iniciados pela suíte. Evita derrubar e subir de novo entre uma pausa curta e outra.

- **Padrão:** `300`
- **Valores:** segundos, de 0 a 86400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OLLAMA_COMPACT_PROMPT`

Usa a versão compacta das regras no modelo local, que tem janela pequena. Medido: reduz o prompt de ~4.000 para ~970 tokens. Desligar da regras completas e arrisca truncamento.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OLLAMA_HEALTH_TTL`

Por quanto tempo um health check do Ollama é considerado válido. Maior evita sondar a cada decisão; menor descobre mais rápido que o servidor caiu.

- **Padrão:** `30`
- **Valores:** segundos, de 5 a 600
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OLLAMA_MANAGE`

Com o Ollama na cadeia, o monitor do governor o inicia quando há sessão rodando e o para quando não ha mais (ou todas pausadas/esperando limite). Só para o que ele mesmo iniciou.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OLLAMA_NUM_CTX`

Janela de contexto do Ollama. Baixo demais faz o servidor TRUNCAR o prompt em silêncio, e a decisão sai de um prompt mutilado. Subir consome memória.

- **Padrão:** `4096`
- **Valores:** número inteiro, de 512 a 131072
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OLLAMA_NUM_PREDICT`

Máximo de tokens gerados. A decisão cabe em poucas dezenas; valor alto só faz o modelo gastar tempo escrevendo depois de já ter decidido.

- **Padrão:** `150`
- **Valores:** número inteiro, de 16 a 4096
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OLLAMA_STREAM_READ_TIMEOUT`

Teto de leitura do stream do Ollama. Protege contra um modelo que começa a responder e trava no meio. Baixo demais corta resposta de modelo lento em CPU.

- **Padrão:** `600`
- **Valores:** segundos, de 30 a 1800
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OLLAMA_URL`

Endereço do Ollama. Aponte para outra máquina para tirar a inferência do seu computador — a latência de rede entra no orçamento da decisão.

- **Padrão:** `http://localhost:11434/api/chat`
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_OMNIROUTE_API_KEY`

Chave do OmniRoute (OMNIROUTE_API_KEY do ~/.omniroute/.env). Necessária quando o OmniRoute exige chave; sem ela as chamadas voltam 401.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`); guardada no cofre de segredos
- **Vale:** na hora

### `GATEKEEPER_OMNIROUTE_MANAGE`

Com o OmniRoute na cadeia, o monitor do governor o inicia quando há sessão rodando e o para quando não ha mais. Um OmniRoute iniciado por outro programa nunca é parado.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OMNIROUTE_MODEL`

Modelo pedido ao OmniRoute. `auto` deixa o próprio OmniRoute escolher e trocar de provedor quando um falha.

- **Padrão:** `auto`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OMNIROUTE_URL`

Endpoint do OmniRoute local (`omniroute serve`). O padrão aponta para a porta 20128 da própria máquina; o monitor do governor sobe e desce o serviço conforme as sessões.

- **Padrão:** `http://localhost:20128/v1`
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_OPENAI_BASE_URL`

Endpoint da OpenAI. Altere para proxy ou para um serviço compatível.

- **Padrão:** `https://api.openai.com/v1`
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GATEKEEPER_OPENAI_MODEL`

Modelo da OpenAI. Muda custo por decisão e qualidade da análise.

- **Padrão:** `gpt-4o-mini`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_OPENROUTER_MODEL`

Modelo no OpenRouter, no formato `provedor/modelo`. E a via para testar modelos diferentes sem criar conta em cada provedor.

- **Padrão:** `openai/gpt-4o-mini`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_PER_BACKEND_TIMEOUT`

Teto de cada backend da cadeia. Baixar faz backend lento ser pulado e a decisão passar ao próximo; subir pode consumir o orçamento total antes de a cadeia acabar.

- **Padrão:** `20`
- **Valores:** segundos, de 5 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA`

Teto próprio do Ollama, que roda por último com prazo fora do orçamento da cadeia. Alto demais segura o hook esperando um modelo local que não vai responder.

- **Padrão:** `20`
- **Valores:** segundos, de 5 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_PER_BACKEND_TIMEOUT_OMNIROUTE`

Teto próprio do OmniRoute. Ele já troca de provedor internamente; um teto curto evita esperar o roteador inteiro quando todos os provedores dele estão lentos.

- **Padrão:** `20`
- **Valores:** segundos, de 5 a 400
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `OPENROUTER_API_KEY`

Credencial do OpenRouter. Guardada no cofre, nunca transmitida e nunca editável pelo Telegram.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`); guardada no cofre de segredos
- **Vale:** na hora

### `GATEKEEPER_BACKEND`

**Obsoleta:** use `GATEKEEPER_BACKEND_CHAIN`.

Backend primário, usado quando não ha cadeia configurada. Trocar muda quem decide, e com isso custo, latência e qualidade da análise.

- **Padrão:** `ollama`
- **Valores:** `ollama`, `gemini`, `cerebras`, `custom`, `claude`, `openai`, `openrouter`, `huggingface`, `omniroute`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_FALLBACK_BACKEND`

**Obsoleta:** use `GATEKEEPER_BACKEND_CHAIN`.

Backend tentado quando não existe cadeia e o primário falha. Sem isto, falha do primário vai direto ao fallback fixo.

- **Padrão:** (vazio)
- **Valores:** (vazio), `ollama`, `gemini`, `cerebras`, `custom`, `claude`, `openai`, `openrouter`, `huggingface`, `omniroute`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

## Telegram, Mini App e sessões

### `GATEKEEPER_DUAL_SURFACE`

Abre a pergunta, a permissão ou o plano no terminal na hora e manda a mesma pergunta ao Telegram e à Mini App. Vale a primeira resposta, e os outros lugares fecham sozinhos. Não há prazo na prática (até 96 horas). Precisa do modo híbrido e vale para sessões abertas depois da mudança. Desligado, a suíte espera primeiro o celular e só depois abre o terminal.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** sessões abertas depois da mudança
- **Marcas:** essencial

### `GATEKEEPER_LIVE`

Espelho do terminal no Telegram: cada sessão mantém UMA mensagem com o texto mais recente (tool calls colapsados), editada in-place e criada em silêncio (sem som/vibração). Também liga/desliga pelo chat com `gk live on|off`. ESCOPO GLOBAL: ligado, TODO projeto/sessao deste usuário emite para o mesmo chat — inclusive projetos sensíveis abertos em paralelo.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial

### `GATEKEEPER_MINIAPP_ENABLED`

Liga a Mini App do Telegram como SEGUNDA forma de usar a suíte. Não remove nada do chat: os botões, comandos e mensagens continuam iguais, e a Mini App só acrescenta um botão 'Abrir na Mini App' onde a superfície preferida for miniapp. Sem GATEKEEPER_MINIAPP_STATIC_URL gravada, ligar aqui não muda nada. Exige reiniciar o daemon do governor.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)
- **Marcas:** essencial

### `GATEKEEPER_MINIAPP_SURFACE`

Preferência global de superfície. `chat` é o de hoje; `miniapp` acrescenta o botão web_app nas mensagens dos fluxos habilitados; `auto` usa miniapp só enquanto a API da Mini App está batendo (heartbeat de até 90s) e cai para chat sozinho quando o túnel morre. Nenhum valor tira botão do chat.

- **Padrão:** `chat`
- **Valores:** `chat`, `miniapp`, `auto`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial

### `GATEKEEPER_REMOTE_MODE`

Fluxo da permissão remota. `legacy` é o comportamento de sempre: a suíte envia os botões e fica esperando a sua resposta antes de liberar o terminal. `hybrid` tem um só leitor do Telegram para todas as sessões, então pedidos simultâneos não se atrapalham. Para responder no terminal e no celular ao mesmo tempo, ligue também `GATEKEEPER_DUAL_SURFACE`; exige broker, channel e uma versão recente do Claude Code, e ainda é experimental. A troca vale a partir da próxima chamada de ferramenta; um processo já em curso mantém o modo com que começou, para não trocar de canal no meio de uma operação. Trocar não apaga a configuração do outro modo.

- **Padrão:** `legacy`
- **Valores:** `legacy`, `hybrid`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** sessões abertas depois da mudança
- **Marcas:** essencial, crítica

### `GATEKEEPER_REMOTE_TIMEOUT`

Quanto esperar a sua resposta antes de devolver a decisão ao terminal. Maior dá mais tempo para você responder e prende a ferramenta esperando. Vale para permissão, pergunta e elicitação, nos dois modos.

- **Padrão:** `200`
- **Valores:** segundos, de 15 a 420
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial

### `GATEKEEPER_CLOSE_ON_LOCAL`

Só no modo legado (o híbrido já faz isso por padrão): quando você decide no terminal e a ferramenta roda, a mensagem que ficou no Telegram é encerrada na hora, em vez de esperar o prazo expirar com botões que já não destravam nada. Desligado por padrão para o legado continuar exatamente como sempre foi.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HYBRID_BROKER_START_TIMEOUT`

Quanto esperar o broker subir antes de declarar o híbrido degradado. Maior tolera máquina lenta e atrasa o primeiro pedido; menor devolve o controle ao terminal mais cedo.

- **Padrão:** `5`
- **Valores:** segundos, de 1 a 60
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GATEKEEPER_HYBRID_CONTEXT_TTL`

Por quanto tempo o contexto que o hook registrou continua elegível para ser ligado a um pedido do relay. Curto demais faz a permissão chegar sem o motivo do guardião; longo demais aumenta a chance de ligar o contexto de outra ferramenta.

- **Padrão:** `120`
- **Valores:** segundos, de 30 a 900
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)
- **Marcas:** crítica

### `GATEKEEPER_HYBRID_DEGRADED_POLICY`

O que fazer quando o híbrido está ativo e o broker não responde. `local` registra o aviso e deixa a decisão com o terminal; `abort` falha alto. Não existe cair para o legado: isso começaria a pescar o Telegram enquanto o broker ainda pode deter o token, e os dois brigariam por 409. Aprovar nunca é opção.

- **Padrão:** `local`
- **Valores:** `local`, `abort`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION`

Versão mínima do Claude Code aceita pelo preflight do híbrido. Abaixo dela a semântica de decisão interrompida é diferente e o diálogo perdedor não fecha direito. Baixar este valor não conserta o problema, só esconde o aviso.

- **Padrão:** `2.1.216`
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_HYBRID_UPDATE_RETENTION`

Por quanto tempo o broker guarda um update do Telegram para os consumidores que ainda não o leram. Curto demais faz um fluxo lento perder o próprio callback; longo demais só ocupa memória, porque o Telegram já descarta em 24h.

- **Padrão:** `600`
- **Valores:** segundos, de 60 a 3600
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GATEKEEPER_LIVE_THROTTLE`

Intervalo mínimo entre edições da mensagem live de uma mesma sessão. Menor = espelho mais fresco e mais chamadas a Bot API; o rate do Telegram é compartilhado com as permissões remotas.

- **Padrão:** `3`
- **Valores:** segundos, de 1 a 60
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_MINIAPP_API_PORT`

Porta em 127.0.0.1 onde a API da Mini App escuta. Fixa porque o cliente de túnel precisa de um destino estável. Mudar exige reiniciar o daemon do governor e reconfigurar o túnel.

- **Padrão:** `47831`
- **Valores:** número inteiro, de 1024 a 65535
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)
- **Marcas:** crítica

### `GATEKEEPER_MINIAPP_API_URL`

Endereço público da API quando o túnel tem hostname estável (cloudflared named tunnel). Vazia, o daemon usa a URL que o cliente de túnel anunciar — que muda a cada subida em quick tunnel e mata botões de mensagens antigas.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_MINIAPP_FLOW_CONFIG`

Superfície do /config. Com miniapp, a tela paginada do chat continua e ganha um botão 'Abrir no app'; a Mini App mostra as mesmas chaves editáveis. `inherit` segue a global.

- **Padrão:** `inherit`
- **Valores:** `inherit`, `chat`, `miniapp`, `auto`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_MINIAPP_FLOW_NOTIFY`

Superfície das notificações do governor (pausa, retomada, heartbeat, conclusão) e do aviso de plano pronto. `inherit` segue GATEKEEPER_MINIAPP_SURFACE; os outros valores sobrepõem só para este fluxo. O texto da notificação não muda; muda se ha um botão web_app abaixo.

- **Padrão:** `inherit`
- **Valores:** `inherit`, `chat`, `miniapp`, `auto`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_MINIAPP_FLOW_PERMISSION`

Superfície do pedido de permissão remota. Com miniapp, a mensagem ganha um botão para ver detalhes e decidir no app; Allow/Deny/Local do chat continuam e a primeira decisão vence. Timeout continua caindo no terminal, nunca em negar. `inherit` segue a global.

- **Padrão:** `inherit`
- **Valores:** `inherit`, `chat`, `miniapp`, `auto`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_MINIAPP_FLOW_PLAN`

Superfície do plano: leitura integral (o chat corta em 3000 caracteres) e, a partir da Fase 6 do arco, decisão. Os botões Executar/Modificar do chat continuam; quem responder primeiro vence. `inherit` segue a global.

- **Padrão:** `inherit`
- **Valores:** `inherit`, `chat`, `miniapp`, `auto`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_MINIAPP_FLOW_QUESTION`

Superfície do formulário de pergunta (AskUserQuestion). Com miniapp, a primeira pergunta ganha um botão para abrir o formulário completo; responder pelo chat continua possível. `inherit` segue a global.

- **Padrão:** `inherit`
- **Valores:** `inherit`, `chat`, `miniapp`, `auto`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_MINIAPP_FLOW_STATUS`

Superfície do /status. Com miniapp, a resposta do chat ganha um botão para abrir a tela de status na Mini App; o texto do chat continua completo. `inherit` segue a global.

- **Padrão:** `inherit`
- **Valores:** `inherit`, `chat`, `miniapp`, `auto`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_MINIAPP_HIDE_CWD`

Sessões cuja pasta contém um destes trechos (separados por ponto e vírgula) ficam fora da Mini App. O padrão esconde as sessões de observação do claude-mem.

- **Padrão:** `.claude-mem`
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_MINIAPP_INITDATA_MAX_AGE`

Por quanto tempo um initData assinado pelo Telegram continua aceito. Curto obriga a reabrir o app com mais frequência; longo alarga a janela de replay de um initData vazado. Só CLI.

- **Padrão:** `3600`
- **Valores:** segundos, de 60 a 86400
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_MINIAPP_POLL_CAP_S`

Enquanto existe um card da Mini App aguardando resposta, o laco do hook consulta o Telegram neste intervalo (em vez de ~25s) para honrar a decisão vinda do app mais rápido. Menor = mais responsivo e mais chamadas a Bot API durante a espera.

- **Padrão:** `5`
- **Valores:** número inteiro, de 2 a 25
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_MINIAPP_SPAWN`

Liga o botão + da Mini App, que abre uma janela do Windows Terminal com uma sessão nova do Claude Code executando o pedido digitado. E execução de comando a partir do celular, por isso só muda pela CLI. A sessão nova nasce em modo manual.

- **Padrão:** `false`
- **Valores:** `true` ou `false`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_MINIAPP_SPAWN_DIRS`

Pastas, separadas por ponto e vírgula, que o botão + aceita além das pastas de sessões que já estiveram abertas nesta máquina. Pasta fora da lista é recusada. Só CLI.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_MINIAPP_STATIC_URL`

Endereço HTTPS da página da Mini App (hospedagem estática). E o destino de todo botão web_app; por isso só pode ser gravada pelo CLI local — trocar pelo celular seria o vetor mais barato de phishing. Vazia, a Mini App fica desligada mesmo com o interruptor ligado.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)
- **Marcas:** crítica

### `GATEKEEPER_MINIAPP_TUNNEL`

Qual cliente de túnel o daemon do governor sobe junto com a API. `none` significa que você gerencia o túnel por fora (ou usa named tunnel como serviço). Reinício do daemon.

- **Padrão:** `none`
- **Valores:** `none`, `cloudflared`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)
- **Marcas:** crítica

### `GATEKEEPER_REMOTE`

Canal de aprovação remota. Com `telegram`, as decisões vão para o seu celular; vazio deixa tudo no terminal.

- **Padrão:** (vazio)
- **Valores:** (vazio), `telegram`
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_REMOTE_CHAT_ID`

Único chat autorizado a decidir. Alterar aqui trancaria você fora do canal, por isso a edição remota é bloqueada.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora
- **Marcas:** crítica

### `GATEKEEPER_REMOTE_TOKEN`

Token do bot. Guardado no cofre, nunca transmitido e nunca editável pelo Telegram.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** só no computador (`gatekeeper-suite configure`); guardada no cofre de segredos
- **Vale:** na hora

## Governor (limite de uso)

### `GOVERNOR_ENABLED`

Ligado, a suíte pausa as sessões antes de o limite de uso estourar e retoma no reset. Desligado, nada pausa por uso e o Claude Code pode parar no meio de uma tarefa; a pausa que você faz por sessão, o Telegram e a Mini App continuam funcionando. Vale na hora.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial, crítica

### `GOVERNOR_BURN_RATE_WINDOW_MS`

Janela deslizante da tendência de consumo. Curta reage rápido a rajada; longa e mais estável e demora a perceber aceleração.

- **Padrão:** `600000`
- **Valores:** milissegundos, de 60000 a 7.2e+06
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_CHECKPOINT_PATH`

Checkpoint da sessão pausada. E o que permite dizer o que foi interrompido depois de uma pausa longa.

- **Padrão:** `checkpoint.json`
- **Valores:** caminho
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GOVERNOR_HEARTBEAT_INTERVAL_MS`

Intervalo do aviso de 'ainda pausado'. Menor lembra mais; maior evita encher o Telegram durante uma pausa longa.

- **Padrão:** `900000`
- **Valores:** milissegundos, de 0 a 8.64e+07
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_HOOK_WAIT_TIMEOUT_MS`

Quanto a barreira espera antes de desistir e liberar a chamada. Este e o teto que decide entre 'esperar o reset' e 'liberar por tempo'.

- **Padrão:** `21000000`
- **Valores:** milissegundos, de 1000 a 8.64e+07
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_INFLIGHT_DIR_PATH`

Diretório dos marcadores de chamada em voo, usados para estimar consumo ainda não medido.

- **Padrão:** `inflight`
- **Valores:** caminho
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GOVERNOR_INFLIGHT_TTL_MS`

Validade de um marcador de chamada em voo. E a limpeza para processo morto não deixar marcador eterno inflando a estimativa de consumo.

- **Padrão:** `300000`
- **Valores:** milissegundos, de 1000 a 3.6e+06
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_LOCK_FILE_PATH`

Lock de instância única do daemon. Impede dois monitores concorrendo pela mesma leitura.

- **Padrão:** `monitor.lock`
- **Valores:** caminho
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GOVERNOR_LOG_FILE_PATH`

Log do governor. E onde ficam as decisões de pausa e retomada com o motivo de cada uma.

- **Padrão:** `governor.log`
- **Valores:** caminho
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GOVERNOR_MAXIMUM_USAGE_PERCENTAGE`

Teto geral de uso para janelas sem teto próprio. Chegar nele pausa a execução. Subir usa mais da cota e reduz a folga para o consumo em voo.

- **Padrão:** `95.0`
- **Valores:** número, de 1 a 100
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST`

Piso do custo estimado de cada chamada em voo. E o que impede a conta de ignorar trabalho que já saiu e ainda não apareceu na métrica.

- **Padrão:** `1.0`
- **Valores:** número, de 0 a 50
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_MAX_USAGE_FIVE_HOUR`

Teto da janela de 5 horas — a que produz o 'session limit'. E o limite que mais aparece no dia a dia; mais baixo pausa antes e protege a sessão.

- **Padrão:** `92.0`
- **Valores:** número, de 1 a 100
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_MAX_USAGE_SEVEN_DAY`

Teto da janela semanal, que custa DIAS para resetar. Deixe conservador: estourar aqui para o trabalho por muito mais tempo que a janela de 5h.

- **Padrão:** `97.0`
- **Valores:** número, de 1 a 100
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_METRICS_CACHE_TTL_MS`

Validade do cache da leitura de uso. Maior reduz consultas a API; menor toma decisão com número mais fresco.

- **Padrão:** `15000`
- **Valores:** milissegundos, de 0 a 600000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_METRICS_FAILOPEN_AFTER_MS`

Tempo sem métricas após o qual uma pausa é liberada. Sem isto, API de uso fora do ar manteria a suíte pausada indefinidamente. Menor libera mais rápido, com menos proteção.

- **Padrão:** `1800000`
- **Valores:** milissegundos, de 0 a 8.64e+07
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)
- **Marcas:** crítica

### `GOVERNOR_METRICS_HTTP_TIMEOUT_MS`

Teto da sonda de uso. Estourar repetidamente conta como métrica indisponível.

- **Padrão:** `12000`
- **Valores:** milissegundos, de 1000 a 120000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME`

Capacidade livre considerada suficiente para retomar. Maior exige folga confortável e mantém a pausa por mais tempo.

- **Padrão:** `50.0`
- **Valores:** número, de 0 a 100
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_MINIMUM_SAMPLES_FOR_PREDICTION`

Amostras mínimas antes de projetar consumo. Poucas amostras produzem previsão nervosa; muitas atrasam a primeira previsão útil.

- **Padrão:** `3`
- **Valores:** número inteiro, de 2 a 100
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_MONITORING_INTERVAL_MS`

Intervalo entre leituras de uso. Menor detecta a aproximação do limite mais cedo e consulta mais; o daemon precisa reiniciar para o novo valor valer.

- **Padrão:** `30000`
- **Valores:** milissegundos, de 1000 a 600000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_PAUSE_MIN_DWELL_MS`

Tempo mínimo que uma pausa segura, mesmo que o uso caia — exceto em reset confirmado. Evita que uma leitura oscilante libere a pausa no instante seguinte.

- **Padrão:** `120000`
- **Valores:** milissegundos, de 0 a 3.6e+06
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_RECOVERY_DIR_PATH`

Diretório do journal de recuperação. Cada chamada retida pela barreira ganha um registro aqui, e é por ele que a sessão interrompida pode ser retomada.

- **Padrão:** `recovery`
- **Valores:** caminho
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GOVERNOR_RESET_CHECK_INTERVAL_MS`

Frequência com que a barreira reconsulta o estado enquanto espera. Menor retoma mais rápido depois do reset e lê o disco mais vezes.

- **Padrão:** `15000`
- **Valores:** milissegundos, de 250 a 600000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_RESET_MIN_ADVANCE_MS`

Quanto `resets_at` precisa avançar para contar como reset de verdade. Abaixo disso a mudança é tratada como ruído da API, não como janela nova.

- **Padrão:** `60000`
- **Valores:** milissegundos, de 0 a 3.6e+06
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_RESET_MIN_UTILIZATION_DROP`

Queda de uso que caracteriza um reset. Junto com o avanço do horário, é o que distingue reset real de flutuação de leitura.

- **Padrão:** `20.0`
- **Valores:** número, de 0 a 100
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_RESUME_HORIZON_FACTOR`

Múltiplo da margem exigido para soltar uma pausa PREDITIVA. Maior exige folga mais clara antes de voltar; menor retoma mais cedo e arrisca pausar de novo.

- **Padrão:** `3.0`
- **Valores:** número, de 1 a 20
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_SAFETY_MARGIN_MS`

Piso da margem de segurança antes do limite. E o que transforma 'vai estourar' em pausa antes do estouro. Maior pausa mais cedo e desperdiça capacidade.

- **Padrão:** `120000`
- **Valores:** milissegundos, de 0 a 1.8e+06
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_STATE_CHANGE_NOTIFICATION_MODE`

Como mudanças de estado são propagadas para a barreira. `polling` e o modo verificado; altere apenas com motivo.

- **Padrão:** `polling`
- **Valores:** `polling`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

### `GOVERNOR_STATE_FILE_PATH`

Arquivo onde o estado do governor é gravado. Mover exige que a barreira e o daemon concordem no caminho, senão um pausa e o outro não ve.

- **Padrão:** `state.json`
- **Valores:** caminho
- **Onde mudar:** só no computador (`gatekeeper-suite configure`)
- **Vale:** na hora

### `GOVERNOR_USAGE_HYSTERESIS`

Quanto o uso precisa cair abaixo do teto para retomar. Existe para não ficar pausando e retomando em volta do limite. Maior espera mais para voltar.

- **Padrão:** `5.0`
- **Valores:** número, de 0 a 50
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** depois de reiniciar o daemon (`gatekeeper-suite governor restart`)

## Notificações

### `GATEKEEPER_NOTIFY_COMPLETION`

Avisa quando o verificador confirma que o trabalho terminou. Preferência própria, separada do aviso de recuperação: desligar 'sessão pode ser retomada' não deveria calar a conclusão.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial

### `GATEKEEPER_NOTIFY_PLAN_READY`

Avisa no Telegram quando um plano fica pronto aguardando aprovação no terminal (ExitPlanMode). Desligar deixa o plano parado em silêncio — você só descobre voltando ao terminal. Skill que apenas escreve o arquivo de plano não emite o evento: use /plan para garantir o aviso.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
- **Marcas:** essencial

### `GATEKEEPER_NOTIFY_HEARTBEAT`

Avisa periodicamente que a pausa continua ativa. Desligar reduz mensagem durante pausa longa e remove o sinal de que ela não foi esquecida.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_NOTIFY_PAUSE`

Avisa no Telegram quando o governor pausa. Desligar deixa a pausa silenciosa — o trabalho para e você descobre depois.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_NOTIFY_QUIET_END`

Hora (0-23) em que termina a janela de silêncio das notificações. Vazio desliga a janela.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_NOTIFY_QUIET_START`

Hora (0-23) em que começa a janela de silêncio: notificações do governor deixam de ser enviadas até a hora de fim. Vazio desliga a janela.

- **Padrão:** (vazio)
- **Valores:** texto
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_NOTIFY_RECOVERY`

Avisa quando uma sessão interrompida pode ser retomada. Desligar não perde o registro de recuperação, só o lembrete.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_NOTIFY_RESUME`

Avisa quando a execução é retomada. E o par do aviso de pausa: sem ele, você sabe que parou e não sabe que voltou.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_QUESTION_CONTEXT_CHARS`

Quantos caracteres do texto que PRECEDE uma pergunta de múltipla escolha vão junto dela ao Telegram (citação expansível). 0 desliga; a pergunta e as opções nunca são cortadas por causa do contexto.

- **Padrão:** `1500`
- **Valores:** número inteiro, de 0 a 3000
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

## Rede

### `GATEKEEPER_CONNECT_TIMEOUT`

Teto de conexão do caminho sem `httpx`. Vale quando `GATEKEEPER_USE_HTTPX` está desligado ou a biblioteca não está instalada.

- **Padrão:** `5`
- **Valores:** segundos, de 1 a 120
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HTTP_BACKOFF_BASE`

Base da espera entre tentativas, que cresce a cada falha. Maior alivia o serviço do outro lado e consome mais do prazo da decisão.

- **Padrão:** `1.0`
- **Valores:** número, de 0.1 a 30
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HTTP_BACKOFF_JITTER`

Aleatoriedade somada ao backoff. Existe para várias sessões não reintentarem no mesmo instante e derrubarem o backend juntas.

- **Padrão:** `0.5`
- **Valores:** número, de 0 a 10
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HTTP_CONNECT_TIMEOUT`

Teto para abrir a conexão. Baixo descarta backend inalcançável depressa; alto demais gasta o prazo esperando servidor que não vai responder.

- **Padrão:** `10`
- **Valores:** segundos, de 1 a 120
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HTTP_MAX_RETRIES`

Tentativas extras por requisição. Mais tentativas contornam instabilidade e consomem o orçamento da decisão; o circuito ainda vale por cima disto.

- **Padrão:** `2`
- **Valores:** número inteiro, de 0 a 10
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HTTP_POOL_TIMEOUT`

Teto de espera por uma conexão livre do pool. Estourar aqui indica chamadas concorrentes acima do que o pool suporta.

- **Padrão:** `10`
- **Valores:** segundos, de 1 a 120
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HTTP_READ_TIMEOUT`

Teto para ler a resposta. E o que precisa ser generoso com modelo local em CPU, que demora para gerar.

- **Padrão:** `120`
- **Valores:** segundos, de 5 a 600
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HTTP_STREAMING`

Consome a resposta em stream em vez de esperar o corpo inteiro. Desligar simplifica o diagnóstico e aumenta o tempo até a primeira palavra da decisão.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_HTTP_WRITE_TIMEOUT`

Teto para enviar a requisição. Só importa com prompt grande em rede lenta.

- **Padrão:** `10`
- **Valores:** segundos, de 1 a 120
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora

### `GATEKEEPER_USE_HTTPX`

Usa `httpx` quando disponível, que suporta HTTP/2 e pool de conexões. Desligar volta ao cliente da biblioteca padrão — funciona, com mais latência por chamada.

- **Padrão:** `true`
- **Valores:** `true` ou `false`
- **Onde mudar:** Telegram, Mini App e computador
- **Vale:** na hora
