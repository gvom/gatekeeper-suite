"""O que o dono pediu nesta sessao, lido do transcript (GATE-20261223-06, item 3).

So entra texto digitado por humano. Mensagem de par, notificacao de tarefa, resumo de compactacao
e saida de ferramenta tambem chegam como `user` no `.jsonl` e ficam de fora: quem define o escopo
do trabalho e o dono. Plano e manifesto nunca autorizam nada; servem de contexto para a analise.
"""
from __future__ import annotations

import json
import os
import re
from typing import List, Sequence, Tuple

MAX_REQUESTS = 5
_CHUNK = 2_097_152
_MAX_SCAN = 8 * _CHUNK

_SYSTEM_PREFIX = ("<task-notification", "<system-reminder", "Another Claude session sent",
                  "<bash-", "<local-command", "[Request interrupted", "[Image:",
                  "This session is being continued from a previous conversation")
_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)
_COMMAND_TAG = re.compile(r"<command-(?:message|name|args)>.*?</command-(?:message|name|args)>", re.DOTALL)
_REMINDER = re.compile(r"<system-reminder[^>]*>.*?</system-reminder>", re.DOTALL)
_PASTED = re.compile(r"<pasted_content[^>]*>.*?(?:</pasted_content[^>]*>|\Z)", re.DOTALL)
_FILLER = re.compile(
    r"^(?:(?:ok|sim|yes|certo|beleza|pode|por favor|please)[\s,.!]*)*"
    r"(?:continu\w*|prossig\w*|segu\w*|sig\w*|retom\w*|resume|go on|go ahead|proceed|keep going)?"
    r"(?:\s+(?:de onde parou|em frente|a tarefa|o trabalho|from where you (?:left off|stopped)|working))?"
    r"[\s.!]*$", re.IGNORECASE)

_ART = r"(?:(?:um|uma|o|a|os|as|the|an)\s+)?"
_MANDA = r"(?:fa[cç]a|fa[cç]am|d[eê]|execute|realize|use|rode|do|run|perform)"
_INFINITIVO = r"(?:fazer|dar|executar|realizar|usar|rodar|faz)"
# (como comeca, o que faz). Ordem direta: substantivo solto ("o merge que fiz") nao e pedido.
_OBJETO = {
    "merge": r"\s+" + _ART + r"(?:\w+\s+)?merge\b",
    "force": r"\s+" + _ART + r"(?:push\s+(?:com\s+|with\s+)?(?:--)?for(?:ce|[cç]ado)|force[- ]push)",
    "deploy": r"\s+" + _ART + r"(?:deploy|release|rollback|publica[cç][aã]o)\b",
    "protected": r"\s+" + _ART + r"(?:commit\s+e\s+)?(?:push|commit)\b",
}
_VERBO = {  # kind: (imperativo, infinitivo)
    "merge": (r"(?:mescle|mescla|mergeie|mergeia|merge(?=\s+(?:o|os|the|pr|prs|#|\d)))\b", r"(?:mesclar|mergear)\b"),
    "force": (r"force[- ]push\b", r"(?!)"),
    "delete": (r"(?:delete|apague|apaga|exclua|remova|remove)\b", r"(?:deletar|apagar|excluir|remover)\b"),
    "deploy": (r"(?:publique|publica|publish|implante|dispare|lance|deploy)\b", r"(?:publicar|implantar|disparar|lan[cç]ar)\b"),
    "protected": (r"(?:suba|envie|mande|publique|push)\b", r"(?:subir|enviar|mandar|publicar)\b"),
}
_ANTES = (r"(?:(?:e|and|then|ent[aã]o|depois|em seguida|por fim|no final|ao final|no fim|agora|tamb[eé]m|por favor"
          r"|please|ok|sim|certo|finally|now|pode|podem|voc[eê]s? podem?|you can|quero que|preciso que|quero|voc[eê])\s+)*")


def _orders(kind: str, clausula: str) -> List[int]:
    """Posicoes logo apos cada ordem da oracao: no comeco dela, ou ligada por "e" a outra ordem."""
    imperativo, infinitivo = _VERBO[kind]
    objeto = _OBJETO.get(kind)
    manda = f"(?:{imperativo}" + (f"|{_MANDA}{objeto}" if objeto else "") + ")"
    deseja = f"(?:{infinitivo}" + (f"|{_INFINITIVO}{objeto}" if objeto else "") + ")"
    achados = [m.end() for m in re.finditer(rf"^\s*{_ANTES}(?:{manda}|{deseja})", clausula, re.IGNORECASE)]
    achados += [m.end() for m in re.finditer(rf"\b(?:e|and|then)\s+(?:depois\s+|then\s+)?{_MANDA}{objeto}",
                                             clausula, re.IGNORECASE)] if objeto else []
    # "corrigir X e fazer Y": lista de tarefas. "O bot corrigiu e fez" nao comeca por infinitivo.
    if re.match(rf"\s*{_ANTES}\w+(?:ar|er|ir|or|por)\b", clausula, re.IGNORECASE):
        achados += [m.end() for m in re.finditer(rf"\be\s+{deseja}", clausula, re.IGNORECASE)]
    return achados


# A ordem depende de algo, ou e relato: quem decide e o dono, na hora.
_CONDICAO = re.compile(r"\b(?:antes|se|if|quando|when|depois que|ap[oó]s|at[eé]|until|caso|unless|before|after|tentou"
                       r"|como|how|por ?que|why|quem|s[oó]|only|avise|pergunte|confirme|talvez|maybe"
                       r"|once|assim que|desde que|contanto|depois de|as long as|provided|as soon as"
                       r"|amanh[aã]|tomorrow|later|mais tarde)\b", re.IGNORECASE)
_AO_TERMINAR = re.compile(r"\b(?:quando|assim que|depois que|when|once|after)\s+(?:voc[eê]\s+|tudo\s+|you(?:'re| are)?\s+)?"
                          r"(?:terminar|acabar|concluir|finalizar|estiver pronto|done|finish\w*)\b", re.IGNORECASE)
_CANCELA = re.compile(r"\b(?:cancel\w*|pare|parem|espera|espere|aguarde|segura|desist\w+|stop|wait|hold on|ainda n[aã]o"
                      r"|deix[ae]\s+(?:como|aberto|aberta|assim|quieto|pra l[aá])|leave it"
                      r"|n[aã]o\s+(?:fa[cç]a|precisa|quero|mexa)(?:\s+(?:mais|isso|nada|ainda))*\s*(?:$|[.,!;]))",
                      re.IGNORECASE)
# O que vem entre "apague" e o nome: so a palavra que diz que o alvo e uma referencia do git.
_REF_NOMEADA = re.compile(r"\s+(?:(?:a|o|as|os|the|essa|esta|minha|my)\s+)?(?:branch(?:es)?|tags?|ramos?|releases?|repo\w*)"
                          r"\s+(?:remot[ao]s?\s+)?((?:[\w./-]+)(?:(?:\s*,\s*|\s+(?:e|and)\s+)[\w./-]+)*)", re.IGNORECASE)
_NOMES = {"merge": r"merge|mescl\w+", "force": r"force|for[cç]ad\w+", "delete": r"delet\w+|apag\w+|exclu\w+|remov\w+",
          "deploy": r"deploy\w*|public\w+|publi\w+|release|implant\w+", "protected": r"push|sub[ai]\w*|envi\w+|publi\w+"}
_NEGA = re.compile(r"\b(?:n[aã]o|nunca|jamais|evit\w+|exceto|don'?t|do not|never|without|avoid|sem\s+(?:fazer|dar|usar)"
                   r"|sem(?=\s+(?:merge|force|push|deploy))|no(?=\s+(?:merge|force|push|deploy)))\b", re.IGNORECASE)
# "nao, sob hipotese alguma, faca push": o trecho entre virgulas nao separa a negacao da ordem.
_APOSTO = re.compile(r",\s*(?:under|for|at|in|by|please|sob|de|em|por|pelo|at[eé]|ainda|agora)\b[^,.;!?\n]{0,40},",
                     re.IGNORECASE)
_NAO_E_PEDIDO =re.compile(r"(?:conflitos?\s+(?:de|do|no)\s+merge|merge\s+conflicts?|p[oó]s-merge"
                           r"|merge\s+request|release\s+notes)", re.IGNORECASE)
# Entre a ordem e a branch, estas palavras dizem que a branch e outra coisa que nao o destino.
_NAO_DESTINO = re.compile(r"\b(?:prs?|pull\s+requests?|contra|against|base|from|partir|compar\w+|desde)\b", re.IGNORECASE)
_CLAUSULA = re.compile(r"(?<=[^\d\W])\.(?=\s|$)|[;\n!]|,\s|(?<=\d)\.\s|\bmas\b|\bbut\b")
# "PRs 12 e 13" sim; "PR 12 e rode os 40 testes" cita so o 12.
_PR_NUMERO = re.compile(r"(?:\b(?:prs?|pull\s+requests?|mrs?)\s*#?|#)\s*(\d+(?:\s*(?:,|e|and|&)\s*#?\d+)*)", re.IGNORECASE)
_RECUSA = re.compile(r"^\W*(?:n[aã]o|no)\s*[,.!]|\b(?:n[aã]o|not)\s*$", re.IGNORECASE)
_PR_CITADO = re.compile(r"\b(?:prs?|pull\s+requests?|mrs?)\b", re.IGNORECASE)


def _text(entrada: dict) -> str:
    conteudo = (entrada.get("message") or {}).get("content")
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        return "\n".join(str(b.get("text") or "") for b in conteudo
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


def human_request(entrada: object) -> str:
    """Texto do pedido, ou '' quando a entrada nao e um pedido digitado pelo dono."""
    if not isinstance(entrada, dict) or entrada.get("type") != "user":
        return ""
    if entrada.get("isMeta") or entrada.get("isCompactSummary") or entrada.get("isSidechain"):
        return ""
    origem = entrada.get("origin")
    if isinstance(origem, dict) and origem.get("kind") not in (None, "human"):
        return ""
    if entrada.get("promptSource") == "system":
        return ""
    bruto = _REMINDER.sub("", _text(entrada)).strip()
    if bruto.startswith(_SYSTEM_PREFIX):
        return ""
    args = " ".join(_ARGS.findall(bruto)).strip()
    texto = "\n".join(p for p in (_COMMAND_TAG.sub("", bruto).strip(), args) if p)
    return "" if _FILLER.match(texto) else texto


def recent_requests(transcript_path: str, limit: int = MAX_REQUESTS) -> Tuple[str, ...]:
    """Ultimos pedidos do dono, do mais novo para o mais antigo. Falha de leitura devolve ()."""
    if not str(transcript_path or "").lower().endswith(".jsonl"):
        return ()
    achados: List[str] = []
    try:
        with open(transcript_path, "rb") as f:
            pos = f.seek(0, os.SEEK_END)
            fim, resto = pos, b""
            while pos > 0 and fim - pos < _MAX_SCAN and len(achados) < limit:
                passo = min(_CHUNK, pos)
                pos -= passo
                f.seek(pos)
                linhas = (f.read(passo) + resto).split(b"\n")
                resto = linhas.pop(0) if pos > 0 else b""
                for linha in reversed(linhas):
                    # Filtro barato antes do json: a maior parte do arquivo e ferramenta e blob.
                    if b'"user"' not in linha or b'"type":"tool_result"' in linha:
                        continue
                    try:
                        texto = human_request(json.loads(linha.decode("utf-8", "replace")))
                    except ValueError:
                        continue
                    if texto:
                        achados.append(texto)
                        if len(achados) >= limit:
                            break
    except OSError:
        return ()
    return tuple(achados)


def _own_words(texto: str) -> str:
    return _PASTED.sub(" ", texto)


def cites_ticket(requests: Sequence[str], key: str) -> bool:
    padrao = re.compile(r"(?<![\w-])%s(?![\w-])" % re.escape(key), re.IGNORECASE)
    return bool(key) and any(padrao.search(_own_words(r)) for r in requests)


def _clauses(texto: str) -> List[str]:
    """Oracoes do pedido, sem perguntas nem frases condicionais ("faca o merge so depois que...")."""
    saida: List[str] = []
    for frase in re.split(r"(?<=\?)|(?<=[.!;])\s|\n", texto):
        if frase and not frase.rstrip().endswith("?"):
            condicional = _CONDICAO.search(_AO_TERMINAR.sub(" ", frase)) is not None
            saida += [c for c in _CLAUSULA.split(frase) if c and c.strip() and not condicional]
    return saida


def _names(clausula: str, alvo: str) -> bool:
    return bool(alvo) and re.search(
        rf"(?<![\w/.-]){re.escape(alvo)}(?![\w/-])", clausula, re.IGNORECASE) is not None


def _covers(kind: str, clausula: str, fim: int, alvos: Sequence[str]) -> bool:
    """A oracao cita o que o comando vai afetar?"""
    if kind == "merge":
        numeros = set(re.findall(r"\d+", " ".join(alvos)))
        citados = {n for lista in _PR_NUMERO.findall(clausula) for n in re.findall(r"\d+", lista)}
        return numeros <= citados and bool(numeros) if citados else bool(_PR_CITADO.search(clausula))
    if not alvos:
        return False
    if kind == "delete":
        ref = _REF_NOMEADA.match(clausula, fim)
        return ref is not None and all(_names(ref.group(1), a) for a in alvos)
    if kind == "protected":
        return all(any(not _NAO_DESTINO.search(clausula[fim:m.start()])
                       for m in re.finditer(
                           rf"\b(?:n[ao]|para?(?:\s+[ao])?|pra|em|in|to|on)\s+(?:branch\s+)?{re.escape(a)}(?![\w/-])",
                           clausula, re.IGNORECASE) if m.start() >= fim - 1) for a in alvos)
    return all(_names(clausula, a) for a in alvos)


def asks_for(requests: Sequence[str], kind: str, target: str = "") -> bool:
    """O dono mandou fazer isto, neste alvo? Exige ordem direta e o alvo na mesma oracao.

    Negacao em qualquer pedido recente vence. `unknown` nunca e pedido: ninguem sabe o que faz.
    """
    if kind not in _VERBO:
        return False
    alvos = [a for a in str(target or "").split() if a]
    pediu = False
    for r in requests:  # do mais novo para o mais antigo
        texto = _NAO_E_PEDIDO.sub(" ", _own_words(r)).replace("`", "")
        for clausula in _CLAUSULA.split(_APOSTO.sub(" ", texto)):
            nega = _NEGA.search(clausula or "")
            if nega and re.search(rf"\b(?:{_NOMES[kind]})\b", clausula[nega.start():], re.IGNORECASE):
                return False
        agora = any(_covers(kind, c, fim, alvos) for c in _clauses(texto) for fim in _orders(kind, c)
                    if not _RECUSA.search(c))
        pediu = pediu or agora
        if not agora and (_CANCELA.search(texto) or _RECUSA.search(texto)):
            break  # "espera, cancela isso": o que veio antes deixou de valer
    return pediu
