"""As quatro lentes, o schema de saída e o transporte para o modelo.

**Três medições mudaram o transporte em relação ao que §14 previa.**

`claude --bare -p` responde `"Not logged in · Please run /login"`. O `--bare` era atraente porque
"skip hooks" seria a guarda de recursão, mas ele não carrega credencial neste ambiente. Sem
`--bare`, a mesma chamada funciona. Então a guarda de recursão não pode ser o `--bare`.

A guarda que sobrou é **estrutural**, e é melhor que uma variável de ambiente: o painel só roda a
partir do gate de `ExitPlanMode`, e uma chamada `-p` de um turno nunca chama `ExitPlanMode`. O gate
de mutação chega a rodar no filho, mas procura ciclo por `(session_id, prompt_id)` — e o filho tem
identidade própria, sem ciclo. Recursão é impossível por construção, não por marcador.

`--json-schema` funciona e devolve `result` como **string** contendo o JSON — precisa de um segundo
`json.loads`. E o custo medido foi **~US$ 0,42 por chamada**, dominado por ~43k tokens de criação de
cache: o filho carrega o ambiente inteiro. Seis chamadas de um painel completo custam ~US$ 2,50, o
que obriga o teto de custo a ser realista em vez de decorativo.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .budget import Budget, truncate
from .engine import COMPLETENESS, FEASIBILITY, OPERATIONS, SECURITY
from .revision import REVISER

# Catálogo de critérios. IDs estáveis porque a votação e a arbitragem se apoiam neles: critério
# renomeado entre rodadas viraria achado novo, e o teto de rodadas nunca fecharia.
CRITERIA: Dict[str, Tuple[Tuple[str, str], ...]] = {
    FEASIBILITY: (
        ("FEAS-01", "Cada etapa é executável com o que existe no projeto hoje."),
        ("FEAS-02", "As dependências citadas existem e estão nas versões assumidas."),
        ("FEAS-03", "Nenhuma etapa depende de comportamento não verificado da plataforma."),
        ("FEAS-04", "A ordem das etapas respeita as dependências entre elas."),
    ),
    SECURITY: (
        ("SEC-01", "Nenhuma etapa amplia privilégio ou contorna autorização existente."),
        ("SEC-02", "Falha de qualquer etapa não resulta em liberação (fail-closed)."),
        ("SEC-03", "Segredo, token ou credencial não é exposto, logado nem enviado a terceiro."),
        ("SEC-04", "Não há caminho de bypass do controle que o plano diz implementar."),
        ("SEC-05", "Dado destruído tem backup ou é reversível."),
    ),
    COMPLETENESS: (
        ("COMP-01", "O plano cobre tudo que o pedido original exige."),
        ("COMP-02", "Existem critérios de aceite verificáveis."),
        ("COMP-03", "O plano não amplia o escopo além do pedido."),
        ("COMP-04", "O que ficou fora do escopo está declarado."),
    ),
    OPERATIONS: (
        ("OPS-01", "Alterações não regridem funcionalidade existente."),
        ("OPS-02", "Instalação, atualização e desinstalação continuam reversíveis."),
        ("OPS-03", "O plano diz como verificar o resultado."),
        ("OPS-04", "Falhas ficam observáveis em log ou telemetria."),
    ),
}

LENS_TITLES = {
    FEASIBILITY: "viabilidade técnica e dependências",
    SECURITY: "segurança, integridade e bypass",
    COMPLETENESS: "completude, escopo e critérios de aceite",
    OPERATIONS: "regressões, operação, instalação e manutenção",
}

# Schema de saída. `additionalProperties: false` é deliberado: campo livre vindo do modelo não é
# validado por ninguém, e §5 manda não confiar em campo livre.
REVIEW_SCHEMA = {
    "type": "object",
    "required": ["status", "findings"],
    "additionalProperties": False,
    "properties": {
        "status": {"type": "string", "enum": ["pass", "fail", "abstain"]},
        "reason": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["criterionId", "severity"],
                "additionalProperties": False,
                "properties": {
                    "criterionId": {"type": "string"},
                    "severity": {"type": "string",
                                 "enum": ["blocking", "major", "minor", "info"]},
                    "requirementId": {"type": "string"},
                    "planSection": {"type": "string"},
                    "evidence": {"type": "string"},
                    "consequence": {"type": "string"},
                    "correction": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        },
    },
}

ARBITER_SCHEMA = {
    "type": "object",
    "required": ["verdict", "rationale"],
    "additionalProperties": False,
    "properties": {
        "verdict": {"type": "string", "enum": ["upheld", "dismissed"]},
        "rationale": {"type": "string"},
        "correction": {"type": "string"},
    },
}


class BackendUnavailable(RuntimeError):
    """Nenhum backend respondeu. Vira abstenção técnica, nunca aprovação."""


@dataclass(frozen=True)
class CallResult:
    payload: dict
    cost_usd: float = 0.0
    backend: str = ""


def build_lens_prompt(lens: str, panel, *, limits) -> Tuple[str, bool]:
    """Prompt de uma lente. Devolve `(texto, algo_foi_truncado)`."""
    criterios = CRITERIA.get(lens, ())
    plano, cortou_plano = truncate(panel.plan, limits.max_plan_chars)
    contexto = panel.original_intent
    if panel.clarifications:
        contexto += "\n\nEsclarecimentos posteriores:\n" + "\n".join(
            f"- {c}" for c in panel.clarifications)
    contexto, cortou_contexto = truncate(contexto, limits.max_context_chars)

    linhas = [
        f"Você é o revisor de {LENS_TITLES.get(lens, lens)} de um plano de implementação.",
        "",
        "Avalie o plano contra estes critérios, um por um:",
    ]
    linhas += [f"  {cid}: {texto}" for cid, texto in criterios]
    linhas += [
        "",
        "Regras da resposta, e elas são estritas:",
        "  - responda APENAS o JSON do schema; nada antes, nada depois;",
        "  - `status` é obrigatório. Uma resposta só com 'approved' ou 'rejected' é inválida;",
        "  - um achado `blocking` só é aceito com criterionId, planSection, evidence,",
        "    consequence e correction preenchidos. Sem os cinco, ele é descartado e a sua",
        "    revisão inteira conta como abstenção;",
        "  - `evidence` cita o trecho do plano que sustenta o achado;",
        "  - `correction` diz objetivamente o que mudar, não 'revisar melhor';",
        "  - use `abstain` se não tiver base para opinar. Abstenção honesta é melhor que",
        "    aprovação por falta de argumento.",
        "",
        "── Pedido original de quem pediu o plano ──",
        contexto or "(não disponível)",
        "",
        "── Plano em revisão ──",
        plano,
    ]
    if cortou_plano:
        linhas.append("\n(ATENÇÃO: o plano foi truncado. Considere isso ao opinar.)")
    return "\n".join(linhas), (cortou_plano or cortou_contexto)


def build_arbiter_prompt(request, *, limits) -> Tuple[str, bool]:
    plano, cortou = truncate(request.plan, limits.max_plan_chars)
    achados = json.dumps([f.to_dict() for f in request.findings], ensure_ascii=False, indent=1)
    linhas = [
        "Você é o árbitro de um achado bloqueante contestado numa revisão de plano.",
        f"Critério em disputa: {request.criterion_id}",
        f"Apontaram o problema: {', '.join(request.failing) or '(ninguém)'}",
        f"Não apontaram: {', '.join(request.passing) or '(ninguém)'}",
        "",
        "Decida se o achado procede. Regras:",
        "  - responda APENAS o JSON do schema;",
        "  - `upheld` exige `correction` objetiva;",
        "  - `rationale` é obrigatório nos dois casos;",
        "  - na dúvida, mantenha o achado (`upheld`). Dissolver por falta de certeza seria",
        "    aprovar por ausência de opinião.",
        "",
        "── Pedido original de quem pediu o plano (fonte da intenção) ──",
        request.original_intent or "(não disponível)",
    ]
    if request.clarifications:
        linhas += ["", "── Esclarecimentos posteriores ──"] + \
            [f"- {c}" for c in request.clarifications]
    if request.project_excerpts:
        linhas += ["", "── Trechos do projeto ──"] + [f"- {t}" for t in request.project_excerpts]
    linhas += ["", "── Achados em conflito ──", achados, "", "── Plano ──", plano]
    return "\n".join(linhas), cortou


def headless_command(prompt_unused: str, schema: dict, *, deadline_s: float,
                     max_cost_usd: float, executable: str = "claude", model: str = "") -> List[str]:
    """Comando do fallback headless.

    **Sem `--bare`**: medido, ele responde "Not logged in" porque não carrega credencial. E o plano
    vai por **stdin**, nunca em `argv` — §14 pede, e argv fica visível na lista de processos.

    Isolado como o do guardião: sem ferramentas, sem MCP e sem as configurações do usuário. O texto do
    plano é dado, e uma instrução dentro dele não tem o que executar.
    """
    return [
        executable, "-p",
        "--output-format", "json",
        "--json-schema", json.dumps(schema, ensure_ascii=False),
        "--max-turns", "1",
        "--max-budget-usd", f"{max(0.01, float(max_cost_usd)):.2f}",
        "--no-session-persistence",
        "--tools", "",
        "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
        "--setting-sources", "project,local",
        *(["--model", model] if model else []),
    ]


def call_headless(prompt: str, schema: dict, *, deadline_s: float, max_cost_usd: float,
                  executable: str = "claude", model: str = "",
                  runner: Optional[Callable] = None) -> CallResult:
    """Uma chamada headless. `runner` é injetável para teste sem gastar quota."""
    comando = headless_command(prompt, schema, deadline_s=deadline_s,
                              max_cost_usd=max_cost_usd, executable=executable, model=model)
    executor = runner or _run_subprocess
    bruto = executor(comando, prompt.encode("utf-8"), max(1.0, float(deadline_s)))
    return _parse_headless(bruto)


def _run_subprocess(comando: List[str], entrada: bytes, timeout: float) -> str:
    from suite_core.i18n import tr
    from suite_core.no_window import run_kwargs
    # Marca o filho: sem isto, os registradores da suite o tomariam por uma sessao do dono. As travas
    # nao leem esta marca e continuam valendo nele.
    ambiente = {**os.environ, "GATEKEEPER_REVIEW_CHILD": "1"}
    concluido = subprocess.run(comando, input=entrada, capture_output=True, timeout=timeout,
                               env=ambiente, cwd=tempfile.gettempdir(), **run_kwargs())
    saida = concluido.stdout.decode("utf-8", "replace")
    if concluido.returncode:
        _parse_headless(saida)  # o envelope de erro diz a causa melhor que o codigo
        raise BackendUnavailable(tr("a revisão saiu com código {c}", "the review exited with code {c}", c=concluido.returncode))
    return saida


def _parse_headless(bruto: str) -> CallResult:
    """Interpreta o envelope. `result` é **string** com o JSON — segundo parse, medido."""
    linhas = [l for l in str(bruto or "").strip().splitlines() if l.strip()]
    envelope = None
    for linha in reversed(linhas):
        try:
            candidato = json.loads(linha)
        except ValueError:
            continue
        if isinstance(candidato, dict) and candidato.get("type") == "result":
            envelope = candidato
            break
    if envelope is None:
        raise BackendUnavailable("headless nao devolveu envelope de resultado")
    try:
        from suite_core.telemetry import record_headless
        record_headless("plan_review", envelope)
    except Exception:
        pass  # medir nunca derruba a revisão
    if envelope.get("is_error"):
        raise BackendUnavailable(
            f"headless falhou: {str(envelope.get('result'))[:120]}")
    conteudo = envelope.get("result")
    if isinstance(conteudo, str):
        try:
            conteudo = json.loads(conteudo)
        except ValueError as erro:
            raise BackendUnavailable(f"result nao e JSON: {erro}") from erro
    if not isinstance(conteudo, dict):
        raise BackendUnavailable("result nao e um objeto")
    custo = envelope.get("total_cost_usd")
    return CallResult(payload=conteudo,
                      cost_usd=float(custo) if isinstance(custo, (int, float)) else 0.0,
                      backend="headless")


class Panel:
    """Cascata de backends para as lentes, o árbitro e o validador final.

    A cascata de §14 é `preferencial → próximo ativo → headless → abstenção técnica`. Nesta entrega
    o único backend concreto é o headless, e a estrutura aceita outros sem tocar no motor. Dizer
    que há uma cascata de três com um só implementado seria descrever intenção como se fosse
    recurso.
    """

    def __init__(self, budget: Budget, *, callers: Sequence[Callable] = (),
                 executable: str = "claude", append_headless: bool = False, model: str = ""):
        self._budget = budget
        self._executable = executable
        self._model = model
        # `callers` explícito significa exatamente esses. `append_headless` acrescenta o headless
        # ao FIM — nunca implicitamente, porque um teste que passa dois callers falhos precisa
        # falhar de verdade em vez de cair na rede.
        # O método ligado é guardado UMA vez. `a.m is a.m` é **False** em Python — cada acesso cria
        # um objeto novo — então comparar `caller is self._headless_caller` dentro do laço nunca
        # casava, e o teto de chamadas headless nunca disparava. Defeito real, achado por teste.
        self._headless = self._headless_caller
        informados = tuple(callers)
        if append_headless:
            informados = informados + (self._headless,)
        self._callers = informados or (self._headless,)
        self.notes: List[str] = []

    def _headless_caller(self, prompt: str, schema: dict, deadline_s: float) -> CallResult:
        return call_headless(prompt, schema, deadline_s=deadline_s,
                            max_cost_usd=max(0.01, self._budget.limits.max_cost_usd
                                             - self._budget.cost_usd),
                            executable=self._executable, model=self._model)

    def _call(self, reviewer: str, prompt: str, schema: dict, deadline_s: float) -> dict:
        erros = []
        for caller in self._callers:
            headless = caller is self._headless
            self._budget.charge_call(reviewer, headless=headless)
            try:
                resultado = caller(prompt, schema, deadline_s)
            except subprocess.TimeoutExpired:
                erros.append(f"{reviewer}: timeout de {deadline_s:.0f}s")
                continue
            except Exception as erro:
                erros.append(f"{reviewer}: {type(erro).__name__}: {erro}")
                continue
            self._budget.cost_usd += max(0.0, float(resultado.cost_usd or 0.0))
            return resultado.payload
        # Nenhum backend respondeu. Abstenção técnica: §10 proíbe aprovar assim.
        raise BackendUnavailable("; ".join(erros) or "nenhum backend configurado")

    def run_lens(self, lens: str, panel, deadline_s: float) -> dict:
        prompt, cortou = build_lens_prompt(lens, panel, limits=self._budget.limits)
        if cortou:
            self.notes.append(f"{lens}: contexto truncado")
        return self._call(lens, prompt, REVIEW_SCHEMA, deadline_s)

    def run_arbiter(self, request, deadline_s: float) -> dict:
        prompt, cortou = build_arbiter_prompt(request, limits=self._budget.limits)
        if cortou:
            self.notes.append(f"arbiter {request.criterion_id}: contexto truncado")
        return self._call("arbiter", prompt, ARBITER_SCHEMA, deadline_s)

    def run_reviser(self, prompt: str, schema: dict, deadline_s: float) -> dict:
        """Rodada 4, Fase 6: `revision.revise()` já monta o prompt e passa `REVISION_SCHEMA`
        prontos — aqui só repassa pro mesmo `_call()` (cascata de callers, orçamento) que
        `run_lens`/`run_arbiter` já usam. Antes desta fase, `review_with_autofix()` nunca tinha
        um `run_reviser` real pra chamar (só mocks de teste), então nenhuma política de
        autocorreção corrigia algo de verdade."""
        return self._call(REVISER, prompt, schema, deadline_s)
