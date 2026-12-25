"""Inventário das configurações da suite: tipo, default, descrição e origem efetiva.

Não existia schema por chave em lugar nenhum. `_validate_config()` do guardião é um
verificador cruzado que devolve avisos — "cerebras na cadeia mas chave ausente" — e não sabe
dizer o tipo, a faixa nem os valores aceitos de uma chave. Sem isso nenhuma interface
consegue mostrar o que é permitido, validar entrada ou explicar de onde veio o valor.

A parte que mais importa é `effective`, porque a precedência real contraria a intuição em
dois pontos medidos:

  * `load_secrets_into_environ` usa `setdefault`, então uma chave presente no `env` do
    settings.json **sombreia** o cofre de segredos;
  * a política de projeto, injetada pelo hardener em `_auto_floor`, **sobrescreve** o piso
    gravado na sessão.

E acima de tudo isso está o ambiente do processo: uma variável exportada no shell vence o
arquivo, e é o caso em que gravar a configuração não tem efeito nenhum. Uma interface que
não distinga isso oferece um botão que não muda nada.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .paths import config_base_dir, load_json

KINDS = ("bool", "enum", "int", "float", "text", "path", "duration_s", "duration_ms")
BOOL_TRUE = ("true", "1", "yes", "on")
BOOL_FALSE = ("false", "0", "no", "off")


@dataclass(frozen=True)
class Setting:
    key: str
    category: str
    kind: str
    default: str
    description: str
    choices: Tuple[str, ...] = ()
    ladder: Tuple[str, ...] = ()          # valores oferecidos como botao, sem digitacao
    steps: Tuple[int, ...] = ()            # incrementos oferecidos como [-N] [+N]
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    sensitivity: str = "normal"           # normal | sensitive | critical
    remote_editable: bool = False
    needs_restart: bool = False
    # Chave cujo valor NAO pode mudar no meio de uma sessao, nem pela reconciliacao do ambiente.
    #
    # Existe por causa de um caso concreto: `GATEKEEPER_REMOTE_MODE` escolhe se a suite pesca o
    # Telegram direto (sob `FileLease("telegram-poll")`) ou fala com o broker. `reconcile()` traz o
    # valor do arquivo para o ambiente a cada invocacao de hook, entao uma troca gravada no meio da
    # sessao valeria na chamada seguinte — com um long-poll legado ainda vivo segurando o lease e um
    # broker subindo para pescar o mesmo token. Dois `getUpdates` num token so devolvem 409 aos
    # dois. `needs_restart` nao serve aqui: ele e um AVISO na interface, e o caminho de escrita nao
    # o consulta.
    session_frozen: bool = False
    # Onde a gravacao tem de acontecer para ter efeito. As chaves de notificacao NAO sao
    # `settings-env`: `NotificationPreferenceStore.load()` devolve `from_dict(payload)` sempre
    # que `notifications.json` existe e nao está vazio, e so cai em `from_env()` na ausencia
    # dele. Gravar a variavel de ambiente enquanto esse arquivo existe seria inerte — e basta
    # um `gatekeeper-suite notifications set` para cria-lo.
    target: str = "settings-env"      # settings-env | notification-store
    # Curadoria "Essenciais" (plano de simplificação 2026-08-20): as ~12 chaves que o
    # dono realmente ajusta viram a PRIMEIRA página das duas superfícies — Telegram
    # (interseção com `remote_editable`) e CLI `configure --list`. Curadoria explícita,
    # não regra derivada: "mais usada" é fato de uso, não de tipo.
    essential: bool = False
    # Depreciação suave (plano 2026-08-20, fase 3): a chave CONTINUA lida (alias
    # natural) e gravável, mas some das listas básicas (Telegram e --list/--all) e
    # aparece no --advanced com a tag [DEPRECATED → <substituta>]. Remoção real só
    # em versão futura, depois de 2 versões de aviso no doctor.
    deprecated: str = ""      # vazio = viva; senão, o nome da chave substituta


def _s(key, category, kind, default, description, **extra) -> Setting:
    return Setting(key=key, category=category, kind=kind, default=str(default),
                   description=description, **extra)


_FLOORS = ("balanced", "open")
# `strict` saiu em 2026-11-04 (GATE-20261104-03): ainda é aceito, e o guardiao o le como balanced.
_LEGACY_FLOORS = ("strict",)
# Escadas de duração: a UI oferece estes valores como botão, então nenhum número chega por
# texto livre e não há parsing de entrada do usuário.
_TIMEOUT_LADDER = ("60", "120", "180", "240", "300")
_REMOTE_LADDER = ("30", "60", "120", "200", "240", "420")
_MODES = ("legacy", "hybrid")
_DEGRADED = ("local", "abort")
_BROKER_START_LADDER = ("3", "5", "10", "20", "30")
_CONTEXT_TTL_LADDER = ("60", "120", "300", "600", "900")
_RETENTION_LADDER = ("300", "600", "1200", "1800", "3600")
_INTERVAL_LADDER = ("15000", "30000", "60000", "120000")

# Arco C (Mini App). `inherit` so existe nas flags por fluxo: a global nao tem de quem herdar.
_SURFACES = ("chat", "miniapp", "auto")
_FLOW_SURFACES = ("inherit",) + _SURFACES
_TUNNELS = ("none", "cloudflared")

_INVENTORY: Tuple[Setting, ...] = (
    # ─── interface ───────────────────────────────────────────────────────────────
    # Default do PRODUTO = en (pedido do dono, 2026-08-20). pt segue sendo a lingua-
    # FONTE dos catalogos (i18n.SOURCE); quem gravou um idioma continua respeitado.
    _s("GATEKEEPER_UI_LANGUAGE", "interface", "enum", "en",
       "Idioma da tela de configuração no Telegram.",
       choices=("pt", "en"), remote_editable=True, essential=True),
    # P07: interruptor mestre. NUNCA remote_editable — desligar o guardiao pelo canal
    # que o guardiao protege seria a escada encostada no proprio muro. So CLI local.
    # `critical` e o que exclui a chave da regra "bool normal ⟹ editavel por botao".
    _s("GATEKEEPER_SUITE_DISABLED", "interface", "bool", "false",
       "Desliga a suíte inteira: todos os hooks viram passthrough imediato.",
       sensitivity="critical"),

    # ─── notificações: o conjunto de menor risco, e o primeiro editável ──────────
    _s("GATEKEEPER_NOTIFY_PAUSE", "notificacoes", "bool", "true",
       "Avisa no Telegram quando o governor pausa a execução.",
       remote_editable=True, target="notification-store"),
    _s("GATEKEEPER_NOTIFY_RESUME", "notificacoes", "bool", "true",
       "Avisa quando a execução é retomada.",
       remote_editable=True, target="notification-store"),
    _s("GATEKEEPER_NOTIFY_RECOVERY", "notificacoes", "bool", "true",
       "Avisa quando uma sessão interrompida pode ser retomada.",
       remote_editable=True, target="notification-store"),
    _s("GATEKEEPER_NOTIFY_HEARTBEAT", "notificacoes", "bool", "true",
       "Avisa periodicamente que a pausa continua ativa.",
       remote_editable=True, target="notification-store"),
    _s("GATEKEEPER_NOTIFY_COMPLETION", "notificacoes", "bool", "true",
       "Avisa quando o verificador confirma que o trabalho terminou, ficou bloqueado ou falhou.",
       remote_editable=True, target="notification-store", essential=True),
    _s("GATEKEEPER_NOTIFY_PLAN_READY", "notificacoes", "bool", "true",
       "Avisa quando um plano fica pronto aguardando aprovação no terminal.",
       remote_editable=True, essential=True),
    # Lidas por notifications.py desde antes do P07; estavam fora do registry (fantasmas
    # achados pela auditoria de paridade). Kind `text`: hora 0-23 OU vazio (desligado) —
    # um `int` obrigaria default numerico e mudaria o comportamento "ausente = sem janela".
    _s("GATEKEEPER_NOTIFY_QUIET_START", "notificacoes", "text", "",
       "Início da janela de silêncio das notificações (hora 0-23; vazio desliga).",
       remote_editable=True, target="notification-store"),
    _s("GATEKEEPER_NOTIFY_QUIET_END", "notificacoes", "text", "",
       "Fim da janela de silêncio das notificações (hora 0-23; vazio desliga).",
       remote_editable=True, target="notification-store"),
    _s("GATEKEEPER_QUESTION_CONTEXT_CHARS", "notificacoes", "int", "1500",
       "Contexto do terminal anexado a pergunta de múltipla escolha no Telegram (0 desliga).",
       minimum=0, maximum=3000, steps=(100, 500, 1500), remote_editable=True),
    _s("GATEKEEPER_CONTENT_CHUNKING", "guardiao", "bool", "true",
       "Analise de conteúdo grande em partes (map-reduce) em vez de desistir pelo tamanho.",
       remote_editable=True),
    _s("GATEKEEPER_CONTENT_CHUNK_BUDGET", "guardiao", "int", "2500",
       "Orçamento de tokens por parte na análise de conteúdo grande (backend local).",
       minimum=500, maximum=20000, steps=(500, 1000, 2500), remote_editable=True),
    _s("GATEKEEPER_CONTENT_OVERLAP_LINES", "guardiao", "int", "10",
       "Linhas repetidas entre partes consecutivas para não perder risco na fronteira.",
       minimum=0, maximum=50, steps=(2, 5, 10), remote_editable=True),
    _s("GATEKEEPER_LIVE", "remoto", "bool", "false",
       "Modo live: espelho do terminal no Telegram, uma mensagem por sessão.",
       remote_editable=True, essential=True),
    _s("GATEKEEPER_LIVE_THROTTLE", "remoto", "duration_s", "3",
       "Intervalo mínimo entre edições da mensagem live de uma sessão.",
       minimum=1, maximum=60, steps=(1, 3, 10), remote_editable=True),

    # ─── remoto ─────────────────────────────────────────────────────────────────
    _s("GATEKEEPER_REMOTE", "remoto", "enum", "", "Canal de aprovação remota.",
       choices=("", "telegram"), sensitivity="critical"),
    _s("GATEKEEPER_REMOTE_CHAT_ID", "remoto", "text", "",
       "Chat autorizado a decidir. Alterar aqui trancaria você fora do canal.",
       sensitivity="critical"),
    _s("GATEKEEPER_REMOTE_TOKEN", "remoto", "text", "",
       "Token do bot. Nunca transmitido nem editável remotamente.",
       sensitivity="sensitive"),
    _s("GATEKEEPER_REMOTE_TIMEOUT", "remoto", "duration_s", "200",
       "Quanto tempo esperar sua resposta antes de cair no terminal.",
       ladder=_REMOTE_LADDER, minimum=15, maximum=420, remote_editable=True, steps=(10, 30, 60), essential=True),
    _s("GATEKEEPER_DUAL_SURFACE", "remoto", "bool", "false",
       "Pergunta no terminal e no Gatekeeper ao mesmo tempo; responder em um resolve no outro. "
       "Só no modo híbrido.",
       remote_editable=True, essential=True, session_frozen=True),
    # ETAPA-B Fase 5. Opt-in do LEGADO: no hibrido o fechamento e padrao do modo e esta chave nao
    # e consultada. Default off porque o contrato "legado intocado por default" vale — a excecao
    # foi registrada na aprovacao do plano.
    _s("GATEKEEPER_CLOSE_ON_LOCAL", "remoto", "bool", "false",
       "No legado: decidir no terminal encerra a mensagem remota pendente (em vez de expirar).",
       remote_editable=True),
    # O modo NAO entra em `GATEKEEPER_REMOTE`. Canal e modo sao eixos independentes: juntar os
    # dois num valor so (`telegram-hybrid`) obrigaria toda leitura do canal a virar um parser, e
    # quebraria as instalacoes que ja gravaram `telegram`.
    _s("GATEKEEPER_REMOTE_MODE", "remoto", "enum", "legacy",
       "Fluxo da permissão remota: legado estável ou híbrido experimental.",
       choices=_MODES, sensitivity="critical", needs_restart=True, session_frozen=True, essential=True),

    # ─── híbrido (experimental) ─────────────────────────────────────────────────
    _s("GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION", "remoto", "text", "2.1.216",
       "Versão mínima do Claude Code exigida pelo híbrido.",
       sensitivity="critical"),
    _s("GATEKEEPER_HYBRID_BROKER_START_TIMEOUT", "remoto", "duration_s", "5",
       "Quanto esperar o broker subir antes de considerar o híbrido degradado.",
       ladder=_BROKER_START_LADDER, minimum=1, maximum=60, remote_editable=True, steps=(1, 5),
       needs_restart=True),
    # `critical` e nao editavel remotamente pelo mesmo motivo do modo: e a janela que decide se a
    # permissao chega com a justificativa da ferramenta certa. Estica-la pelo celular seria
    # aprovar X vendo o motivo de Y.
    _s("GATEKEEPER_HYBRID_CONTEXT_TTL", "remoto", "duration_s", "120",
       "Por quanto tempo um contexto de permissão continua ligável a um pedido do relay.",
       ladder=_CONTEXT_TTL_LADDER, minimum=30, maximum=900, sensitivity="critical",
       needs_restart=True),
    _s("GATEKEEPER_HYBRID_UPDATE_RETENTION", "remoto", "duration_s", "600",
       "Por quanto tempo o broker retem um update para os consumidores que ainda não o leram.",
       ladder=_RETENTION_LADDER, minimum=60, maximum=3600, remote_editable=True,
       steps=(60, 300), needs_restart=True),
    _s("GATEKEEPER_HYBRID_DEGRADED_POLICY", "remoto", "enum", "local",
       "O que fazer quando o híbrido está ativo e o broker não responde.",
       choices=_DEGRADED, sensitivity="critical"),

    # ─── decisão do guardião ────────────────────────────────────────────────────
    _s("GATEKEEPER_TIMEOUT", "guardiao", "duration_s", "180",
       "Orçamento total da decisão do guardião.",
       ladder=_TIMEOUT_LADDER, minimum=30, maximum=400, remote_editable=True, steps=(10, 30, 60)),
    _s("GATEKEEPER_AUTO_FLOOR", "guardiao", "enum", "balanced",
       "Piso do modo autônomo: balanced = Autônomo, open = Autônomo total.",
       choices=_FLOORS, sensitivity="critical", remote_editable=True, essential=True),
    _s("GATEKEEPER_FALLBACK", "guardiao", "enum", "ask",
       "Decisão de último recurso quando nada mais decide.", choices=("ask", "deny"),
       sensitivity="critical"),
    _s("GATEKEEPER_FALLBACK_ENABLED", "guardiao", "bool", "false",
       "Habilita o backend de fallback da cadeia.", remote_editable=True,
       deprecated="GATEKEEPER_BACKEND_CHAIN"),
    _s("GATEKEEPER_FAILOPEN_MAX_RISK", "guardiao", "enum", "medium",
       "Risco máximo que pode ser auto-aprovado em falha de infraestrutura.",
       choices=("off", "zero", "low", "medium"), sensitivity="critical", essential=True),
    _s("GATEKEEPER_FAILOPEN_ALARM", "guardiao", "int", "20",
       "Quantos fail-opens acumulados disparam alarme.", minimum=1, maximum=1000, steps=(5, 10, 20), remote_editable=True),
    _s("GATEKEEPER_DENY_AUTO", "guardiao", "bool", "true",
       "Permite deny automático quando ha alternativa acionável.", sensitivity="critical"),
    _s("GATEKEEPER_PARANOID", "guardiao", "bool", "false",
       "Modo paranoico: eleva o rigor da classificação.", sensitivity="critical"),
    _s("GATEKEEPER_DEEP_INSPECTION", "guardiao", "bool", "true",
       "Inspeciona conteúdo de edições em profundidade.", remote_editable=True),
    _s("GATEKEEPER_SMART_REVIEW", "guardiao", "bool", "false",
       "Revisão adicional por LLM para edições suspeitas.", remote_editable=True, essential=True),
    _s("GATEKEEPER_SMART_REVIEW_TIERS", "guardiao", "text", "suspicious",
       "Tiers que acionam o Smart Review.", remote_editable=True),
    _s("GATEKEEPER_SMART_REVIEW_TIMEOUT", "guardiao", "duration_s", "180",
       "Orçamento do Smart Review.", minimum=10, maximum=400, steps=(10, 30, 60), remote_editable=True),
    _s("GATEKEEPER_SMART_REVIEW_MAX_FILES", "guardiao", "int", "3",
       "Quantos arquivos o Smart Review lê por decisão.", minimum=1, maximum=20, steps=(1, 2, 5), remote_editable=True),
    _s("GATEKEEPER_SMART_REVIEW_FILE_CHARS", "guardiao", "int", "800",
       "Caracteres lidos por arquivo no Smart Review.", minimum=100, maximum=20000, steps=(100, 400, 1000), remote_editable=True),
    _s("GATEKEEPER_CONFIDENCE_MIN", "guardiao", "float", "0.5",
       "Confiança mínima para aceitar a decisão do LLM.", minimum=0.0, maximum=1.0, remote_editable=True),
    _s("GATEKEEPER_CONFIDENCE_MIN_DENY", "guardiao", "float", "0.85",
       "Confiança mínima para um deny automático.", minimum=0.0, maximum=1.0,
       sensitivity="critical"),
    _s("GATEKEEPER_QUICK_SCORE_HIGH", "guardiao", "int", "100",
       "Score do pre-filtro a partir do qual o risco é alto.", minimum=1, maximum=1000, steps=(10, 25, 50), remote_editable=True),
    _s("GATEKEEPER_THIRD_PARTY_MINIMAL", "guardiao", "bool", "true",
       "Envia payload mínimo a backends de terceiros (privacidade).",
       sensitivity="critical"),
    # `local` e o padrao porque e o unico modo em que corpo de codigo nao sai da maquina. `all` e
    # editavel remotamente de proposito NAO: afrouxar privacidade pelo celular seria a decisao mais
    # facil de tomar por engano na interface mais apertada.
    _s("GATEKEEPER_CONTENT_ANALYSIS", "guardiao", "enum", "local",
       "Analise do conteúdo de scripts inline e arquivos do projeto: off, local, all.",
       choices=("off", "local", "all"), sensitivity="critical", essential=True),
    _s("GATEKEEPER_CONTENT_TIMEOUT", "guardiao", "duration_s", "180",
       "Prazo por chamada de análise de conteúdo (o fatiamento faz várias).",
       minimum=30, maximum=600, steps=(30, 60, 120), remote_editable=True),
    _s("GATEKEEPER_EXTRACT_CONTEXT", "guardiao", "int", "3",
       "Linhas de contexto extraídas ao redor de um trecho de risco.", minimum=0, maximum=50, steps=(1, 2, 5), remote_editable=True),
    _s("GATEKEEPER_EXTRACT_HEAD_TAIL", "guardiao", "int", "40",
       "Linhas do início e do fim incluídas na extração.", minimum=0, maximum=500, steps=(10, 20, 50), remote_editable=True),
    _s("GATEKEEPER_EDIT_TIMEOUT", "guardiao", "duration_s", "180",
       "Orçamento para decidir uma edição no projeto.", minimum=10, maximum=400, steps=(10, 30, 60), remote_editable=True),
    _s("GATEKEEPER_SUSPICIOUS_TIMEOUT", "guardiao", "duration_s", "180",
       "Orçamento para decidir uma edição suspeita.", minimum=10, maximum=400, steps=(10, 30, 60), remote_editable=True),
    _s("GATEKEEPER_CACHE_TTL", "guardiao", "duration_s", "3600",
       "Validade do cache de decisões.", minimum=0, maximum=86400, steps=(300, 900, 3600), remote_editable=True),
    _s("GATEKEEPER_SESSION_HISTORY", "guardiao", "int", "20",
       "Quantas decisões ficam no histórico da sessão.", minimum=0, maximum=500, steps=(5, 10, 20), remote_editable=True),
    _s("GATEKEEPER_HOOK_BUDGET", "guardiao", "duration_s", "380",
       "Orçamento total da invocação do hook.", minimum=30, maximum=420, steps=(10, 30, 60), remote_editable=True),
    _s("GATEKEEPER_ASYNC_MAX_QUIET_S", "guardiao", "duration_s", "1800",
       "Até quando uma tarefa em segundo plano cala o verificador de encerramento.",
       minimum=120, maximum=86400, steps=(300, 900, 1800), remote_editable=True),
    _s("GATEKEEPER_LOG_ENABLED", "guardiao", "bool", "true", "Grava o log do guardião.", remote_editable=True),
    _s("GATEKEEPER_JSON_FORMAT", "guardiao", "bool", "true",
       "Pede resposta em JSON estruturado ao backend.", remote_editable=True),
    _s("GATEKEEPER_INSIDE", "guardiao", "text", "",
       "Marcador interno: 1 quando o processo roda dentro do próprio guardião.",
       sensitivity="critical"),
    _s("GATEKEEPER_REVIEW_CHILD", "guardiao", "text", "",
       "Marcador interno: 1 no processo que a revisão de planos abre.", sensitivity="critical"),
    _s("GATEKEEPER_PROJECT_CWD", "guardiao", "path", "",
       "Diretório do projeto, injetado pelo hardener a cada evento."),
    # Fase 15 do redesign de UX (Rodada 3): era `text` livre -- o dominio real e so estes dois
    # (confirmado por grep: so `bin/gatekeeper-suite.js` grava "npm", o resto le).
    _s("GATEKEEPER_SUITE_LAUNCHED_BY", "guardiao", "enum", "python",
       "Como a suíte foi iniciada (python, npm).", choices=("python", "npm"), remote_editable=True),

    # ─── backends ───────────────────────────────────────────────────────────────
    _s("GATEKEEPER_BACKEND", "backends", "enum", "ollama", "Backend primário.",
       choices=("ollama", "gemini", "cerebras", "custom", "claude", "openai",
                "openrouter", "huggingface", "omniroute"), remote_editable=True,
       deprecated="GATEKEEPER_BACKEND_CHAIN"),
    # Fase 17 do redesign de UX (Rodada 3): destravada -- so pela Mini App, com um controle que
    # so aceita backends de uma allowlist conhecida (nunca texto livre), reforcado por validate()
    # (elimina o typo silencioso que motivou manter esta chave travada ate aqui).
    _s("GATEKEEPER_BACKEND_CHAIN", "backends", "text", "",
       "Cadeia ordenada, csv. Um valor inválido derruba toda decisão para 'ask'.",
       sensitivity="critical", essential=True, remote_editable=True),
    # Rodada 6: backends desativados pelo dono -- pulados em QUALQUER cadeia (mesmo que apareçam
    # em GATEKEEPER_BACKEND_CHAIN ou sejam passados explicitamente). CSV, vazio por padrao (nada
    # desativado, comportamento de hoje). Framing "desativado" em vez de "ativado": um backend
    # novo adicionado a allowlist no futuro nasce habilitado sem precisar tocar aqui.
    _s("GATEKEEPER_BACKEND_DISABLED", "backends", "text", "",
       "Backends desativados, csv. Pulados mesmo se estiverem na cadeia.",
       sensitivity="critical", remote_editable=True),
    # Fase 15 do redesign de UX (Rodada 3): era `text` livre -- mesmo dominio de GATEKEEPER_BACKEND
    # acima, mais vazio (sem fallback, o valor mais comum hoje).
    _s("GATEKEEPER_FALLBACK_BACKEND", "backends", "enum", "",
       "Backend de fallback quando não ha cadeia.",
       choices=("", "ollama", "gemini", "cerebras", "custom", "claude", "openai",
                "openrouter", "huggingface", "omniroute"),
       deprecated="GATEKEEPER_BACKEND_CHAIN", remote_editable=True),
    _s("GATEKEEPER_MODEL", "backends", "text", "qwen2.5", "Modelo do Ollama local.",
       essential=True, remote_editable=True),
    _s("GATEKEEPER_OLLAMA_URL", "backends", "text", "http://localhost:11434/api/chat",
       "Endpoint do Ollama."),
    _s("GATEKEEPER_OLLAMA_NUM_CTX", "backends", "int", "4096",
       "Janela de contexto do Ollama. Baixo demais trunca o prompt em silêncio.",
       minimum=512, maximum=131072, steps=(1024, 4096, 16384), remote_editable=True),
    _s("GATEKEEPER_OLLAMA_NUM_PREDICT", "backends", "int", "150",
       "Tokens máximos que o Ollama gera.", minimum=16, maximum=4096, steps=(50, 100, 250), remote_editable=True),
    _s("GATEKEEPER_OLLAMA_COMPACT_PROMPT", "backends", "bool", "true",
       "Usa prompt compacto no Ollama, que tem janela pequena.", remote_editable=True),
    _s("GATEKEEPER_OLLAMA_HEALTH_TTL", "backends", "duration_s", "30",
       "Validade do health check do Ollama.", minimum=5, maximum=600, remote_editable=True),
    _s("GATEKEEPER_OLLAMA_STREAM_READ_TIMEOUT", "backends", "duration_s", "600",
       "Teto de leitura do stream do Ollama.", minimum=30, maximum=1800, remote_editable=True),
    _s("GATEKEEPER_GEMINI_API_KEY", "backends", "text", "", "Credencial do Gemini.",
       sensitivity="sensitive"),
    _s("GATEKEEPER_GEMINI_MODEL", "backends", "text", "gemini-flash-latest", "Modelo do Gemini.",
       remote_editable=True),
    _s("GATEKEEPER_GEMINI_URL", "backends", "text",
       "https://generativelanguage.googleapis.com/v1beta/openai", "Endpoint do Gemini."),
    _s("GATEKEEPER_CEREBRAS_API_KEY", "backends", "text", "", "Credencial da Cerebras.",
       sensitivity="sensitive"),
    _s("GATEKEEPER_CEREBRAS_MODEL", "backends", "text", "gpt-oss-120b", "Modelo da Cerebras.",
       remote_editable=True),
    _s("GATEKEEPER_CEREBRAS_URL", "backends", "text", "https://api.cerebras.ai/v1",
       "Endpoint da Cerebras."),
    _s("GATEKEEPER_OLLAMA_MANAGE", "backends", "bool", "true",
       "Sobe o Ollama com sessão viva e desce sem demanda.", remote_editable=True),
    _s("GATEKEEPER_OMNIROUTE_MANAGE", "backends", "bool", "true",
       "Sobe o OmniRoute com sessão viva e desce sem demanda.", remote_editable=True),
    _s("GATEKEEPER_LOCAL_SERVICE_IDLE_S", "backends", "duration_s", "300",
       "Carência antes de parar um serviço local sem demanda.", minimum=0, maximum=86400,
       steps=(60, 300, 900), remote_editable=True),
    _s("GATEKEEPER_OMNIROUTE_URL", "backends", "text", "http://localhost:20128/v1",
       "Endpoint do OmniRoute local."),
    _s("GATEKEEPER_OMNIROUTE_API_KEY", "backends", "text", "", "Credencial do OmniRoute.",
       sensitivity="sensitive"),
    _s("GATEKEEPER_OMNIROUTE_MODEL", "backends", "text", "auto",
       "Modelo no OmniRoute (auto = roteamento do próprio OmniRoute).", remote_editable=True),
    _s("GATEKEEPER_CUSTOM_API_KEY", "backends", "text", "",
       "Credencial do backend self-hosted.", sensitivity="sensitive"),
    _s("GATEKEEPER_CUSTOM_URL", "backends", "text", "", "Endpoint do backend self-hosted."),
    _s("GATEKEEPER_CUSTOM_MODEL", "backends", "text", "", "Modelo do backend self-hosted.",
       remote_editable=True),
    _s("GATEKEEPER_OPENAI_BASE_URL", "backends", "text", "https://api.openai.com/v1",
       "Endpoint da OpenAI."),
    _s("GATEKEEPER_OPENAI_MODEL", "backends", "text", "gpt-4o-mini", "Modelo da OpenAI.",
       remote_editable=True),
    _s("OPENROUTER_API_KEY", "backends", "text", "", "Credencial do OpenRouter.",
       sensitivity="sensitive"),
    _s("GATEKEEPER_OPENROUTER_MODEL", "backends", "text", "openai/gpt-4o-mini",
       "Modelo do OpenRouter.", remote_editable=True),
    _s("GATEKEEPER_HF_URL", "backends", "text", "", "Endpoint do HuggingFace."),
    _s("GATEKEEPER_CLAUDE_MODEL", "backends", "text", "claude-haiku-4-5-20251001",
       "Modelo da API Anthropic.", remote_editable=True),
    # Fase 12 do redesign de UX (Rodada 2): candidata a destravar (sem motivo declarado), mas
    # travada de proposito -- e o BINARIO/caminho invocado como fallback, texto livre aqui e mais
    # arriscado que nome de modelo (redefinir o executavel chamado). Decisao do dono.
    _s("GATEKEEPER_CLAUDE_CLI", "backends", "text", "claude", "Binário do Claude Code."),
    _s("GATEKEEPER_CLAUDE_HEADLESS", "backends", "bool", "true",
       "Usa `claude -p` como última tentativa de decisão real.", remote_editable=True),
    _s("GATEKEEPER_CLAUDE_HEADLESS_MODEL", "backends", "text", "haiku",
       "Modelo do fallback headless.", remote_editable=True),
    _s("GATEKEEPER_CLAUDE_HEADLESS_TIMEOUT", "backends", "duration_s", "60",
       "Orçamento do fallback headless.", minimum=30, maximum=400, remote_editable=True),
    _s("GATEKEEPER_CLAUDE_HEADLESS_MIN_BUDGET", "backends", "duration_s", "45",
       "Orçamento mínimo para tentar o headless; abaixo disso é pulado.",
       minimum=30, maximum=400, remote_editable=True),
    _s("GATEKEEPER_PER_BACKEND_TIMEOUT", "backends", "duration_s", "20",
       "Teto por backend na cadeia.", minimum=5, maximum=400, steps=(5, 10, 30), remote_editable=True),
    # Rodada 11: tetos proprios ja lidos pelo gatekeeper (`_backend_timeout`), mas fora do
    # registro — nem o `configure` conseguia muda-los.
    _s("GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA", "backends", "duration_s", "20",
       "Teto próprio do Ollama (último da cadeia).", minimum=5, maximum=400, steps=(10, 30, 60),
       remote_editable=True),
    _s("GATEKEEPER_PER_BACKEND_TIMEOUT_OMNIROUTE", "backends", "duration_s", "20",
       "Teto próprio do OmniRoute.", minimum=5, maximum=400, steps=(10, 20, 40),
       remote_editable=True),
    _s("GATEKEEPER_CHAIN_MIN_ATTEMPT", "backends", "duration_s", "8",
       "Tempo mínimo para valer a pena tentar um backend.", minimum=1, maximum=120, remote_editable=True),
    _s("GATEKEEPER_CB_THRESHOLD", "backends", "int", "3",
       "Falhas consecutivas que abrem o circuito de um backend.", minimum=1, maximum=20, steps=(1, 2, 5), remote_editable=True),
    _s("GATEKEEPER_CB_RESET", "backends", "duration_s", "60",
       "Cooldown de um backend com circuito aberto.", minimum=5, maximum=3600, steps=(10, 30, 60), remote_editable=True),
    _s("GATEKEEPER_CB_PERMANENT_COOLDOWN", "backends", "duration_s", "1800",
       "Cooldown para erro permanente, como cota ou credencial.", minimum=60, maximum=86400, remote_editable=True),

    # ─── HTTP ───────────────────────────────────────────────────────────────────
    _s("GATEKEEPER_USE_HTTPX", "http", "bool", "true", "Usa httpx quando disponível.", remote_editable=True),
    _s("GATEKEEPER_HTTP_STREAMING", "http", "bool", "true", "Consome respostas em stream.", remote_editable=True),
    _s("GATEKEEPER_HTTP_MAX_RETRIES", "http", "int", "2",
       "Tentativas extras por requisição.", minimum=0, maximum=10, steps=(1, 2, 3), remote_editable=True),
    _s("GATEKEEPER_HTTP_CONNECT_TIMEOUT", "http", "duration_s", "10",
       "Teto de conexão.", minimum=1, maximum=120, remote_editable=True),
    _s("GATEKEEPER_HTTP_READ_TIMEOUT", "http", "duration_s", "120",
       "Teto de leitura.", minimum=5, maximum=600, remote_editable=True),
    _s("GATEKEEPER_HTTP_WRITE_TIMEOUT", "http", "duration_s", "10",
       "Teto de escrita.", minimum=1, maximum=120, remote_editable=True),
    _s("GATEKEEPER_HTTP_POOL_TIMEOUT", "http", "duration_s", "10",
       "Teto de espera por conexão do pool.", minimum=1, maximum=120, remote_editable=True),
    _s("GATEKEEPER_CONNECT_TIMEOUT", "http", "duration_s", "5",
       "Teto de conexão do caminho sem httpx.", minimum=1, maximum=120, remote_editable=True),
    _s("GATEKEEPER_HTTP_BACKOFF_BASE", "http", "float", "1.0",
       "Base do backoff entre tentativas.", minimum=0.1, maximum=30.0, remote_editable=True),
    _s("GATEKEEPER_HTTP_BACKOFF_JITTER", "http", "float", "0.5",
       "Jitter somado ao backoff.", minimum=0.0, maximum=10.0, remote_editable=True),

    # ─── governor ───────────────────────────────────────────────────────────────
    _s("GOVERNOR_ENABLED", "governor", "bool", "true",
       "Liga a pausa automática por limite de uso. Vale na hora.",
       sensitivity="critical", remote_editable=True, essential=True),
    _s("GOVERNOR_MONITORING_INTERVAL_MS", "governor", "duration_ms", "30000",
       "Intervalo entre leituras de uso. O daemon precisa reiniciar para valer.",
       ladder=_INTERVAL_LADDER, minimum=1000, maximum=600000,
       remote_editable=True, needs_restart=True, steps=(5000, 15000, 30000)),
    _s("GOVERNOR_SAFETY_MARGIN_MS", "governor", "duration_ms", "120000",
       "Piso da margem de segurança; o intervalo de poll e a idade da leitura somam.",
       minimum=0, maximum=1800000, needs_restart=True, steps=(30000, 60000, 120000), remote_editable=True),
    _s("GOVERNOR_MAXIMUM_USAGE_PERCENTAGE", "governor", "float", "95.0",
       "Teto geral de uso, para janelas sem teto próprio.", minimum=1.0, maximum=100.0,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_MAX_USAGE_FIVE_HOUR", "governor", "float", "92.0",
       "Teto da janela de 5h, a que produz 'session limit'.", minimum=1.0, maximum=100.0,
       needs_restart=True, steps=(1, 2, 5), remote_editable=True),
    _s("GOVERNOR_MAX_USAGE_SEVEN_DAY", "governor", "float", "97.0",
       "Teto da janela semanal, que custa dias para resetar.", minimum=1.0, maximum=100.0,
       needs_restart=True, steps=(1, 2, 5), remote_editable=True),
    _s("GOVERNOR_USAGE_HYSTERESIS", "governor", "float", "5.0",
       "Quanto o uso precisa cair abaixo do teto para retomar.", minimum=0.0, maximum=50.0,
       needs_restart=True, steps=(1, 2, 5), remote_editable=True),
    _s("GOVERNOR_RESUME_HORIZON_FACTOR", "governor", "float", "3.0",
       "Múltiplo da margem exigido para soltar uma pausa preditiva.",
       minimum=1.0, maximum=20.0, needs_restart=True, remote_editable=True),
    _s("GOVERNOR_PAUSE_MIN_DWELL_MS", "governor", "duration_ms", "120000",
       "Tempo mínimo que uma pausa segura, exceto em reset confirmado.",
       minimum=0, maximum=3600000, needs_restart=True, remote_editable=True),
    _s("GOVERNOR_RESET_MIN_ADVANCE_MS", "governor", "duration_ms", "60000",
       "Quanto `resets_at` precisa avançar para contar como reset. Abaixo disso é jitter.",
       minimum=0, maximum=3600000, needs_restart=True, remote_editable=True),
    _s("GOVERNOR_RESET_MIN_UTILIZATION_DROP", "governor", "float", "20.0",
       "Queda de uso que caracteriza um reset.", minimum=0.0, maximum=100.0,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_BURN_RATE_WINDOW_MS", "governor", "duration_ms", "600000",
       "Janela deslizante da tendência de consumo.", minimum=60000, maximum=7200000,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_MINIMUM_SAMPLES_FOR_PREDICTION", "governor", "int", "3",
       "Amostras mínimas antes de projetar.", minimum=2, maximum=100, needs_restart=True, remote_editable=True),
    _s("GOVERNOR_MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST", "governor", "float", "1.0",
       "Piso do custo estimado por chamada em voo.", minimum=0.0, maximum=50.0,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME", "governor", "float", "50.0",
       "Capacidade livre considerada suficiente.", minimum=0.0, maximum=100.0,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_HEARTBEAT_INTERVAL_MS", "governor", "duration_ms", "900000",
       "Intervalo do aviso de 'ainda pausado'.", minimum=0, maximum=86400000,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_HOOK_WAIT_TIMEOUT_MS", "governor", "duration_ms", "21000000",
       "Teto que a barreira espera antes de desistir.", minimum=1000, maximum=86400000,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_RESET_CHECK_INTERVAL_MS", "governor", "duration_ms", "15000",
       "Frequência com que a barreira reconsulta o estado.", minimum=250, maximum=600000,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_INFLIGHT_TTL_MS", "governor", "duration_ms", "300000",
       "Validade de um marcador de chamada em voo.", minimum=1000, maximum=3600000,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_METRICS_CACHE_TTL_MS", "governor", "duration_ms", "15000",
       "Validade do cache da leitura de uso.", minimum=0, maximum=600000,
       needs_restart=True, remote_editable=True),
    _s("GOVERNOR_METRICS_HTTP_TIMEOUT_MS", "governor", "duration_ms", "12000",
       "Teto da sonda de uso.", minimum=1000, maximum=120000, needs_restart=True, remote_editable=True),
    _s("GOVERNOR_METRICS_FAILOPEN_AFTER_MS", "governor", "duration_ms", "1800000",
       "Tempo sem métricas após o qual uma pausa é liberada.",
       minimum=0, maximum=86400000, sensitivity="critical", needs_restart=True),
    _s("GOVERNOR_STATE_CHANGE_NOTIFICATION_MODE", "governor", "enum", "polling",
       "Como mudanças de estado são propagadas.", choices=("polling",), needs_restart=True, remote_editable=True),
    _s("GOVERNOR_STATE_FILE_PATH", "governor", "path", "state.json",
       "Arquivo de estado do governor."),
    _s("GOVERNOR_CHECKPOINT_PATH", "governor", "path", "checkpoint.json",
       "Checkpoint da sessão pausada."),
    _s("GOVERNOR_LOCK_FILE_PATH", "governor", "path", "monitor.lock",
       "Lock de instância única do daemon."),
    _s("GOVERNOR_LOG_FILE_PATH", "governor", "path", "governor.log", "Log do governor."),
    _s("GOVERNOR_INFLIGHT_DIR_PATH", "governor", "path", "inflight",
       "Diretório dos marcadores de chamada em voo."),
    _s("GOVERNOR_RECOVERY_DIR_PATH", "governor", "path", "recovery",
       "Diretório do journal de recuperação."),

    # ─── Mini App (Arco C) ──────────────────────────────────────────────────────
    # Contrato do arco: com TODAS estas chaves no default, o payload enviado ao Telegram e
    # identico ao de antes do arco. Nenhum valor aqui remove botao, comando ou mensagem do
    # chat — a Mini App so ACRESCENTA uma linha de teclado. Bloco no FIM do inventario porque
    # `config_ui.index_of` usa a posicao da chave como callback_data.
    _s("GATEKEEPER_MINIAPP_ENABLED", "remoto", "bool", "false",
       "Liga a Mini App do Telegram como segunda superfície (o chat continua integral).",
       remote_editable=True, needs_restart=True, essential=True),
    # Critica pelo mesmo motivo de GATEKEEPER_REMOTE: apontar o botao para outra pagina pelo
    # celular e o vetor de phishing mais barato. So CLI.
    _s("GATEKEEPER_MINIAPP_STATIC_URL", "remoto", "text", "",
       "URL HTTPS da página da Mini App. Vazia, tudo segue no chat.",
       sensitivity="critical", needs_restart=True),
    _s("GATEKEEPER_MINIAPP_SURFACE", "remoto", "enum", "chat",
       "Superfície preferida: chat, miniapp ou auto (miniapp quando disponível).",
       choices=_SURFACES, remote_editable=True, essential=True),
    _s("GATEKEEPER_MINIAPP_FLOW_NOTIFY", "remoto", "enum", "inherit",
       "Superfície das notificações do governor e do aviso de plano pronto.",
       choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_STATUS", "remoto", "enum", "inherit",
       "Superfície do /status.", choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_CONFIG", "remoto", "enum", "inherit",
       "Superfície do /config.", choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_PLAN", "remoto", "enum", "inherit",
       "Superfície da leitura e decisão do plano.", choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_QUESTION", "remoto", "enum", "inherit",
       "Superfície do formulário de pergunta de múltipla escolha.",
       choices=_FLOW_SURFACES, remote_editable=True),
    _s("GATEKEEPER_MINIAPP_FLOW_PERMISSION", "remoto", "enum", "inherit",
       "Superfície do pedido de permissão remota (decisão do dono, Arco C).",
       choices=_FLOW_SURFACES, remote_editable=True),
    # Hospedagem/seguranca (frente 2). Todas criticas: nenhuma e ajustavel pelo celular.
    _s("GATEKEEPER_MINIAPP_API_PORT", "remoto", "int", "47831",
       "Porta loopback da API da Mini App (destino fixo do túnel).",
       minimum=1024, maximum=65535, sensitivity="critical", needs_restart=True),
    _s("GATEKEEPER_MINIAPP_API_URL", "remoto", "text", "",
       "URL HTTPS publica da API (hostname estável do túnel). Vazia, usa a URL descoberta do túnel.",
       sensitivity="critical"),
    _s("GATEKEEPER_MINIAPP_TUNNEL", "remoto", "enum", "none",
       "Cliente de túnel que o daemon sobe: none ou cloudflared.",
       choices=_TUNNELS, sensitivity="critical", needs_restart=True),
    # Mesma classe de GATEKEEPER_HYBRID_CONTEXT_TTL: esticar a janela de autenticacao pelo celular
    # e afrouxar a autenticacao.
    _s("GATEKEEPER_MINIAPP_INITDATA_MAX_AGE", "remoto", "duration_s", "3600",
       "Idade máxima do initData aceito pela API.",
       minimum=60, maximum=86400, sensitivity="critical"),
    # Rodada 10. Abrir sessao nova pelo celular e execucao de comando a partir do telefone:
    # liga/desliga e as pastas permitidas so pela CLI, como as demais chaves criticas.
    _s("GATEKEEPER_MINIAPP_SPAWN", "remoto", "bool", "false",
       "Permite abrir uma sessão nova do Claude Code pelo botão + da Mini App.",
       sensitivity="critical"),
    _s("GATEKEEPER_MINIAPP_SPAWN_DIRS", "remoto", "text", "",
       "Pastas extras (separadas por ;) que o botão + pode usar, além das pastas de sessões já vistas.",
       sensitivity="critical"),
    _s("GATEKEEPER_MINIAPP_HIDE_CWD", "remoto", "text", ".claude-mem",
       "Trechos de pasta (separados por ;) cujas sessões não aparecem na Mini App.",
       remote_editable=True),
    _s("GATEKEEPER_MINIAPP_POLL_CAP_S", "remoto", "int", "5",
       "Intervalo do getUpdates enquanto ha um card da Mini App aberto (decisão do dono, C2).",
       minimum=2, maximum=25, sensitivity="critical"),
)

SETTINGS: Dict[str, Setting] = {s.key: s for s in _INVENTORY}


# ─── consulta ────────────────────────────────────────────────────────────────

def editable() -> List[Setting]:
    return [s for s in _INVENTORY if s.remote_editable]


def essentials(*, remote_only: bool = False) -> List[Setting]:
    """As chaves curadas como essenciais, na ordem do inventário.

    `remote_only=True` é o recorte do Telegram: lá só faz sentido oferecer o que o
    canal pode editar; o CLI mostra a curadoria inteira (text/critical inclusos).
    """
    achadas = [s for s in _INVENTORY if s.essential]
    if remote_only:
        achadas = [s for s in achadas if s.remote_editable]
    return achadas


def categories() -> List[str]:
    vistas: List[str] = []
    for s in _INVENTORY:
        if s.category not in vistas:
            vistas.append(s.category)
    return vistas


def by_category(category: str) -> List[Setting]:
    return [s for s in _INVENTORY if s.category == category]


def describe(key: str, lang: str = "en") -> str:
    """Descrição no idioma pedido (fase 4 do plano 2026-08-20).

    O `en` mora num mapa irmão (config_registry_en) para o inventário não inchar;
    ausência de tradução cai no pt — descrição faltando é pior que idioma errado.
    """
    setting = SETTINGS.get(key)
    if setting is None:
        return ""
    if str(lang).lower() == "en":
        try:
            from .config_registry_en import DESCRIPTIONS_EN
            return DESCRIPTIONS_EN.get(key) or setting.description
        except Exception:
            return setting.description
    return setting.description


def search(termo: str) -> List[Setting]:
    alvo = str(termo or "").strip().lower()
    if not alvo:
        return []
    try:
        from .config_registry_en import DESCRIPTIONS_EN
    except Exception:
        DESCRIPTIONS_EN = {}
    return [s for s in _INVENTORY
            if alvo in s.key.lower() or alvo in s.description.lower()
            or alvo in DESCRIPTIONS_EN.get(s.key, "").lower()]


# ─── mascaramento ────────────────────────────────────────────────────────────

def mask(key: str, valor: object) -> str:
    """Valor apresentável. Um segredo nunca volta inteiro daqui.

    Com um valor curto, mostrar "os ultimos 4" seria mostrar o segredo todo, então nada é
    revelado. Vale para log, telemetria e mensagem — o único caminho de leitura é este.
    """
    texto = "" if valor is None else str(valor)
    setting = SETTINGS.get(key)
    if setting is None or setting.sensitivity != "sensitive":
        return texto
    if not texto:
        return "(não definido)"
    if len(texto) <= 8:
        return "•" * 8
    return "…" + texto[-4:]


# ─── validação ───────────────────────────────────────────────────────────────

def validate(key: str, valor: object, *, require_editable: bool = False) -> Tuple[bool, str]:
    """Valida no servidor. A UI esconde o que não é editável, mas quem decide é aqui:
    um `callback_data` forjado tem de ser recusado."""
    setting = SETTINGS.get(key)
    if setting is None:
        return False, f"chave desconhecida: {key}"
    if require_editable and not setting.remote_editable:
        return False, f"{key} nao e editavel remotamente"
    texto = "" if valor is None else str(valor).strip()
    if setting.kind == "bool":
        if texto.lower() in BOOL_TRUE + BOOL_FALSE:
            return True, ""
        return False, f"esperado true/false, recebido {texto!r}"
    if setting.kind == "enum":
        if texto in setting.choices:
            return True, ""
        if key == "GATEKEEPER_AUTO_FLOOR" and texto in _LEGACY_FLOORS:
            return True, ""
        return False, f"valores aceitos: {' | '.join(c or '(vazio)' for c in setting.choices)}"
    # Fase 17 do redesign de UX (Rodada 3): unica chave `text` com validacao de formato -- CSV de
    # backends, cada parte precisa estar na mesma allowlist canonica de GATEKEEPER_BACKEND. Sem
    # isto, o controle novo da Mini App (so allowlist) nao impediria um POST forjado direto na API.
    # Rodada 6: GATEKEEPER_BACKEND_DISABLED e o mesmo formato/dominio, mesma guarda.
    if key in ("GATEKEEPER_BACKEND_CHAIN", "GATEKEEPER_BACKEND_DISABLED"):
        conhecidos = SETTINGS["GATEKEEPER_BACKEND"].choices
        partes = [p.strip() for p in texto.split(",") if p.strip()]
        desconhecidas = [p for p in partes if p not in conhecidos]
        if desconhecidas:
            return False, (f"backend(s) desconhecido(s): {', '.join(desconhecidas)} -- "
                            f"aceitos: {' | '.join(conhecidos)}")
        return True, ""
    if setting.kind in ("int", "duration_s", "duration_ms", "float"):
        try:
            numero = float(texto)
        except (TypeError, ValueError):
            return False, f"esperado numero, recebido {texto!r}"
        if setting.kind != "float" and numero != int(numero):
            return False, f"esperado inteiro, recebido {texto!r}"
        if setting.minimum is not None and numero < setting.minimum:
            return False, f"{texto} fora da faixa ({_faixa(setting)})"
        if setting.maximum is not None and numero > setting.maximum:
            return False, f"{texto} fora da faixa ({_faixa(setting)})"
        return True, ""
    return True, ""


def steps_for(setting: Setting) -> Tuple[int, ...]:
    """Incrementos oferecidos como botão, declarados ou derivados da faixa.

    Declarar 71 tuplas à mão divergiria do inventário na primeira chave nova, e uma chave
    numérica sem botão de ajuste só poderia ser mudada digitando — que é justamente o que este
    caminho não aceita. Onde há afinação manual ela vence; no resto, 2%, 10% e 25% da faixa,
    arredondados para um número redondo.
    """
    if setting.steps:
        return setting.steps
    if setting.kind not in ("int", "float", "duration_s", "duration_ms"):
        return ()
    baixo = 0.0 if setting.minimum is None else float(setting.minimum)
    alto = setting.maximum
    if alto is None:
        return (1, 5, 10)
    amplitude = max(1.0, float(alto) - baixo)
    escolhidos = []
    for fracao in (0.02, 0.10, 0.25):
        passo = _round_nice(amplitude * fracao)
        if passo and passo not in escolhidos:
            escolhidos.append(passo)
    return tuple(escolhidos) or (1,)


def _round_nice(valor: float) -> int:
    """Arredonda para 1, 2, 5 × 10ⁿ — o passo tem de ser um número que se lê num botão."""
    if valor <= 0:
        return 0
    if valor < 1:
        return 1
    escala = 10 ** int(len(str(int(valor))) - 1)
    for multiplo in (1, 2, 5, 10):
        if valor <= multiplo * escala:
            return int(multiplo * escala)
    return int(10 * escala)


def _faixa(setting: Setting) -> str:
    baixo = "-" if setting.minimum is None else _num(setting.minimum)
    alto = "-" if setting.maximum is None else _num(setting.maximum)
    return f"{baixo}–{alto}"


def _num(valor: float) -> str:
    return str(int(valor)) if float(valor) == int(valor) else str(valor)


# ─── origem efetiva ──────────────────────────────────────────────────────────

def _settings_env() -> Dict[str, str]:
    dados = load_json(config_base_dir() / "settings.json", {})
    bloco = dados.get("env") if isinstance(dados, dict) else None
    return {str(k): str(v) for k, v in bloco.items()} if isinstance(bloco, dict) else {}


def _secret_values() -> Dict[str, str]:
    try:
        from .secrets import SecretStore
        return SecretStore().read()
    except Exception:
        return {}


def _read_files() -> Tuple[Dict[str, str], Dict[str, str]]:
    return _settings_env(), _secret_values()


def effective(key: str, *, cwd: str = "",
              files: Optional[Tuple[Dict[str, str], Dict[str, str]]] = None) -> Tuple[str, str]:
    """Valor em vigor e de onde ele vem. `files` evita reler os arquivos a cada chave (`snapshot`).

    A ordem reflete o que foi medido, não o que o docstring de cada leitor promete. O piso é
    o caso especial: o hardener injeta `project_floor` em `_auto_floor` sobrescrevendo a
    sessão, então a política de projeto vence.
    """
    setting = SETTINGS.get(key)
    padrao = setting.default if setting else ""

    if key == "GATEKEEPER_AUTO_FLOOR":
        try:
            from .project_policy import project_floor
            do_projeto = project_floor(cwd or os.getenv("GATEKEEPER_PROJECT_CWD") or None)
        except Exception:
            do_projeto = None
        if do_projeto:
            return str(do_projeto), ".gatekeeper-suite.json"

    if setting is not None and setting.target == "notification-store":
        from .paths import suite_dir
        caminho = suite_dir() / "notifications.json"
        dados = load_json(caminho, {})
        if isinstance(dados, dict) and dados:
            from .notifications import field_of, stored_text
            campo = field_of(key)
            if campo in dados:
                return stored_text(dados[campo]), "notifications.json"

    arquivo, cofre = files or _read_files()
    do_processo = os.environ.get(key)
    segredo = cofre.get(key)
    # `load_secrets_into_environ` copia o cofre para `os.environ` no import de
    # `governor/config.py`, entao um segredo aparece no ambiente do processo sem ter sido
    # exportado por ninguem. Sem está comparacao a origem seria atribuida ao shell.
    if do_processo is not None and segredo and do_processo == segredo and key not in arquivo:
        return segredo, "secret-store"
    if do_processo is not None and do_processo != arquivo.get(key):
        # Exportada no shell: vence o arquivo, e gravar a config nao teria efeito.
        #
        # Exceto quando o valor do ambiente foi o PROPRIO ARQUIVO que o entregou. Numa sessao do
        # Claude Code o bloco `env` do `settings.json` e exportado para os hooks no inicio, entao um
        # valor que diverge do arquivo pode ser apenas a copia velha daquele mesmo arquivo — nao um
        # override de ninguem. Trata-lo como export de shell era o que fazia sua gravacao pelo
        # `/config` ou pelo CLI nao valer ate reiniciar a sessao.
        #
        # O retrato do `SessionStart` e quem distingue os dois casos. Sem retrato, nada muda.
        if not _from_file_env(key, do_processo):
            return do_processo, "process-env"
        return arquivo.get(key, do_processo), "settings.json:env"
    if key in arquivo:
        return arquivo[key], "settings.json:env"
    if segredo:
        return segredo, "secret-store"
    if do_processo is not None:
        return do_processo, "process-env"
    return padrao, "default"


def disabled_backends(*, cwd: str = "") -> frozenset:
    """Backends que o dono desativou (Rodada 6) -- ponto unico de leitura/parse de
    `GATEKEEPER_BACKEND_DISABLED`, pra `gatekeeper.py`, `providers.py` e `plan_review/backends.py`
    nao reimplementarem o mesmo CSV 3 vezes com risco de divergir.

    So devolve nomes que estao mesmo na allowlist canonica -- um valor desconhecido que passou
    (por exemplo, gravado antes de uma migracao) e ignorado aqui em vez de "desativar" um nome
    que nao corresponde a nenhum backend real.
    """
    texto, _origem = effective("GATEKEEPER_BACKEND_DISABLED", cwd=cwd)
    conhecidos = SETTINGS["GATEKEEPER_BACKEND"].choices
    partes = {p.strip() for p in str(texto or "").split(",") if p.strip()}
    return frozenset(partes & set(conhecidos))


def _from_file_env(key: str, value: object) -> bool:
    """O valor do ambiente foi entregue pelo `settings.json` no inicio da sessao?

    Falha na leitura do retrato devolve `False`, que preserva a precedencia antiga — sem saber a
    origem, o lado conservador e continuar respeitando o ambiente.
    """
    try:
        from .env_snapshot import came_from_file
        return came_from_file(key, value)
    except Exception:
        return False


def shadowed_by_process_env(key: str, *,
                            files: Optional[Tuple[Dict[str, str], Dict[str, str]]] = None) -> bool:
    """True quando uma variável do processo impede que a gravação tenha efeito.

    Valor que veio do proprio arquivo NAO sombreia: avisar ali faria a tela dizer "gravar aqui nao
    teria efeito" justamente no caso em que a gravacao passa a valer na proxima chamada.
    """
    do_processo = os.environ.get(key)
    if do_processo is None:
        return False
    arquivo, cofre = files or _read_files()
    if do_processo == cofre.get(key):
        return False       # veio do cofre pelo nosso proprio loader, nao do shell
    if _from_file_env(key, do_processo):
        return False        # e a copia do arquivo, entregue no inicio da sessao
    return do_processo != arquivo.get(key)


def snapshot(*, cwd: str = "") -> List[dict]:
    """Inventário completo, pronto para exibir. Nenhum segredo íntegro sai daqui."""
    linhas = []
    files = _read_files()
    for setting in _INVENTORY:
        valor, origem = effective(setting.key, cwd=cwd, files=files)
        linhas.append({
            "key": setting.key,
            "category": setting.category,
            "kind": setting.kind,
            "value": mask(setting.key, valor),
            "default": mask(setting.key, setting.default),
            "source": origem,
            "editable": setting.remote_editable,
            "needsRestart": setting.needs_restart,
            "sensitivity": setting.sensitivity,
            "target": setting.target,
            "shadowed": shadowed_by_process_env(setting.key, files=files),
            "choices": list(setting.choices),
            "ladder": list(setting.ladder),
            "description": setting.description,
            "minimum": setting.minimum,
            "maximum": setting.maximum,
            "steps": list(steps_for(setting)),
        })
    return linhas
