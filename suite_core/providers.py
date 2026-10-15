"""Provider discovery and credential validation without inference requests.

The probes only call provider model-listing/metadata endpoints. They never submit
source code, prompts, commands, or completion requests, so validation is predictable
and does not intentionally consume inference tokens.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Tuple


@dataclass(frozen=True)
class ProviderProbe:
    backend: str
    configured: bool
    reachable: bool
    latency_ms: Optional[float]
    selected_model: Optional[str]
    selected_available: Optional[bool]
    models: Tuple[str, ...]
    detail: str
    remediation: Optional[str] = None

    def to_dict(self) -> dict:
        value = asdict(self)
        value["models"] = list(self.models)
        return value


@dataclass(frozen=True)
class ProviderSpec:
    backend: str
    credential_key: Optional[str]
    model_key: Optional[str]
    default_model: Optional[str]


SPECS: Dict[str, ProviderSpec] = {
    "ollama": ProviderSpec("ollama", None, "GATEKEEPER_MODEL", "qwen2.5"),
    "gemini": ProviderSpec("gemini", "GATEKEEPER_GEMINI_API_KEY", "GATEKEEPER_GEMINI_MODEL", "gemini-flash-latest"),
    "cerebras": ProviderSpec("cerebras", "GATEKEEPER_CEREBRAS_API_KEY", "GATEKEEPER_CEREBRAS_MODEL", "gpt-oss-120b"),
    "openrouter": ProviderSpec("openrouter", "OPENROUTER_API_KEY", "GATEKEEPER_OPENROUTER_MODEL", None),
    "openai": ProviderSpec("openai", "OPENAI_API_KEY", "GATEKEEPER_OPENAI_MODEL", None),
    "claude": ProviderSpec("claude", "ANTHROPIC_API_KEY", "GATEKEEPER_CLAUDE_MODEL", None),
    "custom": ProviderSpec("custom", "GATEKEEPER_CUSTOM_URL", "GATEKEEPER_CUSTOM_MODEL", None),
    "omniroute": ProviderSpec("omniroute", "GATEKEEPER_OMNIROUTE_API_KEY", "GATEKEEPER_OMNIROUTE_MODEL", "auto"),
}


def configured_chain(env: Mapping[str, str]) -> Tuple[str, ...]:
    raw = str(env.get("GATEKEEPER_BACKEND_CHAIN") or env.get("GATEKEEPER_BACKEND") or "")
    # Rodada 6: backend desativado pelo dono nunca aparece aqui -- health/probe/CLI nao podem
    # mostrar como candidato um backend que a decisao real (gatekeeper.py) ja pula. Le direto do
    # `env` recebido (mesmo estilo do resto desta funcao), nao via config_registry.effective(),
    # pra continuar pura/testavel sem precisar de CLAUDE_CONFIG_DIR.
    desativados = {p.strip().lower() for p in str(env.get("GATEKEEPER_BACKEND_DISABLED") or "").split(",") if p.strip()}
    values: List[str] = []
    for part in raw.split(","):
        backend = part.strip().lower()
        if backend and backend not in values and backend not in desativados:
            values.append(backend)
    return tuple(values)


def _configured(spec: ProviderSpec, env: Mapping[str, str]) -> bool:
    if spec.backend == "ollama":
        return True
    if spec.backend == "custom":
        return bool(str(env.get("GATEKEEPER_CUSTOM_URL") or "").strip())
    if spec.backend == "omniroute":
        # Mesma regra do gatekeeper: a URL basta (padrao local); a chave pode nao ser exigida.
        return bool(str(env.get("GATEKEEPER_OMNIROUTE_URL") or "http://localhost:20128/v1").strip())
    return bool(spec.credential_key and str(env.get(spec.credential_key) or "").strip())


def _selected_model(spec: ProviderSpec, env: Mapping[str, str]) -> Optional[str]:
    if not spec.model_key:
        return None
    value = str(env.get(spec.model_key) or spec.default_model or "").strip()
    return value or None


def _models_endpoint(backend: str, env: Mapping[str, str]) -> Tuple[str, Dict[str, str]]:
    if backend == "ollama":
        base = str(env.get("GATEKEEPER_OLLAMA_URL") or "http://localhost:11434/api/chat")
        parsed = urllib.parse.urlsplit(base)
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/api/tags", "", "")), {}
    if backend == "gemini":
        key = str(env.get("GATEKEEPER_GEMINI_API_KEY") or "")
        query = urllib.parse.urlencode({"key": key, "pageSize": 1000})
        return "https://generativelanguage.googleapis.com/v1beta/models?" + query, {}
    if backend == "cerebras":
        base = str(env.get("GATEKEEPER_CEREBRAS_URL") or "https://api.cerebras.ai/v1").rstrip("/")
        return base + "/models", {"Authorization": "Bearer " + str(env.get("GATEKEEPER_CEREBRAS_API_KEY") or "")}
    if backend == "omniroute":
        base = str(env.get("GATEKEEPER_OMNIROUTE_URL") or "http://localhost:20128/v1").rstrip("/")
        return base + "/models", {"Authorization": "Bearer " + str(env.get("GATEKEEPER_OMNIROUTE_API_KEY") or "")}
    if backend == "openrouter":
        return "https://openrouter.ai/api/v1/models", {"Authorization": "Bearer " + str(env.get("OPENROUTER_API_KEY") or "")}
    if backend == "openai":
        base = str(env.get("GATEKEEPER_OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        return base + "/models", {"Authorization": "Bearer " + str(env.get("OPENAI_API_KEY") or "")}
    if backend == "claude":
        return "https://api.anthropic.com/v1/models?limit=1000", {
            "x-api-key": str(env.get("ANTHROPIC_API_KEY") or ""),
            "anthropic-version": "2023-06-01",
        }
    if backend == "custom":
        base = str(env.get("GATEKEEPER_CUSTOM_URL") or "").rstrip("/")
        # Custom URL can be either a base URL or an explicit chat-completions URL.
        for suffix in ("/chat/completions", "/chat", "/completions"):
            if base.endswith(suffix):
                base = base[: -len(suffix)]
                break
        headers: Dict[str, str] = {}
        api_key = str(env.get("GATEKEEPER_CUSTOM_API_KEY") or "")
        if api_key:
            headers["Authorization"] = "Bearer " + api_key
        return base + "/models", headers
    raise KeyError(backend)


def _extract_models(backend: str, payload: object) -> Tuple[str, ...]:
    if not isinstance(payload, dict):
        return ()
    if backend == "gemini":
        raw = payload.get("models")
        names = [str(item.get("baseModelId") or item.get("name") or "") for item in raw or [] if isinstance(item, dict)]
        return tuple(name.removeprefix("models/") for name in names if name)
    raw = payload.get("models") if backend == "ollama" else payload.get("data")
    names: List[str] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        name = item.get("model") or item.get("name") if backend == "ollama" else item.get("id")
        if name:
            names.append(str(name))
    return tuple(dict.fromkeys(names))


def _request_json(
    url: str,
    headers: Mapping[str, str],
    timeout: float,
    opener: Callable[..., object],
) -> object:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "gatekeeper-suite/2 provider-doctor", **dict(headers)},
    )
    with opener(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def probe_provider(
    backend: str,
    env: Mapping[str, str],
    *,
    timeout: float = 12.0,
    opener: Callable[..., object] = urllib.request.urlopen,
    clock: Callable[[], float] = time.monotonic,
) -> ProviderProbe:
    backend = backend.strip().lower()
    spec = SPECS.get(backend)
    if spec is None:
        return ProviderProbe(backend, False, False, None, None, None, (), "unsupported backend", "Remove it from the chain or add a provider adapter.")
    selected = _selected_model(spec, env)
    configured = _configured(spec, env)
    if not configured:
        needed = spec.credential_key or "provider configuration"
        return ProviderProbe(backend, False, False, None, selected, None, (), f"missing {needed}", "Configure the provider and rerun the check.")
    try:
        url, headers = _models_endpoint(backend, env)
        started = clock()
        payload = _request_json(url, headers, timeout, opener)
        elapsed = max(0.0, (clock() - started) * 1000.0)
        models = _extract_models(backend, payload)
        available = None if not selected or not models else selected in models
        detail = f"reachable; {len(models)} model(s) discovered"
        remediation = None
        if selected and available is False:
            detail += f"; selected model {selected!r} was not returned"
            remediation = "Choose a model returned by `gatekeeper-suite providers models %s`." % backend
        return ProviderProbe(backend, True, True, elapsed, selected, available, models, detail, remediation)
    except urllib.error.HTTPError as exc:
        status = int(getattr(exc, "code", 0) or 0)
        remediation = "Verify the credential, endpoint, and account permissions."
        return ProviderProbe(backend, True, False, None, selected, None, (), f"HTTP {status}", remediation)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        return ProviderProbe(
            backend, True, False, None, selected, None, (),
            f"{type(exc).__name__}: provider could not be queried",
            "Check connectivity and the configured endpoint, then rerun the provider check.",
        )


def probe_chain(
    env: Mapping[str, str],
    *,
    timeout: float = 12.0,
    opener: Callable[..., object] = urllib.request.urlopen,
) -> Tuple[ProviderProbe, ...]:
    return tuple(probe_provider(backend, env, timeout=timeout, opener=opener) for backend in configured_chain(env))
