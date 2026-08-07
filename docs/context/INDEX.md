# Índice de contexto

Registros de investigação, decisões e dados medidos. Um arquivo por gap.
Ler o registro relevante **antes** de mexer na área que ele cobre.

| Gap | Área | Estado | Registro |
|---|---|---|---|
| GAP-20260726-01 | Ciclo de vida das permissões remotas (Telegram) e migração para o permission relay do Claude Code | executado e implantado; migração pendente de teste manual | [permissoes-remotas-GAP-20260726-01-ciclo-de-vida-e-relay.md](permissoes-remotas-GAP-20260726-01-ciclo-de-vida-e-relay.md) |
| GATE-20260806-01 | Gate manual §1.1 dos modos remotos (`legacy`/`hybrid`) — executado 2026-08-06 | **REPROVADO** 3-3-1 pelo plugin (D1, D4). Sonda depois barrada por política da org (D6). Mas o hook `PermissionRequest` **já entrega o relay em `legacy`** (D7, medido) — o que reabre se a Etapa B é necessária. Etapa A completa e intacta | [permissoes-remotas-GATE-20260806-01-registro-do-gate-manual.md](permissoes-remotas-GATE-20260806-01-registro-do-gate-manual.md) |
| GATE-20260807-02 | Medição do caminho legado — as três perguntas que decidem se as fases 7-13 continuam justificadas | **EXECUTADO** 2026-08-07. O legado entrega o relay para um pedido por vez (D7), mas nao sobrevive a concorrencia: o laco do `remote_ask` pesca sem lease e da 409 consigo mesmo (D8), a segunda sessao silencia a primeira, e o store falha sob disputa no Windows (D9). Revalida a Etapa B por multiplexacao, nao por relay — e sem depender de channels | [permissoes-remotas-GATE-20260807-02-medicao-do-caminho-legado.md](permissoes-remotas-GATE-20260807-02-medicao-do-caminho-legado.md) |
| GATE-20260807-03 | Planilha de coleta — sete fluxos do legado x tres cenarios, mais o log do MCP para decidir D1 | **coleta pendente** (interativa). Instrumentacao pronta: `scripts/medicao_remota.py --preparar\|--relatorio` | [permissoes-remotas-GATE-20260807-03-planilha-de-coleta.md](permissoes-remotas-GATE-20260807-03-planilha-de-coleta.md) |
