"""Revisão obrigatória de planos: nada sai do plan mode sem decisão válida.

O ponto de partida é uma medição, não uma suposição: um hook que **quebra** (`exit 1` sem output)
faz o Claude Code **liberar** a ferramenta, anunciando "User has approved your plan" quando ninguém
aprovou nada. Todo caminho de erro daqui tem de imprimir `deny` explicitamente — confiar em código
de saída perde o bloqueio exatamente quando o gate falha.

O que também foi medido, e que dita o desenho:

  * `permissionDecision: deny` bloqueia o `ExitPlanMode`, e `additionalContext` chega ao modelo:
    o canal de correção existe;
  * `allow` + `updatedInput` aprova programaticamente, sem prompt nativo;
  * uma decisão do hook **suprime** o `PermissionRequest` que normalmente segue o `PreToolUse`;
  * o payload traz o plano inteiro e o `planFilePath` absoluto — não é preciso observar arquivo;
  * **não existe `agent_id`** no payload, então o ciclo é identificado por `session_id + prompt_id`.
"""
