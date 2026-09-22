"""Adaptador para a cadeia de backends que você já configurou.

**O que isto conserta.** O painel usava só `claude -p` headless: ~US$ 0,42 por chamada, medido, com
o ollama local ocioso ao lado e a cadeia `gemini, cerebras, ollama` ignorada. A "cascata de §14" era
estrutura com um degrau.

**O acoplamento, declarado.** O despachante mora em `gatekeeper.py`, um hook de ~7000 linhas que a
instalação transforma. Importá-lo custa **788ms medidos** e acontece por import tardio, só quando o
painel roda — que leva dezenas de segundos. Não é o que §2.4 proíbe (ela nomeia
`_autonomous_resolve` e o cache de decisões), mas é acoplamento que eu preferia não ter, e por isso
fica isolado neste arquivo em vez de espalhado pelo motor.

**A diferença que importa.** `_dispatch_backend` devolve **string de conteúdo**, não saída
estruturada — não existe `--json-schema` ali. Então o schema vai no prompt e a resposta é extraída
do texto. Isso é mais frágil que o headless, e é exatamente por isso que a validação de
`findings.py` é estrita: resposta que não casa com o schema vira abstenção técnica, nunca aprovação.

Circuito aberto é respeitado: nesta máquina 2 dos 3 backends estão com circuito aberto por quota, e
insistir neles gastaria o prazo do painel em falhas previsíveis.
"""
from __future__ import annotations

import json
from typing import Callable, List, Optional, Sequence, Tuple

from .reviewers import BackendUnavailable, CallResult

_SYSTEM = ("Voce revisa planos de implementacao. Responda SOMENTE com um objeto JSON valido que "
           "case exatamente com o schema fornecido. Sem texto antes, sem texto depois, sem cercas "
           "de codigo.")


def _load_gatekeeper():
    """Import tardio do módulo do hook. ~788ms, pago só quando o painel roda."""
    import importlib
    import os
    import sys

    for candidato in (os.path.join(os.path.expanduser("~"), ".claude", "hooks"),
                      os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   "gatekeeper")):
        if os.path.isdir(candidato) and candidato not in sys.path:
            sys.path.append(candidato)
    return importlib.import_module("gatekeeper")


def active_backends(selected: Optional[Sequence[str]] = None) -> List[str]:
    """Cadeia configurada, sem os que estão com circuito aberto, filtrada pela seleção.

    Circuito aberto significa falha recente conhecida. Tentar de novo gastaria o prazo do painel
    para chegar ao mesmo lugar.

    `selected`:

      * `None`  — nenhuma escolha registrada: usa a cadeia inteira, como sempre fez;
      * `()`    — escolha explícita de nenhum: devolve vazio, e a revisão fica só com o headless;
      * lista   — interseção com a cadeia, **na ordem da cadeia**. A ordem é do guardião porque é
        ela que reflete custo e latência; deixar a seleção reordenar faria a escolha de "quais"
        virar escolha de "em que ordem", que é outra decisão e ninguém pediu.

    Selecionado que não está saudável simplesmente não entra — é o caso "nenhum entre os
    disponíveis", e nele a revisão também cai para o headless.
    """
    try:
        modulo = _load_gatekeeper()
    except Exception:
        return []
    try:
        cadeia = list(modulo._build_backend_chain())
    except Exception:
        return []
    permitidos = None if selected is None else {str(x).strip().lower() for x in selected}
    saudaveis = []
    for backend in cadeia:
        if permitidos is not None and backend.strip().lower() not in permitidos:
            continue
        try:
            if modulo._backend_circuit_is_open(backend):
                continue
        except Exception:
            pass
        saudaveis.append(backend)
    return saudaveis


def extract_json(bruto: str) -> dict:
    """Extrai o objeto JSON de uma resposta em texto.

    Tolera cerca de código e prosa em volta, porque backend sem saída estruturada produz as duas
    coisas. O que **não** faz é adivinhar: se não houver objeto parseável, levanta, e o motor conta
    como abstenção técnica.
    """
    texto = str(bruto or "").strip()
    if texto.startswith("```"):
        partes = texto.split("```")
        texto = max((p for p in partes if p.strip()), key=len, default=texto)
        if texto.lstrip().lower().startswith("json"):
            texto = texto.lstrip()[4:]
    try:
        dados = json.loads(texto)
        if isinstance(dados, dict):
            return dados
    except ValueError:
        pass
    inicio = texto.find("{")
    fim = texto.rfind("}")
    if inicio >= 0 and fim > inicio:
        try:
            dados = json.loads(texto[inicio:fim + 1])
            if isinstance(dados, dict):
                return dados
        except ValueError as erro:
            raise BackendUnavailable(f"resposta nao e JSON: {erro}") from erro
    raise BackendUnavailable("resposta sem objeto JSON")


def make_caller(backend: str, *, dispatch: Optional[Callable] = None) -> Callable:
    """Um caller no formato que o `Panel` espera, para um backend nomeado."""
    def caller(prompt: str, schema: dict, deadline_s: float) -> CallResult:
        despachar = dispatch
        if despachar is None:
            despachar = _load_gatekeeper()._dispatch_backend
        pedido = (f"{prompt}\n\n── Schema obrigatorio da resposta ──\n"
                  f"{json.dumps(schema, ensure_ascii=False)}")
        bruto = despachar(backend, _SYSTEM, pedido, max(1, int(deadline_s)))
        # Custo desconhecido nestes backends: o adaptador nao inventa numero. O teto de custo
        # continua valendo para o headless, e o teto de chamadas vale para todos.
        return CallResult(payload=extract_json(bruto), cost_usd=0.0, backend=backend)

    caller.backend_name = backend
    return caller


def build_callers(*, backends: Optional[Sequence[str]] = None,
                  selected: Optional[Sequence[str]] = None,
                  dispatch: Optional[Callable] = None) -> Tuple[Callable, ...]:
    """Callers para os backends configurados e saudáveis, na ordem da cadeia.

    O headless **não** entra aqui: ele é do `Panel`, que já sabe cobrar o custo dele e respeitar o
    teto. Quem monta a cascata passa `append_headless=True` ao `Panel`, e assim o mais caro
    (~US$ 0,42) fica no fim — rede de segurança, não primeira escolha.
    """
    if backends is not None:
        # Rodada 6: `backends=[...]` explícito pulava active_backends() inteiro -- e com ele, o
        # filtro de backend desativado que active_backends()/_build_backend_chain() já aplicam.
        # "Indisponível pra uso" vale mesmo quando alguém lista o nome explicitamente.
        try:
            from suite_core.config_registry import disabled_backends
            proibidos = disabled_backends()
        except Exception:
            proibidos = frozenset()
        nomes = [b for b in backends if str(b).strip().lower() not in proibidos]
    else:
        nomes = active_backends(selected)
    return tuple(make_caller(nome, dispatch=dispatch) for nome in nomes)
