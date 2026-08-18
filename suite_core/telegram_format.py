"""Formatação de mensagem do Telegram: comando completo, dentro de citação expansível.

O comando chegava cortado em 400 caracteres. O limite do Telegram é **4096**, então o corte era
nosso, não da plataforma — e sem o texto inteiro não há como decidir: aprovar um `python - <<'PY'`
cujo corpo você não viu é aprovar no escuro.

`<blockquote expandable>` resolve as duas coisas ao mesmo tempo: o texto vai completo e aparece
recolhido, com um toque para expandir. Sem ele, um heredoc de 3.000 caracteres empurraria os botões
para fora da tela.

## O risco que este módulo tem de neutralizar

Usar `parse_mode=HTML` numa mensagem que hoje vai como texto puro é a parte perigosa: **HTML inválido
faz o Telegram recusar a mensagem inteira**, não só o trecho. Um pedido de permissão que não chega
é um pedido que volta para o terminal — fail-safe, mas perde o canal remoto justamente quando ele
importa. Por isso:

  * o escape é aplicado a tudo que vem de fora (comando, motivo, nomes);
  * quem envia tenta HTML e, se o Telegram recusar, reenvia em texto puro. O `plain_fallback()` daqui
    produz exatamente o formato antigo, então o pior caso é o comportamento de antes.

## Divisão

Acima do limite, o excedente vai em mensagens de continuação **sem teclado**, enviadas ANTES da
principal (P03, 2026-08-18): os botões ficam na mensagem principal, enviada por ÚLTIMO — a última
mensagem é a visível no Telegram, e era nela que faltavam botões. Espalhar botões por várias
mensagens criaria vários caminhos de decisão para o mesmo pedido.
"""
from __future__ import annotations

import html
from typing import List, Optional, Tuple

# Limite real da API. O restante é margem para o cabeçalho, as tags e o aviso de continuação.
TELEGRAM_LIMIT = 4096
SAFETY_MARGIN = 220
# Acima disto o comando vai em continuação em vez de inflar a primeira mensagem. Escolhido para o
# caso comum (heredoc de algumas centenas de linhas) caber inteiro na primeira.
FIRST_BUDGET = TELEGRAM_LIMIT - SAFETY_MARGIN
MAX_CONTINUATIONS = 4


def escape(valor: object) -> str:
    """Escapa para `parse_mode=HTML`. `quote=False` porque `"` é legal fora de atributo."""
    return html.escape(str(valor), quote=False)


def quoted_block(texto: str, *, expandable: bool = True) -> str:
    """Texto em citação, expansível por padrão.

    Já escapado por quem chama? Não: escapa aqui, porque esquecer o escape é o erro que derruba a
    mensagem inteira, e o lugar mais seguro para ele é junto da tag.
    """
    marca = "<blockquote expandable>" if expandable else "<blockquote>"
    return f"{marca}{escape(texto)}</blockquote>"


def _cortar(texto: str, limite: int) -> Tuple[str, str]:
    """`(cabe, resto)` cortando em fronteira de linha quando possível."""
    if len(texto) <= limite:
        return texto, ""
    corte = texto.rfind("\n", 0, limite)
    if corte < limite // 2:
        # Sem quebra de linha útil: corta no limite. Perder a fronteira é melhor que devolver uma
        # primeira mensagem quase vazia.
        corte = limite
    return texto[:corte], texto[corte:].lstrip("\n")


def build_messages(header_lines: List[str], body: str, *,
                   body_label: str = "", continuation_label: str = "continuacao",
                   truncated_label: str = "conteudo omitido",
                   limit: int = TELEGRAM_LIMIT) -> Tuple[str, List[str]]:
    """`(primeira, continuacoes)` em HTML, com o corpo em citação expansível.

    `header_lines` chegam **já** com o escape que quem monta quiser aplicar aos seus próprios
    rótulos; o `body` é escapado aqui, porque é ele que vem de fora.
    """
    cabecalho = "\n".join(l for l in header_lines if l)
    disponivel = max(200, limit - SAFETY_MARGIN - len(cabecalho))
    rotulo = f"{escape(body_label)}\n" if body_label else ""

    corpo = str(body or "")
    if not corpo.strip():
        return cabecalho, []

    # O escape pode até dobrar o tamanho (`&` -> `&amp;`). Orçar pelo texto cru subestimaria, e a
    # mensagem seria recusada pelo tamanho depois de escapada.
    cabe, resto = _cortar(corpo, max(100, disponivel // 2))
    primeira = f"{cabecalho}\n\n{rotulo}{quoted_block(cabe)}" if cabecalho else \
        f"{rotulo}{quoted_block(cabe)}"

    continuacoes: List[str] = []
    while resto and len(continuacoes) < MAX_CONTINUATIONS:
        pedaco, resto = _cortar(resto, max(100, (limit - SAFETY_MARGIN) // 2))
        indice = len(continuacoes) + 1
        continuacoes.append(
            f"<i>{escape(continuation_label)} {indice}</i>\n{quoted_block(pedaco)}")

    if resto:
        # Truncamento DECLARADO, com quanto ficou de fora. Cortar em silêncio faria você decidir
        # sobre um trecho acreditando ter visto o todo — que é o defeito original desta fase.
        continuacoes.append(
            f"<i>{escape(truncated_label)}: {len(resto)} caractere(s)</i>")
    return primeira, continuacoes


def plain_fallback(header_lines: List[str], body: str, *, limit: int = 400) -> str:
    """Formato antigo, texto puro. É o que se envia quando o Telegram recusa o HTML.

    Existe para que a pior falha possível de formatação seja "voltou ao comportamento de antes", e
    não "o pedido de permissão não chegou".
    """
    cabecalho = "\n".join(l for l in header_lines if l)
    corpo = str(body or "")
    if len(corpo) > limit:
        corpo = corpo[:limit] + f"\n... (+{len(str(body)) - limit} caracteres)"
    return f"{cabecalho}\n\n{corpo}" if cabecalho else corpo


def send_with_html(transport, chat_id: str, primary: str, continuations: List[str], *,
                   reply_markup: Optional[dict] = None, timeout: int = 15,
                   plain: Optional[str] = None, log=None) -> Optional[dict]:
    """Envia as continuações PRIMEIRO e a principal (com o teclado) POR ÚLTIMO.

    Ordem invertida em 2026-08-18 (P03, sintoma medido): com o teclado só na primeira
    mensagem, um comando longo fazia as continuações chegarem DEPOIS — e no Telegram a última
    mensagem é a visível, então o dono via "permissão sem botões". Com a principal por último,
    os botões ficam sempre na mensagem visível, e ela é INCONDICIONAL: continuação que falha
    não impede a decisão de chegar.

    Devolve a resposta da mensagem **principal**, cujo `message_id` o resolvedor edita depois.
    """
    def _log(msg):
        if log is not None:
            try:
                log(msg)
            except Exception:
                pass

    for extra in continuations:
        try:
            transport("sendMessage", {"chat_id": chat_id, "text": extra, "parse_mode": "HTML",
                                      "disable_web_page_preview": True}, timeout)
        except Exception as erro:
            _log(f"[REMOTE] continuacao nao enviada: {type(erro).__name__}: {erro}")
            break

    payload = {"chat_id": chat_id, "text": primary, "parse_mode": "HTML",
               "disable_web_page_preview": True}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    try:
        resposta = transport("sendMessage", payload, timeout)
    except Exception as erro:
        resposta = {"ok": False, "description": f"{type(erro).__name__}: {erro}"}

    if not (isinstance(resposta, dict) and resposta.get("ok")):
        _log(f"[REMOTE] HTML recusado ({str(resposta)[:120]}); reenviando em texto puro")
        simples = {"chat_id": chat_id, "text": plain if plain is not None else primary,
                   "disable_web_page_preview": True}
        if reply_markup is not None:
            simples["reply_markup"] = reply_markup
        try:
            return transport("sendMessage", simples, timeout)
        except Exception as erro:
            return {"ok": False, "description": f"{type(erro).__name__}: {erro}"}
    return resposta
