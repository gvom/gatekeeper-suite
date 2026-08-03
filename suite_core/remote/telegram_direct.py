"""Chamada direta à Bot API do Telegram — a implementação que o modo legado usa.

É a cópia canônica do transporte que vivia em `gatekeeper._tg_api`. Continua compartilhada, e não
exclusiva do legado: no híbrido é o **broker** que a usa, porque alguém tem de falar com o Telegram
de verdade. O que muda entre os modos é *quem* chama, não *como*. Por isso este módulo não consulta
o modo: se consultasse, o broker teria de mentir sobre o próprio modo para conseguir chamar.

## O contrato: erro HTTP é dado, falha de transporte é exceção

Devolve sempre um `dict`. Quando o Telegram responde com 4xx/5xx, o corpo dele é o retorno —
`ok`, `error_code`, `description`, `parameters` — porque é isso que distingue um sucesso
idempotente (`message is not modified`) de um irrecuperável (`message to edit not found`) de um
`429` com `retry_after` de um `409` de outro poller no mesmo token. Sem o corpo, todas essas
respostas viram "deu erro" e o chamador não tem como agir sobre nenhuma.

Falha de **transporte** é o oposto e continua levantando: DNS que não resolve, conexão recusada,
socket estourado. Não houve resposta, logo não há corpo, e apagar a diferença entre "o Telegram
recusou" e "a rede caiu" tiraria do log a única informação útil desse caso.

Deliberadamente **não** usa `_http_post_json_urllib` nem equivalente da camada de LLM. Aquela
camada levanta para a cadeia de fallback escolher o próximo backend; esta devolve para o chamador
ler o corpo. São contratos opostos, e compartilhar uma implementação entre eles já custou um
defeito: enquanto durou, `retry_after` era ignorado, o `409` não encerrava o laço de polling e a
varredura retentava para sempre uma mensagem que a Bot API já dissera não ser editável.

## O teto de tempo de parede só serve a método idempotente

O `timeout` do `urlopen` é por operação de socket, e o `getaddrinfo` roda fora dele: medido, um
`timeout=2` retornou em 59,2s contra um servidor lento. Onde a latência é visível para o usuário,
`wall_clock` é o que limita de fato.

Estourar o teto significa **desfecho desconhecido**, não "não aconteceu": a requisição segue viva
numa thread daemon e pode completar logo depois do `join`. `classify_telegram_response` devolve
`TG_UNKNOWN` justamente por isso. Então usar `wall_clock` com `sendMessage` e retentar duplica
mensagem no chat; com `editMessageText` e `editMessageReplyMarkup`, que é onde ele é usado hoje,
retentar é inofensivo.

O corpo é serializado **antes** de a thread subir. Serializar lá dentro faria a thread órfã ler o
dict do chamador depois que ele já retornou — e um chamador que reaproveite o dict para a tentativa
seguinte veria `RuntimeError: dictionary changed size during iteration` numa thread cujo erro
ninguém mais lê.

## O token vem do chamador, e é obrigatório

Não é lido do ambiente aqui. O guardião mantém `REMOTE_TOKEN` como constante de módulo congelada no
import, e é ela que os testes substituem — ler `os.environ` por dentro tornaria essa substituição
inerte e faria este módulo divergir da única fonte que o resto do projeto usa.

Sem default: um token vazio monta `https://api.telegram.org/bot/<metodo>`, o Telegram responde 404,
a classificação diz `TG_UNKNOWN` e o laço de polling fica repetindo de segundo em segundo até o
prazo. Erro de configuração que se manifesta como lentidão é pior que erro de configuração que se
manifesta como erro.
"""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

API_BASE = "https://api.telegram.org"

# Classes de desfecho. Os valores são os mesmos de `gatekeeper.TG_*` — são comparados entre
# módulos, e há teste de paridade que falha se as duas cópias divergirem.
TG_OK = "ok"
TG_BENIGN = "benign"
TG_TERMINAL = "terminal"
TG_RETRY = "retry"
TG_CONFLICT = "conflict"
TG_UNKNOWN = "unknown"

# Descrição das recusas locais — as que não vêm do Telegram. Prefixo `local:` para o log
# distinguir de uma resposta do servidor.
#
# Classificam como `unknown`, e **não** como `terminal`, apesar de retentar não consertar
# configuração. Medido nos dois lugares que importam: nos laços de polling
# (`gatekeeper.py:7059`, `:6524`) `terminal` e `unknown` caem no mesmo `sleep(1); continue`, então
# `terminal` não compraria nada; em `_remote_ask_expire` (`:6098`) `terminal` vira
# `ASK_UNRECOVERABLE`, que é podado e nunca mais tentado — um `.env` gravado em CRLF queimaria o
# store inteiro numa passada e deixaria os teclados vivos no chat, irrecuperáveis.
#
# Erro de configuração é global e reversível; `terminal` neste vocabulário significa "esta
# mensagem morreu". O laço quente que uma recusa local provoca é real e o conserto pertence ao
# laço — um ramo que reconheça recusa local e desista —, não à classificação.
LOCAL_BAD_TOKEN = "local: bot token ausente ou com formato invalido"
LOCAL_BAD_METHOD = "local: nome de metodo invalido"

# `message is not modified` é sucesso: a mensagem já está como se queria.
BENIGN_MARKS = ("message is not modified",)
# Irrecuperáveis: nenhuma retentativa muda o resultado, e insistir mantém a entrada na fila de
# limpeza para sempre.
TERMINAL_MARKS = (
    "message to edit not found", "message_id_invalid", "message can't be edited",
    "message to delete not found", "chat not found", "bot was blocked by the user",
)

# Um token de bot é `<digitos>:<segredo>`. A validação aqui não é de autenticidade — é de forma,
# para que o valor não escape do componente de caminho da URL.
_TOKEN_OK = re.compile(r"^[A-Za-z0-9_:.-]+\Z")
# O outro componente de caminho. Validar o token e deixar o vizinho aberto no mesmo f-string
# seria meia proteção: `"getMe?chat_id=1"` injeta query, `"../../x"` sai do prefixo.
_METHOD_OK = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,31}\Z")


def classify_telegram_response(response: Any) -> Tuple[str, float]:
    """Classifica a resposta em `(classe, segundos de espera sugeridos)`.

    Aceita qualquer coisa: um `None` vindo de um chamador distraído classifica como desconhecido em
    vez de levantar dentro de um hook de permissão.
    """
    if not isinstance(response, dict):
        return TG_UNKNOWN, 0.0
    if response.get("ok"):
        return TG_OK, 0.0
    code = response.get("error_code")
    desc = str(response.get("description") or "").lower()
    if any(marca in desc for marca in BENIGN_MARKS):
        return TG_BENIGN, 0.0
    if code == 429:
        try:
            espera = float((response.get("parameters") or {}).get("retry_after") or 1.0)
        except (TypeError, ValueError):
            espera = 1.0
        return TG_RETRY, max(0.0, espera)
    if code == 409:
        return TG_CONFLICT, 0.0
    if any(marca in desc for marca in TERMINAL_MARKS):
        return TG_TERMINAL, 0.0
    return TG_UNKNOWN, 0.0


def _body(raw: str) -> Dict[str, Any]:
    """JSON do corpo, ou `{}`. Corpo não-JSON acontece: página de erro de proxy, HTML de gateway."""
    try:
        parsed = json.loads(raw)
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _para_a_api(params: Any) -> Any:
    """Remove campos do protocolo local antes de a requisição sair.

    `_consumer` é acrescentado pelo despacho para o broker saber de quem é o cursor. Ele nunca
    pode chegar ao Telegram — seria um parâmetro inventado num servidor de terceiro. A garantia
    fica aqui, no último ponto antes da rede, e não só no chamador.

    Filtra só o nível de cima, que é onde o despacho escreve. Não é saneamento de payload de
    origem desconhecida: no dia em que o broker encaminhar um corpo que recebeu de fora, a
    validação disso pertence a ele, que sabe o que aceitou. Prometer aqui uma limpeza recursiva
    que não existe seria pior que não prometer nada.
    """
    if not isinstance(params, dict):
        return params
    return {k: v for k, v in params.items() if not str(k).startswith("_")}


def direct_telegram_api(method: str, params: dict, timeout: int, *,
                        wall_clock: Optional[float] = None,
                        token: str) -> Dict[str, Any]:
    """Chama `method` na Bot API e devolve sempre um dict. Ver o contrato no topo do módulo."""
    limpo = str(token or "").strip()
    if not limpo or not _TOKEN_OK.match(limpo):
        # Token com espaço, quebra de linha ou byte de controle faz `http.client` levantar
        # `InvalidURL` — que NÃO é `OSError`, escapa da função e leva a URL inteira, com o token,
        # na mensagem. Um `.env` gravado em CRLF no Windows basta para chegar aqui.
        return {"ok": False, "error_code": None, "description": LOCAL_BAD_TOKEN}
    if not _METHOD_OK.match(str(method or "")):
        return {"ok": False, "error_code": None, "description": LOCAL_BAD_METHOD}

    url = f"{API_BASE}/bot{limpo}/{method}"
    corpo = json.dumps(_para_a_api(params)).encode("utf-8")

    def _call() -> Dict[str, Any]:
        req = urllib.request.Request(
            url, data=corpo, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return _body(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            try:
                raw = e.read().decode("utf-8", errors="replace")
            except Exception:
                raw = ""
            resposta = _body(raw)
            resposta.setdefault("ok", False)
            resposta.setdefault("error_code", getattr(e, "code", None))
            # `str(HTTPError)` e `'HTTP Error 400: Bad Request'` — sem a URL, logo sem o token.
            resposta.setdefault("description", str(e))
            return resposta

    if not wall_clock or wall_clock <= 0:
        return _call()

    caixa: Dict[str, Any] = {}

    def _runner() -> None:
        try:
            caixa["r"] = _call()
        except Exception as e:      # noqa: BLE001 — reerguida no chamador, ver abaixo
            caixa["e"] = e

    fio = threading.Thread(target=_runner, daemon=True)
    fio.start()
    fio.join(wall_clock)
    if "r" in caixa:
        return caixa["r"]
    if "e" in caixa:
        # A exceção é do transporte e pertence ao chamador, não a esta thread.
        raise caixa["e"]
    return {"ok": False, "error_code": None,
            "description": f"local wall-clock ceiling of {wall_clock}s exceeded"}
