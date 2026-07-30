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


def session_context() -> str:
    """Texto para o `additionalContext` do `SessionStart`."""
    return TEXTO
