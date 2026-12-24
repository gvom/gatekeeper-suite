"""Subcategorias do menu de configuração, **derivadas** em vez de fixadas.

O problema que isto resolve é de navegação: 115 chaves em 7 categorias, e as quatro maiores têm 34,
33, 28 e 10. Com `PAGE_SIZE = 8`, "Modelos" são cinco páginas de botões sem nenhum agrupamento — dá
para paginar, não dá para *encontrar*, e relacionar qual botão edita qual chave fica pior a cada
página.

## Por que derivar e não listar

Uma lista fixa de subcategorias por nome de backend envelheceria no dia em que um backend novo
entrasse: a chave apareceria sem grupo, ou pior, desapareceria da tela. As regras abaixo olham o
**prefixo da chave**, então `GATEKEEPER_<NOVO>_URL` cai em `provedor/<novo>` sem ninguém tocar aqui.
O mesmo vale para múltiplas instâncias do mesmo provedor, se um dia elas existirem com o padrão de
nome correspondente — o agrupamento já as separa; o suporte a múltiplas instâncias em si não existe
hoje e não está sendo inventado.

## O caminho é hierárquico, o `callback_data` não

Subcategoria é um caminho (`provedor/ollama`), e a navegação suporta profundidade arbitrária. Mas o
`callback_data` do Telegram tem **64 bytes**, e o próprio `config_ui` já documenta esse orçamento como
a razão de usar índices globais em vez de nomes. Então o caminho **nunca** viaja no callback: o que
viaja é o índice do grupo num catálogo achatado e ordenado. Profundidade não custa bytes.

## Chave sem regra não desaparece

Cai em `outros`, que é um grupo visível. É a diferença entre "não classifiquei" e "perdi" — e há teste
afirmando que a soma dos grupos é igual ao total de chaves da categoria.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

OTHERS = "outros"

# Provedores conhecidos hoje. A lista existe para o RÓTULO ficar bonito e para `GATEKEEPER_MODEL`
# (que é do Ollama sem dizer no nome) cair no lugar certo — a *derivação* não depende dela.
_PROVIDER_LABELS = {
    "ollama": "Ollama", "gemini": "Gemini", "cerebras": "Cerebras", "custom": "Self-hosted",
    "openai": "OpenAI", "openrouter": "OpenRouter", "hf": "HuggingFace", "claude": "Claude",
    "omniroute": "OmniRoute",
}

# Chaves de backend que não trazem o provedor no nome.
_PROVIDER_ALIASES = {
    "GATEKEEPER_MODEL": "ollama",
    # Nome historico sem o prefixo `GATEKEEPER_` (compartilhado com outras ferramentas).
    "OPENROUTER_API_KEY": "openrouter",
}

# Chaves de cadeia e de circuito: pertencem a `backends` mas não a um provedor.
_CHAIN_KEYS = {
    "GATEKEEPER_BACKEND", "GATEKEEPER_BACKEND_CHAIN", "GATEKEEPER_BACKEND_DISABLED",
    "GATEKEEPER_FALLBACK_BACKEND", "GATEKEEPER_PER_BACKEND_TIMEOUT",
    "GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA", "GATEKEEPER_PER_BACKEND_TIMEOUT_OMNIROUTE",
    "GATEKEEPER_CHAIN_MIN_ATTEMPT",
}

# `(categoria, regex da chave) -> subcategoria`. Primeira que casar vence, então a ordem é o
# desempate — regra mais específica antes.
_RULES: Tuple[Tuple[str, str, str], ...] = (
    # ── guardião ────────────────────────────────────────────────────────────
    ("guardiao", r"^GATEKEEPER_FAILOPEN_", "fail-open"),
    ("guardiao", r"^GATEKEEPER_(SMART_REVIEW|DEEP_INSPECTION|EXTRACT_)", "inspecao"),
    ("guardiao", r"^GATEKEEPER_(EDIT|SUSPICIOUS)_TIMEOUT$", "inspecao"),
    ("guardiao", r"^GATEKEEPER_CONTENT_", "conteudo"),
    ("guardiao", r"^GATEKEEPER_THIRD_PARTY_", "privacidade"),
    ("guardiao", r"^GATEKEEPER_(CACHE_TTL|SESSION_HISTORY|HOOK_BUDGET"
                 r"|ASYNC_MAX_QUIET_S)$", "sessao"),
    ("guardiao", r"^GATEKEEPER_(LOG_ENABLED|INSIDE|REVIEW_CHILD|PROJECT_CWD|SUITE_LAUNCHED_BY)$", "interno"),
    ("guardiao", r"^GATEKEEPER_(TIMEOUT|AUTO_FLOOR|FALLBACK|FALLBACK_ENABLED|DENY_AUTO"
                 r"|PARANOID|CONFIDENCE_MIN|CONFIDENCE_MIN_DENY|QUICK_SCORE_HIGH"
                 r"|JSON_FORMAT)$", "decisao"),
    # ── rede ────────────────────────────────────────────────────────────────
    ("http", r"^GATEKEEPER_(USE_HTTPX|HTTP_STREAMING)$", "transporte"),
    ("http", r"^GATEKEEPER_HTTP_(MAX_RETRIES|BACKOFF_)", "retentativa"),
    ("http", r"TIMEOUT$", "timeouts"),
    # ── limites de uso ──────────────────────────────────────────────────────
    ("governor", r"_(FILE_PATH|DIR_PATH|PATH)$", "arquivos"),
    ("governor", r"^GOVERNOR_(ENABLED|MAXIMUM_USAGE_PERCENTAGE|MAX_USAGE_|USAGE_HYSTERESIS"
                 r"|MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME)", "limiares"),
    ("governor", r"^GOVERNOR_(SAFETY_MARGIN_MS|RESUME_HORIZON_FACTOR|BURN_RATE_WINDOW_MS"
                 r"|MINIMUM_SAMPLES_FOR_PREDICTION|MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST)$",
     "previsao"),
    ("governor", r"^GOVERNOR_(PAUSE_MIN_DWELL_MS|RESET_MIN_|HEARTBEAT_INTERVAL_MS)", "pausa"),
    ("governor", r"^GOVERNOR_(HOOK_WAIT_TIMEOUT_MS|RESET_CHECK_INTERVAL_MS|INFLIGHT_TTL_MS)$",
     "barreira"),
    ("governor", r"^GOVERNOR_(MONITORING_INTERVAL_MS|METRICS_|STATE_CHANGE_NOTIFICATION_MODE)",
     "metricas"),
    # ── remoto ──────────────────────────────────────────────────────────────
    # `remoto` era a categoria pequena que nao valia subdividir: quatro chaves. Com o modo e os
    # cinco ajustes do hibrido sao dez, e dez nao cabe em `PAGE_SIZE = 8`.
    # Arco C: a Mini App e Telegram, entao mora dentro de `remoto`; regra ANTES das demais do
    # bloco por seguranca de ordem (nao colide com HYBRID/REMOTE/LIVE, mas primeira que casa vence).
    # ESC-20260826-01: 14 chaves nao cabem num grupo so (teto de 12). Mesmo padrao de aninhamento
    # de `provedor/<x>`: o topo de `remoto` continua com um unico botao Mini App.
    ("remoto", r"^GATEKEEPER_MINIAPP_FLOW_", "miniapp/fluxos"),
    ("remoto", r"^GATEKEEPER_MINIAPP_(API_PORT|API_URL|TUNNEL|INITDATA_MAX_AGE|POLL_CAP_S)$",
     "miniapp/hospedagem"),
    ("remoto", r"^GATEKEEPER_MINIAPP_", "miniapp/geral"),
    ("remoto", r"^GATEKEEPER_HYBRID_", "hibrido"),
    ("remoto", r"^GATEKEEPER_REMOTE_(TOKEN|CHAT_ID)$", "credenciais"),
    ("remoto", r"^GATEKEEPER_REMOTE(_MODE|_TIMEOUT)?$", "canal"),
    # ETAPA-B Fase 5: comportamento do canal, nao do hibrido — a chave e o opt-in do LEGADO.
    ("remoto", r"^GATEKEEPER_(CLOSE_ON_LOCAL|DUAL_SURFACE)$", "canal"),
    # P11: espelho do terminal (modo live).
    ("remoto", r"^GATEKEEPER_LIVE", "live"),
)

# Rótulos dos grupos. Faltando, o próprio identificador é mostrado — grupo sem rótulo é feio, grupo
# invisível é defeito.
LABELS: Dict[str, Dict[str, str]] = {
    "cadeia": {"pt": "Cadeia e selecao", "en": "Chain and selection"},
    "circuito": {"pt": "Circuito e falhas", "en": "Circuit and failures"},
    "provedor": {"pt": "Por provedor", "en": "By provider"},
    "decisao": {"pt": "Decisao e piso", "en": "Decision and floor"},
    "fail-open": {"pt": "Fail-open", "en": "Fail-open"},
    "inspecao": {"pt": "Inspecao de edicoes", "en": "Edit inspection"},
    "conteudo": {"pt": "Analise de conteudo", "en": "Content analysis"},
    "privacidade": {"pt": "Privacidade", "en": "Privacy"},
    "sessao": {"pt": "Sessao e cache", "en": "Session and cache"},
    "interno": {"pt": "Interno e diagnostico", "en": "Internal and diagnostics"},
    "transporte": {"pt": "Transporte", "en": "Transport"},
    "live": {"pt": "Modo live", "en": "Live mode"},
    "retentativa": {"pt": "Retentativa", "en": "Retry"},
    "timeouts": {"pt": "Prazos", "en": "Timeouts"},
    "limiares": {"pt": "Limiares de uso", "en": "Usage thresholds"},
    "previsao": {"pt": "Previsao e tendencia", "en": "Prediction and trend"},
    "pausa": {"pt": "Pausa e reset", "en": "Pause and reset"},
    "barreira": {"pt": "Barreira", "en": "Barrier"},
    "metricas": {"pt": "Metricas e daemon", "en": "Metrics and daemon"},
    "arquivos": {"pt": "Arquivos de estado", "en": "State files"},
    "canal": {"pt": "Canal e modo", "en": "Channel and mode"},
    "miniapp": {"pt": "Mini App", "en": "Mini App"},
    "geral": {"pt": "Geral", "en": "General"},
    "fluxos": {"pt": "Fluxos", "en": "Flows"},
    "hospedagem": {"pt": "Hospedagem e seguranca", "en": "Hosting and security"},
    "credenciais": {"pt": "Credenciais", "en": "Credentials"},
    "hibrido": {"pt": "Modo hibrido", "en": "Hybrid mode"},
    OTHERS: {"pt": "Outros", "en": "Other"},
}


def _provider_of(key: str) -> Optional[str]:
    """Provedor derivado do prefixo da chave, ou `None`.

    `GATEKEEPER_<PROVEDOR>_<RESTO>` é o padrão. Um provedor novo entra por aqui sem alteração
    nenhuma neste arquivo — é o ponto todo de derivar em vez de listar.
    """
    if key in _PROVIDER_ALIASES:
        return _PROVIDER_ALIASES[key]
    achado = re.match(r"^GATEKEEPER_([A-Z0-9]+(?:_\d+)?)_", key)
    if not achado:
        return None
    candidato = achado.group(1).lower()
    # Prefixos que existem mas não são provedor.
    if candidato in ("http", "remote", "notify", "ui", "content", "smart", "extract", "third",
                     "failopen", "cb", "auto", "deep", "session", "hook", "per", "chain",
                     "quick", "confidence", "suite", "project", "json", "log", "use", "connect",
                     "edit", "suspicious", "autonomous", "cache", "deny", "fallback", "backend",
                     "paranoid", "timeout", "model"):
        return None
    return candidato


def subcategory_for(key: str, category: str) -> str:
    """Caminho da subcategoria (`""` quando a categoria não é subdividida)."""
    if category == "backends":
        if key in _CHAIN_KEYS:
            return "cadeia"
        if key.startswith("GATEKEEPER_CB_"):
            return "circuito"
        provedor = _provider_of(key)
        # Aninhamento: `provedor/ollama`. É a sub-subcategoria pedida, e o custo em `callback_data`
        # é zero porque o caminho não viaja no callback.
        return f"provedor/{provedor}" if provedor else OTHERS
    for categoria, padrao, grupo in _RULES:
        if categoria == category and re.search(padrao, key):
            return grupo
    return OTHERS if category in SUBDIVIDED else ""


# Categorias que ganham navegação em dois níveis. As pequenas ficam de fora de propósito: subdividir
# 4 chaves em grupos de 2 acrescenta um toque e não remove informação nenhuma da tela.
SUBDIVIDED = ("guardiao", "backends", "governor", "http", "remoto")


def label(group: str, *, lang: str = "en") -> str:
    """Rótulo do grupo. Segmento sem rótulo usa o próprio identificador, capitalizado."""
    entrada = LABELS.get(group)
    if entrada:
        return entrada.get(lang) or entrada.get("pt") or group
    provedor = _PROVIDER_LABELS.get(group)
    return provedor or group.replace("-", " ").replace("_", " ").capitalize()


def path_label(path: str, *, lang: str = "en") -> str:
    """Rótulo de um caminho completo, para o título da tela: `Por provedor › Ollama`."""
    return " › ".join(label(seg, lang=lang) for seg in path.split("/") if seg)


def children(paths: List[str], parent: str = "") -> List[str]:
    """Filhos diretos de `parent` num conjunto de caminhos, em ordem estável.

    É o que permite a navegação por níveis sem que o chamador saiba a profundidade: cada tela pede
    os filhos do caminho onde está.
    """
    prefixo = f"{parent}/" if parent else ""
    vistos: List[str] = []
    for caminho in paths:
        if parent and not caminho.startswith(prefixo):
            continue
        resto = caminho[len(prefixo):]
        if not resto:
            continue
        primeiro = resto.split("/", 1)[0]
        filho = f"{prefixo}{primeiro}"
        if filho not in vistos:
            vistos.append(filho)
    return sorted(vistos)


def is_leaf(paths: List[str], path: str) -> bool:
    """`True` quando o caminho não tem filhos — a tela mostra chaves em vez de grupos."""
    return not children(paths, path)
