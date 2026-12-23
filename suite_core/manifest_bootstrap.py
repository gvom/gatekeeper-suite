"""Abre o manifesto da execução no instante em que um plano é aprovado.

O problema que isto resolve: o manifesto dependia de o agente **lembrar** de chamar
`ManifestStore.open_run()`. Quando ele esquecia — o caso normal — o verificador de encerramento
encontrava sessão sem manifesto, saía em silêncio por desenho, e o turno terminava com trabalho
planejado pela metade sem que nada reclamasse. Disciplina do agente não é mecanismo.

O ponto de integração é medido, não presumido. Sonda de 29-30/07 sobre `PostToolUse|ExitPlanMode`:

  * o evento **dispara** — tanto na aprovação pelo prompt nativo quanto na aprovação programática
    (`allow` + `updatedInput` do hook), porque em ambos os casos a ferramenta executou;
  * o `tool_response` traz `['filePath', 'isAgent', 'plan']`. O `plan` é o **aprovado**, não o
    apresentado: o Claude Code tem caminho "Approved Plan (edited by user)", e é o texto aprovado
    que chega aqui;
  * `isAgent` distingue agente raiz de subagente;
  * o payload traz `session_id`, `prompt_id`, `cwd` e `transcript_path`. **Não** traz `tool_use_id`,
    o que restringe a identidade da aprovação aos campos abaixo;
  * ele acontece antes da primeira ferramenta de implementação, que é o requisito temporal: o
    manifesto existe antes de haver trabalho para registrar.

Nada de observar `~/.claude/plans` por debounce: um diretório global compartilhado entre sessões não
diz de quem é o plano nem quando ele foi aprovado, e a janela de debounce era palpite.
"""
from __future__ import annotations

import hashlib
import re
from typing import List, Optional

from .i18n import tr
from . import request_items
from .run_manifest import ManifestStore, RunManifest

FASE_PADRAO = "implementacao"

# `## Fase 3 — título`, `### Phase 1: título`, `## Degrau A`, `## Etapa 2`, `## Step 4`.
#
# `(?![a-z])` depois da palavra-chave existe para o PLURAL não virar fase. Sem ele, `## Fases` —
# que é como se escreve o cabeçalho da seção que CONTÉM as fases — casava `fase` e depois lia o
# `s` como identificador, produzindo uma fase fantasma de id e título `fase-s`. Medido: um plano
# com seção `## Fases` e subfases reais abria o manifesto com quatro fases, sendo a primeira um
# fantasma. Ninguém nunca a conclui, então a execução jamais chegaria a `COMPLETED`: ficaria
# tentando retomar o fantasma até bater o teto de ciclos. Vale igual para `Phases`, `Etapas` e
# `Steps`.
_CABECALHO_FASE = re.compile(
    r"^\s{0,3}#{2,4}\s*(?:fase|phase|degrau|etapa|step)(?![a-z])\s*"
    r"([0-9]+(?:\.[0-9]+)?|[a-z](?![a-z]))?\s*[:—–\-]?\s*(.*)$",
    re.IGNORECASE)
_TITULO = re.compile(r"^\s{0,3}#\s+(.+?)\s*$")
_NAO_SLUG = re.compile(r"[^a-z0-9]+")


def _slug(texto: str, reserva: str) -> str:
    limpo = _NAO_SLUG.sub("-", texto.strip().lower()).strip("-")
    return (limpo[:48] or reserva)


def plan_hash(plan: str) -> str:
    """Hash do plano depois de normalizar o que não é conteúdo.

    Espaço à direita e CRLF mudam byte sem mudar plano — deixá-los no hash faria a mesma aprovação
    virar duas identidades diferentes só porque o arquivo passou por outro editor.
    """
    linhas = [linha.rstrip() for linha in str(plan or "").replace("\r\n", "\n").split("\n")]
    corpo = "\n".join(linhas).strip()
    return hashlib.sha256(corpo.encode("utf-8")).hexdigest()


def approval_key(session_id: str, root_agent_id: str, approved_plan_hash: str) -> str:
    """Identidade da APROVAÇÃO. O separador `\\x00` não aparece em nenhum dos campos.

    Sem ele, `("ab", "c")` e `("a", "bc")` produziriam a mesma chave — e duas aprovações distintas
    compartilhando identidade fariam a segunda ser confundida com repetição da primeira.
    """
    bruto = "\x00".join((str(session_id or ""), str(root_agent_id or ""),
                         str(approved_plan_hash or "")))
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


def extract_goal(plan: str) -> str:
    """Primeiro título útil do plano, ou o padrão."""
    for linha in str(plan or "").split("\n")[:40]:
        achado = _TITULO.match(linha)
        if achado:
            titulo = achado.group(1).strip()
            if titulo:
                return titulo[:200]
    for linha in str(plan or "").split("\n"):
        texto = linha.strip()
        if texto and not texto.startswith(("#", "-", "*", ">", "|", "`")):
            return texto[:200]
    return tr("Execução do plano aprovado", "Execution of the approved plan")


def _list_phases(plan: str) -> List[dict]:
    """Plano sem cabecalho de fase: checklist aberto ou, na falta, a unica lista numerada dele.

    Duas listas numeradas ja nao dizem qual e a de tarefas, entao nenhuma vale.
    """
    texto = request_items.without_blocks(plan)
    itens = [m.group(1) for m in re.finditer(r"^ {0,3}[-*+] \[ \] +(\S.*)$", texto, re.MULTILINE)]
    if not itens:
        numerados = re.findall(r"^ {0,3}(\d{1,2})[.)] +(\S.*)$", texto, re.MULTILINE)
        if [int(n) for n, _ in numerados] == list(range(1, len(numerados) + 1)):
            itens = [t for _, t in numerados]
    if not request_items.MIN_ITEMS <= len(itens) <= request_items.MAX_ITEMS:
        return []
    return [{"id": f"item-{i}", "title": t.strip(" *_`")[:200]} for i, t in enumerate(itens, 1)]


def extract_phases(plan: str) -> List[dict]:
    """Fases a partir de cabeçalhos explícitos de fase; sem eles, da lista de tarefas; senão, uma só.

    Deliberadamente conservador: transformar todo `##` do plano em fase produziria "Contexto",
    "Riscos" e "Verificação" como trabalho a fazer, e aí o verificador passaria a exigir conclusão
    de seções que nunca foram tarefa. Uma fase única honesta vale mais que cinco inventadas.

    Nenhuma LLM é chamada aqui. O manifesto tem de conseguir abrir mesmo sem rede, sem crédito e sem
    backend — abrir o manifesto não pode depender do que ele existe para vigiar.
    """
    fases: List[dict] = []
    vistos: set = set()
    for linha in str(plan or "").split("\n"):
        achado = _CABECALHO_FASE.match(linha)
        if not achado:
            continue
        numero, titulo = (achado.group(1) or "").strip(), (achado.group(2) or "").strip()
        if not numero and not titulo:
            continue
        rotulo = f"fase-{numero}" if numero else ""
        identificador = _slug(rotulo or titulo, f"fase-{len(fases) + 1}")
        if identificador in vistos:
            # Cabeçalho repetido (menção numa lista, por exemplo) não vira segunda fase.
            continue
        vistos.add(identificador)
        fases.append({"id": identificador, "title": (titulo or rotulo or identificador)[:200]})
    return fases or _list_phases(plan) or [{"id": FASE_PADRAO, "title": tr("Implementação do plano aprovado",
                                                "Implementation of the approved plan")}]


def bootstrap(payload: dict, *, store: Optional[ManifestStore] = None) -> str:
    """Abre o manifesto para a aprovação descrita no payload. Devolve resumo para telemetria.

    Idempotente pela chave da aprovação: o mesmo evento chegando duas vezes reconhece o manifesto
    que já existe e não escreve nada. Nunca zera fases, nunca apaga testes, nunca reabre fase
    concluída — a comparação acontece antes de qualquer escrita.
    """
    if not isinstance(payload, dict):
        return "payload invalido"
    resposta = payload.get("tool_response")
    if not isinstance(resposta, dict):
        return "sem tool_response: nada a abrir"
    if resposta.get("isAgent"):
        # O manifesto é da execução do agente raiz. Abrir um para plano de subagente faria o
        # verificador de encerramento cobrar do turno principal fases que pertencem a outro.
        return "plano de subagente: manifesto pertence ao agente raiz"
    plano = resposta.get("plan")
    if not plano:
        return "tool_response sem plano"
    sessao = str(payload.get("session_id") or "")
    if not sessao:
        return "sem session_id: manifesto e indexado por sessao"

    chave = approval_key(sessao, str(payload.get("prompt_id") or ""), plan_hash(str(plano)))
    loja = store if store is not None else ManifestStore()
    atual: Optional[RunManifest] = loja.load(sessao)
    if atual is not None and atual.approval_key == chave:
        return f"ja aberto: {len(atual.phases)} fase(s), chave {chave[:12]}"

    fases = extract_phases(str(plano))
    manifesto = loja.open_run(
        session_id=sessao, goal=extract_goal(str(plano)),
        plan_path=str(resposta.get("filePath") or ""),
        phases=fases, planned_tests=(), acceptance=(), approval_key=chave)
    return (f"aberto: {len(manifesto.phases)} fase(s) "
            f"({', '.join(f.id for f in manifesto.phases[:6])}) chave {chave[:12]}")


_CONTINUE = re.compile(r"\s*(?:continue|continuar|continua|prossiga|prosseguir|segue|siga|pode continuar|go on|"
                       r"proceed|keep going)\s*[.!]*\s*", re.IGNORECASE)


def resume(session_id: str, *, store: Optional[ManifestStore] = None) -> None:
    """O dono mandou seguir: as devolucoes voltam a valer e parar de novo volta a avisar."""
    loja = store if store is not None else ManifestStore()
    atual = loja.load(session_id)
    if atual is None:
        return
    for chave in ("BLOCKED", "FAILED", "PENDING_AFTER_RESUME"):
        if chave in atual.notified:
            loja.release_notification(session_id, chave)
    loja.clear_stall(session_id)


def on_prompt(payload: dict, *, store: Optional[ManifestStore] = None) -> str:
    """Pedido novo: invalida o veredito anterior e, se for uma lista, abre o controle dos itens.

    Devolve o texto para o agente, ou vazio. Um plano aprovado em andamento nunca e substituido.
    """
    from . import session_outcome
    from .i18n import tr
    from .paths import suite_dir
    sessao, pedido = str(payload.get("session_id") or ""), payload.get("prompt")
    if not sessao or not isinstance(pedido, str):
        return ""
    if pedido.lstrip().startswith("<"):
        return ""  # aviso do harness, nao fala do dono
    from .stopped_card import close_for
    session_outcome.note_prompt(sessao)
    try:
        from . import session_history
        session_history.note(payload)
    except OSError:
        pass  # o historico e so consulta: o pedido do dono segue
    close_for(sessao)
    loja = store if store is not None else ManifestStore()
    if _CONTINUE.fullmatch(pedido):
        resume(sessao, store=loja)
        return ""
    itens = request_items.extract(pedido)
    aberto = loja.open_request(sessao, itens) if itens else None
    if aberto is None:
        return ""
    cli = f'python "{(suite_dir() / "suite_cli.py").as_posix()}" manifest phase'
    return tr(
        "[Gatekeeper Suite] Este pedido tem {n} itens, e o encerramento confere um por um:\n{lista}\n"
        "Ao terminar cada item, registre num comando só para isso: {cli} <id> done --session {s} "
        "--evidence <arquivo alterado, commit ou comando que prova>. Depois da última edição de código, rode a "
        "verificação do projeto. Item que não é tarefa: {cli} <id> skipped --session {s} --reason <motivo>.",
        "[Gatekeeper Suite] This request has {n} items, and the turn end checks them one by one:\n{lista}\n"
        "When you finish an item, record it in a command of its own: {cli} <id> done --session {s} "
        "--evidence <changed file, commit or command that proves it>. After the last code edit, run the project's "
        "checks. An item that is not a task: {cli} <id> skipped --session {s} --reason <why>.",
        n=len(aberto.phases), lista="\n".join(f"- {f.id}: {f.title}" for f in aberto.phases), cli=cli, s=sessao)
