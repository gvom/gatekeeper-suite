"""O que a sessao fez de verdade desde a abertura da execucao, lido do transcript (GATE-20261223-14).

O transcript e gravado pelo Claude Code e protegido contra escrita pelo guardiao: vale como fato,
ao contrario do que o agente declara. Nao exige hook novo nem sofre com hook atrasado.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterator, Tuple

from .work_checks import CODE, read_shell

_EDITORES = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
_SHELLS = ("Bash", "PowerShell")
_AVISO = re.compile(r"<tool-use-id>([\w-]+)</tool-use-id>.*?<status>(\w+)</status>", re.DOTALL)
_SAIU_MAL = re.compile(r"exit code [1-9]|\bfailed\b", re.IGNORECASE)


@dataclass(frozen=True)
class RunEvidence:
    readable: bool = False
    edited: Tuple[str, ...] = ()        # caminhos normalizados
    last_code_edit: float = 0.0
    last_check: float = 0.0             # ultima verificacao que terminou sem erro
    commands: Tuple[str, ...] = ()      # comandos que terminaram sem erro
    seen: Tuple[str, ...] = ()          # arquivos so lidos: prova de pedido de analise
    commits: int = 0
    actions: int = 0
    commit_ids: Tuple[str, ...] = ()    # os que o git informou ao criar

    def unverified_edit(self) -> bool:
        """Codigo mudou e nada foi verificado depois."""
        return self.last_code_edit > 0 and self.last_check < self.last_code_edit

    def touched(self, caminho: str) -> bool:
        return _has(self.edited, caminho)

    def saw(self, caminho: str) -> bool:
        return _has(self.seen, caminho)

    def ran(self, texto: str) -> bool:
        alvo = " ".join(str(texto).split())
        return len(alvo) >= 6 and any(alvo in c for c in self.commands)


def normal(caminho: str) -> str:
    return str(caminho or "").replace("\\", "/").rstrip("/").lower()


def _has(caminhos: Tuple[str, ...], caminho: str) -> bool:
    alvo = normal(caminho)
    return any(e == alvo or e.endswith("/" + alvo.lstrip("./")) for e in caminhos)


def _instante(bruto: object) -> float:
    try:
        lido = datetime.fromisoformat(str(bruto).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    return (lido if lido.tzinfo else lido.replace(tzinfo=timezone.utc)).timestamp()


def _arquivos(transcript: Path, desde: float) -> Iterator[Path]:
    yield transcript
    for sub in (transcript.with_suffix("") / "subagents").rglob("*.jsonl"):
        try:
            if sub.stat().st_mtime >= desde:
                yield sub
        except OSError:
            continue


def _blocos(arquivo: Path, desde: float) -> Iterator[Tuple[float, dict]]:
    with open(arquivo, encoding="utf-8", errors="replace") as leitor:
        for linha in leitor:
            aviso = '"queue-operation"' in linha and "<tool-use-id>" in linha
            if not aviso and '"tool_use"' not in linha and '"tool_result"' not in linha:
                continue
            try:
                dados = json.loads(linha)
            except ValueError:
                continue
            quando = _instante(dados.get("timestamp"))
            if aviso and dados.get("type") == "queue-operation" and quando >= desde:
                yield quando, {"type": "aviso", "text": str(dados.get("content") or "")}
                continue
            conteudo = (dados.get("message") or {}).get("content")
            if quando < desde or not isinstance(conteudo, list):
                continue
            for bloco in conteudo:
                if isinstance(bloco, dict):
                    yield quando, bloco


def _texto(bloco: dict) -> str:
    conteudo = bloco.get("content")
    if isinstance(conteudo, list):
        conteudo = "\n".join(str(b.get("text") or "") for b in conteudo if isinstance(b, dict))
    return str(conteudo or "")[-4000:]


def scan(transcript_path: str, since: float) -> RunEvidence:
    """Le o transcript e os dos subagentes. Ilegivel vira `readable=False`, nunca "nada foi feito"."""
    transcript = Path(str(transcript_path or ""))
    if not transcript_path or not transcript.is_file():
        return RunEvidence()
    abertas: Dict[str, dict] = {}
    editados, comandos, lidos = [], [], []
    edicao = verificacao = 0.0
    commits, criados = 0, []
    feitos = set()      # acoes distintas: repetir o mesmo comando nao e progresso
    fundo: Dict[str, str] = {}
    try:
        for arquivo in _arquivos(transcript, since):
            for quando, bloco in _blocos(arquivo, since):
                if bloco.get("type") == "tool_use":
                    abertas[str(bloco.get("id"))] = bloco
                    continue
                if bloco.get("type") == "aviso":
                    # Comando em segundo plano: so conta quando o Claude Code avisa que terminou bem.
                    achado = _AVISO.search(bloco["text"])
                    comando = fundo.pop(achado.group(1), "") if achado else ""
                    fim = bloco["text"][-400:]
                    if comando and achado.group(2) == "completed" and not _SAIU_MAL.search(fim):
                        if read_shell(comando).checks:
                            verificacao = max(verificacao, quando)
                    continue
                uso = abertas.pop(str(bloco.get("tool_use_id")), None) if bloco.get("type") == "tool_result" else None
                if uso is None or bloco.get("is_error"):
                    continue
                nome, entrada = str(uso.get("name")), uso.get("input") or {}
                if nome in _EDITORES:
                    caminho = str(entrada.get(_EDITORES[nome]) or "")
                    editados.append(normal(caminho))
                    feitos.add(str(uso.get("id")))
                    if CODE.search(caminho):
                        edicao = max(edicao, quando)
                elif nome == "Read":
                    lidos.append(normal(str(entrada.get("file_path") or "")))
                elif nome.startswith("mcp__"):
                    comandos.append(f"{nome} {json.dumps(entrada, ensure_ascii=False)}"[:2000])
                    feitos.add(comandos[-1])
                elif nome in _SHELLS:
                    comando = str(entrada.get("command") or "")
                    trabalho = read_shell(comando, _texto(bloco))
                    if trabalho.evidence:
                        comandos.append(trabalho.evidence)
                    if trabalho.changes:
                        feitos.add(comando)
                    if trabalho.code_edits:
                        editados.extend(normal(e) for e in trabalho.code_edits)
                        edicao = max(edicao, quando)
                    commits += trabalho.commits
                    criados.extend(trabalho.commit_ids)
                    if entrada.get("run_in_background"):
                        fundo[str(uso.get("id"))] = comando
                    elif trabalho.checks:
                        verificacao = max(verificacao, quando)
    except OSError:
        return RunEvidence()
    return RunEvidence(True, tuple(dict.fromkeys(editados)), edicao, verificacao, tuple(comandos),
                       tuple(dict.fromkeys(lidos)), commits, len(feitos), tuple(criados))
