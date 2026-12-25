"""Gera `docs/CONFIG_REFERENCE.md` a partir do inventário de configurações.

    python scripts/gen_config_reference.py           grava
    python scripts/gen_config_reference.py --check   só confere (sai 1 se estiver desatualizado)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core.config_help import HELP  # noqa: E402
from suite_core.config_registry import SETTINGS, Setting  # noqa: E402

DESTINO = ROOT / "docs" / "CONFIG_REFERENCE.md"
CATEGORIAS = (
    ("interface", "Interface"), ("guardiao", "Guardião (decisões)"), ("backends", "Modelos e provedores"),
    ("remoto", "Telegram, Mini App e sessões"), ("governor", "Governor (limite de uso)"),
    ("notificacoes", "Notificações"), ("http", "Rede"),
)
_TIPOS = {"bool": "`true` ou `false`", "int": "número inteiro", "float": "número", "text": "texto",
          "path": "caminho", "duration_s": "segundos", "duration_ms": "milissegundos"}


def _valores(s: Setting) -> str:
    if s.choices:
        return ", ".join(f"`{c}`" if c else "(vazio)" for c in s.choices)
    texto = _TIPOS.get(s.kind, s.kind)
    if s.minimum is not None and s.maximum is not None:
        return f"{texto}, de {s.minimum:g} a {s.maximum:g}"
    if s.minimum is not None:
        return f"{texto}, mínimo {s.minimum:g}"
    return f"{texto}, máximo {s.maximum:g}" if s.maximum is not None else texto


def _onde(s: Setting) -> str:
    if s.sensitivity == "sensitive":
        return "só no computador (`gatekeeper-suite configure`); guardada no cofre de segredos"
    return "Telegram, Mini App e computador" if s.remote_editable else "só no computador (`gatekeeper-suite configure`)"


def _efeito(s: Setting) -> str:
    if s.session_frozen:
        return "sessões abertas depois da mudança"
    return "depois de reiniciar o daemon (`gatekeeper-suite governor restart`)" if s.needs_restart else "na hora"


def _bloco(s: Setting) -> str:
    marcas = [m for m, tem in (("essencial", s.essential), ("crítica", s.sensitivity == "critical")) if tem]
    linhas = [f"### `{s.key}`", ""]
    if s.deprecated:
        linhas += [f"**Obsoleta:** use `{s.deprecated}`.", ""]
    linhas += [HELP.get(s.key) or s.description, "",
               f"- **Padrão:** {f'`{s.default}`' if s.default else '(vazio)'}",
               f"- **Valores:** {_valores(s)}", f"- **Onde mudar:** {_onde(s)}", f"- **Vale:** {_efeito(s)}"]
    if marcas:
        linhas.append(f"- **Marcas:** {', '.join(marcas)}")
    return "\n".join(linhas)


def render() -> str:
    chaves = list(SETTINGS.values())
    conhecidas = {c for c, _t in CATEGORIAS}
    grupos = [*CATEGORIAS, *((c, c.capitalize()) for c in sorted({s.category for s in chaves} - conhecidas))]
    partes = [
        "# Referência de configuração",
        "Arquivo gerado por `scripts/gen_config_reference.py`; não edite à mão. Para escolher por objetivo, "
        "leia o [Manual](MANUAL.md).",
        f"São {len(chaves)} chaves. **Essencial**: as que valem a pena conhecer. **Crítica**: muda a segurança ou "
        "o canal de aprovação, e pede confirmação.",
    ]
    for categoria, titulo in grupos:
        itens = [s for s in chaves if s.category == categoria]
        if itens:
            itens.sort(key=lambda s: (bool(s.deprecated), not s.essential, s.key))
            partes += [f"## {titulo}", *(_bloco(s) for s in itens)]
    return "\n\n".join(partes) + "\n"


def main() -> int:
    novo = render()
    atual = DESTINO.read_text(encoding="utf-8") if DESTINO.exists() else ""
    if "--check" in sys.argv[1:]:
        if atual == novo:
            return 0
        print("docs/CONFIG_REFERENCE.md is outdated: run python scripts/gen_config_reference.py")
        return 1
    with DESTINO.open("w", encoding="utf-8", newline="\n") as saida:
        saida.write(novo)
    print(f"{DESTINO.relative_to(ROOT)}: {len(SETTINGS)} settings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
