"""Instruções permanentes que a suíte injeta no início da sessão.

Existe por um defeito de comportamento, não de código: decisões que precisavam de você eram pedidas
em prosa — um parágrafo terminando em pergunta — e o turno encerrava ali. Do ponto de vista de todo
mecanismo desta suíte, aquele turno estava **concluído**: nenhuma interação registrada, nenhuma
permissão pendente, nenhuma fase esperando. A pergunta existia só no texto, e texto não é estado.

A correção certa é a barata: pedir a decisão pela ferramenta que **cria estado**. `AskUserQuestion`
tem resolução registrada, botão de terminal, encaminhamento remoto e prazo — e o verificador de
encerramento a vê. Um parágrafo não tem nenhuma dessas coisas.

O caminho oposto — deixar o verificador adivinhar se a última mensagem era pergunta — foi recusado de
propósito: procurar "?" transformaria qualquer frase interrogativa em bloqueio, e qualquer pergunta
sem interrogação em conclusão falsa. Instrução na entrada custa uma vez por sessão e não erra.
"""
from __future__ import annotations

TEXTO = (
    "[Gatekeeper Suite] Quando uma decisao do usuario for necessaria para continuar, use a "
    "ferramenta AskUserQuestion. Nao encerre o turno aguardando resposta a uma pergunta feita "
    "somente em texto de prosa: uma pergunta em prosa nao registra estado, ninguem e notificado "
    "por ela e o verificador de encerramento a le como turno concluido. Vale para escolha de "
    "escopo, autorizacao de acao com efeito externo e qualquer bifurcacao em que a resposta mude o "
    "que sera feito."
)



def session_context(session_id: str = "") -> str:
    """Texto para o `additionalContext` do `SessionStart`."""
    if not session_id:
        return TEXTO
    from .i18n import tr
    from .paths import suite_dir
    return TEXTO + " " + tr(
        "Melhoria fora do que foi pedido: nao execute nem pergunte em prosa; registre num comando so para "
        "isso, no maximo tres por pedido e so o que vale a pena: {cli} manifest suggest --session {s} "
        "--title \"<o que seria feito>\" --why \"<motivo>\" --risk <baixo|medio|alto> --effort <tempo>. O dono "
        "decide depois, e a aprovacao chega a voce como pedido dele.",
        "An improvement outside the request: do not do it nor ask about it in prose; record it in a command of "
        "its own, at most three per request and only what is worth it: {cli} manifest suggest --session {s} "
        "--title \"<what would be done>\" --why \"<reason>\" --risk <low|medium|high> --effort <time>. The owner "
        "decides later, and the approval reaches you as their request.",
        cli=f'python "{(suite_dir() / "suite_cli.py").as_posix()}"', s=session_id)
