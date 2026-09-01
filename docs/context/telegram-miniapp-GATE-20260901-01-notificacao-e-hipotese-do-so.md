# GATE-20260901-01 — Fase 3 do Arco C: botão web_app em notificações + hipótese do SO

**Gap:** ARCO-C-20260825-02 (Fase 3)
**Área:** Telegram Mini App — primeiro consumidor das flags
**Estado:** APROVADO 2026-09-01

## Ambiente
- Página estática: https://glittery-syrniki-9a40a6.netlify.app/ (Netlify Drop, reivindicada)
- Túnel: cloudflared quick tunnel (URLs `*.trycloudflare.com`, rotativas a cada restart do daemon)
- Bot/chat: dono único (chat id mascarado); modos testados: legacy ☑ hybrid ☑

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | SURFACE=chat, notificação real (`RemoteInteractionBridge.notify`, evento `pause`) | texto de sempre, sem botão | Confirmado pelo dono: "veio sem botão (SURFACE=chat)" | ✅ |
| 2 | SURFACE=miniapp, mesma notificação | mesmo texto + 1 botão | Confirmado: "sim chegou" (botão presente) | ✅ |
| 3 | toque no botão | Mini App abre, badge Status | Confirmado: "sim, abriu o mini app" | ✅ |
| 4 | plano pronto (`gatekeeper._notify_plan_ready`, invocado diretamente com evento sintético `ExitPlanMode`) | texto + botão; badge Plano | Confirmado: "chegou 'plano pronto' com botão abrir mini app" | ✅ |
| 5 | legado × híbrido | idem em ambos | Confirmado em `GATEKEEPER_REMOTE_MODE=hybrid` (célula 2) e `=legacy` (reenvio dedicado): "chegou" com botão nos dois modos | ✅ |
| 6 | túnel derrubado (cloudflared morto) + SURFACE=miniapp | botão ainda aparece (auto só na Fase 7); página mostra "Backend indisponível — responda pelo chat" | Confirmado: `miniapp_notify_row` retorna teclado mesmo com túnel morto (`tem_teclado_com_tunel_morto: True`); dono ao abrir a Mini App: "ao abrir exibiu backend indisponivel" | ✅ |

Observação metodológica: as notificações das células 1-2, 4-6 foram disparadas chamando diretamente
o código de produção (`governor.remote.RemoteInteractionBridge.notify` / `gatekeeper._notify_plan_ready`)
em vez de esperar uma pausa real do governor ou um `ExitPlanMode` real — mesmo caminho de código,
mesma Bot API, mesmo chat real; só a origem do gatilho é sintética. Payload e mecanismo idênticos
ao que a suíte automatizada e o uso real produzem.

## Hipótese da pesquisa §6 — notificação do SO abre a Mini App direto?
| Plataforma | Toque na notificação do SO leva a | Conclusão |
|---|---|---|
| Android/iOS (app do dono) | Chat normal do Telegram (confirmado: "abriu o chat normal") | Sem atalho direto |

**Fecha a hipótese como:** **NÃO EXISTE atalho direto — sempre passa pelo chat.** O desenho não depende dela em nenhum caso (P1: o hook síncrono continua sendo o único consumidor da decisão).

## Pendências
- Nenhuma. Túnel restaurado e daemon saudável ao final do gate (`miniapp status`: health OK).
