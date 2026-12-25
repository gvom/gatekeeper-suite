"""Modo live (P11, tópico 15): espelho do terminal no Telegram, 1 mensagem por sessão.

Cada sessão mantém UMA mensagem no chat com o texto mais recente do terminal — a
atualização EDITA a mensagem da própria sessão, nunca a de outra (o requisito duro do
dono é o isolamento por mensagem). O espelho é do TEXTO do assistant + cabeçalhos de
ação (`● Tool(alvo)`); resultado de ferramenta NÃO entra.

Entrega silenciosa: SÓ o `sendMessage` que CRIA (ou recria) a mensagem live leva
`disable_notification=True`. Edições (`editMessageText`) não levam nem exigem o
parâmetro, e nenhum outro sendMessage do projeto é afetado — o transporte/broker
propaga `params` verbatim (medido em broker_server._bot_api), então não há wrapper a
mudar nem default a tocar.

Como todo módulo no caminho do hook: NÃO decide, NÃO bloqueia — o `api` é injetado,
falha vira retorno classificado ("error:*"), nunca exceção para o chamador.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Callable, List, Optional

from .paths import config_base_dir
from .transcript_tail import START, search_tail

BUDGET_CHARS = 3500          # margem sob os 4096 do Telegram (prefixo incluso)
STATE_TTL_S = 24 * 3600.0    # estado de sessão morta some na próxima escrita


def live_dir() -> str:
    return str(config_base_dir() / "gatekeeper-suite" / "live")


def _state_path(sid: str) -> str:
    seguro = "".join(c for c in sid if c.isalnum() or c in "-_")[:64] or "anon"
    return os.path.join(live_dir(), f"{seguro}.json")


def _load_state(sid: str) -> dict:
    try:
        with open(_state_path(sid), encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(sid: str, estado: dict) -> None:
    """Escrita ATÔMICA (tmp + os.replace): leitura rasgada devolvia `{}` e o push
    seguinte CRIAVA uma segunda mensagem live — a órfã congelada que o painel
    flagrou. Corrida residual (Stop e PostToolUse criando ao MESMO tempo, sem
    leitura rasgada no meio) fica documentada: probabilidade baixa, custo = uma
    mensagem duplicada silenciosa; a última gravação vence e o fluxo se recupera."""
    os.makedirs(live_dir(), exist_ok=True)
    destino = _state_path(sid)
    tmp = destino + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(estado, f)
    os.replace(tmp, destino)


def _prune_states(now: float) -> None:
    """Higiene barata: estados de sessões mortas (> TTL) somem na escrita seguinte."""
    try:
        for nome in os.listdir(live_dir()):
            caminho = os.path.join(live_dir(), nome)
            try:
                if now - os.path.getmtime(caminho) > STATE_TTL_S:
                    os.remove(caminho)
            except OSError:
                continue
    except OSError:
        pass


# ─── Liga/desliga (Rodada 10, Fase 5) ───────────────────────────────────────────
# Era um flag global em `live/enabled.json`, apagado pelo `_prune_states` quando passava de 24h
# sem ser regravado. Agora `live_flags.json` na raiz da suíte (fora do prune, no `guard_state`):
#   {"default": bool, "overrides": {sid: bool}}
# `gk live on|off` grava o default e limpa as overrides: liga/desliga TODAS, inclusive as que
# abrirem depois, como antes. A Mini App grava override por sessão.

def flags_path() -> str:
    return str(config_base_dir() / "gatekeeper-suite" / "live_flags.json")


def _legacy_flag() -> Optional[bool]:
    try:
        with open(os.path.join(live_dir(), "enabled.json"), encoding="utf-8") as f:
            return bool(json.load(f).get("enabled"))
    except (OSError, ValueError, AttributeError):
        return None


def load_flags() -> dict:
    try:
        with open(flags_path(), encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        dados = {}
    if not isinstance(dados, dict):
        dados = {}
    overrides = dados.get("overrides")
    return {"default": dados.get("default"),
            "overrides": {str(k): bool(v) for k, v in overrides.items()}
            if isinstance(overrides, dict) else {}}


def _save_flags(dados: dict) -> None:
    from .paths import atomic_write_json
    atomic_write_json(flags_path(), dados, mode=0o600)


def _env_flag() -> Optional[bool]:
    bruto = str(os.environ.get("GATEKEEPER_LIVE") or "").strip().lower()
    if bruto in ("1", "true", "yes", "on"):
        return True
    if bruto in ("0", "false", "no", "off"):
        return False
    return None


def default_enabled() -> bool:
    """Para sessões sem escolha própria. O env vence o arquivo (precedência documentada)."""
    env = _env_flag()
    if env is not None:
        return env
    padrao = load_flags().get("default")
    if padrao is not None:
        return bool(padrao)
    return bool(_legacy_flag())


def session_enabled(sid: str) -> bool:
    """A escolha explícita da sessão (Mini App) vence o default e o env."""
    overrides = load_flags().get("overrides") or {}
    if sid and sid in overrides:
        return bool(overrides[sid])
    return default_enabled()


def set_default(enabled: bool) -> None:
    _save_flags({"default": bool(enabled), "overrides": {}, "ts": time.time()})


def set_session(sid: str, enabled: bool) -> None:
    if not sid or sid in (".", "..") or "/" in sid or "\\" in sid:
        raise ValueError("session_id invalido")
    dados = load_flags()
    dados["overrides"][sid] = bool(enabled)
    if len(dados["overrides"]) > 200:
        for chave in list(dados["overrides"])[:-200]:
            dados["overrides"].pop(chave, None)
    dados["ts"] = time.time()
    _save_flags(dados)


def _same(texto: str) -> str:
    return texto


def _tool_target(entrada: dict, redact: Callable[[str], str] = _same) -> str:
    """Alvo curto para o cabeçalho `● Tool(alvo)` — primeiro campo reconhecível.

    Redige antes de cortar: segredo pela metade não é mais reconhecido como segredo."""
    dados = entrada.get("input")
    if not isinstance(dados, dict):
        return ""
    for campo in ("file_path", "path", "pattern", "url", "command", "description",
                  "query", "skill", "prompt"):
        valor = dados.get(campo)
        if isinstance(valor, str) and valor.strip():
            alvo = redact(valor.strip().splitlines()[0])
            return alvo[:57] + "…" if len(alvo) > 58 else alvo
    return ""


def _tool_result_line(bloco: dict, redact: Callable[[str], str] = _same) -> str:
    """Primeira linha não vazia de um tool_result, curta (só no live da Mini App)."""
    conteudo = bloco.get("content")
    if isinstance(conteudo, list):
        conteudo = "\n".join(str(c.get("text") or "") for c in conteudo
                             if isinstance(c, dict) and c.get("type") == "text")
    for linha in str(conteudo or "").splitlines():
        linha = redact(linha.strip())
        if linha:
            return "  ⎿ " + (linha[:117] + "…" if len(linha) > 118 else linha)
    return ""


def _tail_parts(caminho: str, *, activity: bool, start: int = START,
                redact: Callable[[str], str] = _same) -> List[str]:
    try:
        return search_tail(caminho, lambda bruto: _parts(bruto, activity=activity, redact=redact),
                           start=start)
    except OSError:
        return []


def _subagent_lines(transcript_path: str, *, now: Optional[float] = None,
                    recent_s: float = 600.0, per_agent: int = 4,
                    redact: Callable[[str], str] = _same) -> List[str]:
    """Últimas ferramentas dos subagentes ativos (`<sessao>/subagents/*.jsonl` recentes)."""
    pasta = os.path.join(os.path.splitext(transcript_path)[0], "subagents")
    try:
        nomes = [n for n in os.listdir(pasta) if n.endswith(".jsonl")]
    except OSError:
        return []
    agora = time.time() if now is None else now
    recentes = []
    for nome in nomes:
        caminho = os.path.join(pasta, nome)
        try:
            mtime = os.path.getmtime(caminho)
        except OSError:
            continue
        if agora - mtime <= recent_s:
            recentes.append((mtime, caminho))
    linhas: List[str] = []
    for _mtime, caminho in sorted(recentes)[-3:]:
        ferramentas = [l for l in _tail_parts(caminho, activity=False, start=65_536, redact=redact)
                       if l.startswith("● ")][-per_agent:]
        linhas.extend("  ↳ subagente " + l for l in ferramentas)
    return linhas


def _parts(bruto: str, *, activity: bool, redact: Callable[[str], str] = _same) -> List[str]:
    partes: List[str] = []
    for linha in bruto.splitlines():
        linha = linha.strip()
        if not linha:
            continue
        try:
            entrada = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(entrada, dict):
            continue
        conteudo = (entrada.get("message") or {}).get("content")
        if entrada.get("type") == "user":
            # Resultado de ferramenta: só com `activity`, e só a primeira linha.
            if activity and isinstance(conteudo, list):
                for bloco in conteudo:
                    if isinstance(bloco, dict) and bloco.get("type") == "tool_result":
                        resumo = _tool_result_line(bloco, redact)
                        if resumo:
                            partes.append(resumo)
            continue
        if entrada.get("type") != "assistant":
            continue
        if isinstance(conteudo, str):
            if conteudo.strip():
                partes.append(conteudo.strip())
            continue
        if not isinstance(conteudo, list):
            continue
        for bloco in conteudo:
            if not isinstance(bloco, dict):
                continue
            if bloco.get("type") == "text" and str(bloco.get("text") or "").strip():
                partes.append(str(bloco["text"]).strip())
            elif bloco.get("type") == "tool_use":
                nome = str(bloco.get("name") or "?")
                alvo = _tool_target(bloco, redact)
                partes.append(f"● {nome}({alvo})" if alvo else f"● {nome}()")
    return partes


def render(transcript_path: str, *, budget: int = BUDGET_CHARS,
           redact: Optional[Callable[[str], str]] = None, activity: bool = False) -> str:
    """Texto do exemplo do dono: assistant integral + `● Tool(alvo)`; sem resultados.

    Lê só a CAUDA do transcript e devolve os ÚLTIMOS `budget` chars após o
    redact — o transcript pode conter QUALQUER coisa; redigir ANTES do corte é a
    mesma regra do P09.

    `activity=True` (Rodada 11, só a tela live da Mini App): acrescenta a primeira linha de cada
    resultado de ferramenta e as últimas ferramentas dos subagentes ativos. O chat do Telegram
    chama sem `activity` e recebe exatamente o texto de antes.
    """
    if not transcript_path or not str(transcript_path).lower().endswith(".jsonl"):
        return ""
    partes = _tail_parts(transcript_path, activity=activity, redact=redact or _same)
    if activity:
        partes.extend(_subagent_lines(transcript_path, redact=redact or _same))
    texto = "\n".join(partes).strip()
    if not texto:
        return ""
    if redact is not None:
        texto = redact(texto)
    return texto[-budget:]


def prefix(sid: str, cwd: str, *, clock: Callable[[], float] = time.time) -> str:
    """`🖥 <cwd-curto|sid8> · <hh:mm>` — sempre a primeira linha da mensagem live."""
    curto = os.path.basename(str(cwd or "").rstrip("\\/")) or (sid[:8] or "?")
    hora = time.strftime("%H:%M", time.localtime(clock()))
    return f"🖥 {curto}|{sid[:8] or '?'} · {hora}"


def _descricao(resp: object) -> str:
    if isinstance(resp, dict):
        return str(resp.get("description") or "").lower()
    return ""


def push(sid: str, cabecalho: str, texto: str, api: Callable, chat_id: str, *,
         throttle_s: float = 3.0, timeout_s: int = 2,
         clock: Callable[[], float] = time.time) -> str:
    """Cria/edita a mensagem live DESTA sessão. Devolve a classe do desfecho.

      "sent"              criou (sendMessage, disable_notification=True — SÓ aqui)
      "resent"            mensagem perdida/apagada → recriada, também silenciosa
      "edited"            editMessageText da mensagem própria (SEM o parâmetro)
      "skipped-same"      hash igual: nada mudou, nenhuma chamada
      "skipped-throttle"  dentro da janela de silêncio entre edits
      "error:<classe>"    falha classificada; nunca levanta

    Estado por sessão em `live/<sid>.json` {message_id, hash, ts}: sessão B nunca
    enxerga (nem edita) a mensagem de A.
    """
    if not texto:
        return "skipped-same"
    corpo = f"{cabecalho}\n{texto}" if cabecalho else texto
    corpo = corpo[-4000:]  # cinto: nunca estourar os 4096 do Telegram
    agora = clock()
    estado = _load_state(sid)
    marca = hashlib.sha256(corpo.encode("utf-8", "replace")).hexdigest()[:16]
    if estado.get("hash") == marca:
        return "skipped-same"
    try:
        ts_anterior = float(estado.get("ts") or 0.0)
    except (TypeError, ValueError):
        ts_anterior = 0.0
    if agora - ts_anterior < max(0.0, throttle_s):
        return "skipped-throttle"

    def _criar() -> str:
        # `disable_notification` EXCLUSIVO deste envio (e do reenvio): a mensagem
        # live atualiza o tempo todo e não pode vibrar o bolso do dono a cada tool
        # call. Nenhum outro sendMessage do projeto recebe o parâmetro.
        resp = api("sendMessage", {
            "chat_id": chat_id, "text": corpo, "disable_notification": True,
        }, timeout_s)
        if not (isinstance(resp, dict) and resp.get("ok")):
            return f"error:send({_descricao(resp)[:40] or 'sem-ok'})"
        resultado = resp.get("result") if isinstance(resp.get("result"), dict) else {}
        _save_state(sid, {"message_id": resultado.get("message_id"),
                          "hash": marca, "ts": agora})
        _prune_states(agora)
        return "sent"

    try:
        mid = estado.get("message_id")
        if not mid:
            return _criar()
        resp = api("editMessageText", {
            "chat_id": chat_id, "message_id": mid, "text": corpo,
        }, timeout_s)
        if isinstance(resp, dict) and resp.get("ok"):
            _save_state(sid, {"message_id": mid, "hash": marca, "ts": agora})
            return "edited"
        descricao = _descricao(resp)
        if "not modified" in descricao:
            # Conteúdo idêntico no servidor (hash local perdido): conta como sucesso.
            _save_state(sid, {"message_id": mid, "hash": marca, "ts": agora})
            return "edited"
        if "not found" in descricao or "can't be edited" in descricao \
                or "message to edit" in descricao:
            # Mensagem apagada/perdida: recria — TAMBÉM silenciosa, mesma regra.
            saida = _criar()
            return "resent" if saida == "sent" else saida
        return f"error:edit({descricao[:40] or 'sem-ok'})"
    except Exception as erro:
        return f"error:{type(erro).__name__}"
