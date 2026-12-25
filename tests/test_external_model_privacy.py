"""Segredo nunca sai para modelo externo, e o cartão mostra a edição (auditoria, A4 e F1)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _pasta in (ROOT, ROOT / "gatekeeper"):
    if str(_pasta) not in sys.path:
        sys.path.insert(0, str(_pasta))

import gatekeeper as qg  # noqa: E402

SEGREDO = "sk-" + "a1B2" * 10  # montado aqui: um literal dispararia a varredura de segredos


def test_todo_chamador_sai_mascarado(monkeypatch):
    enviado = []
    monkeypatch.setattr(qg, "GEMINI_API_KEY", "x")
    monkeypatch.setattr(qg, "_call_openai_compat", lambda _s, user, *a, **k: enviado.append(user) or "{}")
    qg._dispatch_backend("gemini", "sistema", f"chave {SEGREDO}", 5)
    assert SEGREDO not in enviado[0]


def test_previa_mostra_o_que_entra_e_o_que_sai():
    previa = qg._edit_preview({"file_path": "a.py", "old_string": "x = 1", "new_string": f"x = '{SEGREDO}'"})
    assert "-x = 1" in previa and "+x = " in previa
    assert SEGREDO not in previa


def test_previa_de_arquivo_novo_e_vazia():
    assert "+ola" in qg._edit_preview({"content": "ola"})
    assert qg._edit_preview({"file_path": "a.py"}) == ""


def test_revisor_ve_arquivo_novo_inteiro_ate_o_teto():
    corpo = "linha\n" * 800  # 4.800 caracteres: antes saía cortado em 1.200 e era negado pelo corte
    assert "omitidos" not in qg._resolver_edit_excerpt({"content": corpo})
    grande = qg._resolver_edit_excerpt({"content": corpo * 5})
    assert "caracteres omitidos" in grande and len(grande) <= qg._RESOLVER_EDIT_CAP
