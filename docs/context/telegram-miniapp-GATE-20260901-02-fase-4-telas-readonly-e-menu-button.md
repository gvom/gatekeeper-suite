# GATE-20260901-02 — Fase 4 do Arco C: telas read-only, Menu Button, isolamento

**Gap:** ARCO-C-20260825-02 (Fase 4)
**Área:** Telegram Mini App — `GET /status`, `GET /config` read-only, Menu Button, home do `/config`
**Estado:** APROVADO 2026-09-01

## Ambiente
- Página estática: https://glittery-syrniki-9a40a6.netlify.app/ (republicada com `screens_read.js`)
- Túnel: cloudflared quick tunnel (`https://royal-niagara-church-teeth.trycloudflare.com` no momento do gate)
- Bot/chat: dono único; `GATEKEEPER_MINIAPP_ENABLED`/`SURFACE` alternados durante o gate

## Células
| # | Cenário | Esperado | Observado | OK |
|---|---|---|---|---|
| 1 | Republicar página com `screens_read.js` | `screens_read.js` responde 200, referenciado no HTML após `app.js` | Confirmado via `curl` (200) e ordem dos `<script>` no HTML publicado | ✅ |
| 2 | Menu Button `ENABLED=false` → restart | menu padrão de comandos | Dono confirmou: "sim, voltou ao padrão" | ✅ |
| 3 | Menu Button `ENABLED=true` + `SURFACE=miniapp` → restart | botão vira "Mini App" | Dono confirmou: "sim, botão já é 'Mini App'" (persistia de teste anterior; revalidado após o ciclo off→on) | ✅ |
| 4 | `/config` no chat, `SURFACE=miniapp` | home com Essenciais + botão + categorias; tocar abre tela de config real | Dono: "mandei, apareceu o menu no dentro do chat corretamente"; ao tocar: "abriu, mostrando as configurações" | ✅ |
| 5 | `/status` no chat | texto completo + botão; tocar abre tela de status real | Dono: "mandei, chegou com o botão"; ao tocar: "abriu, mostrando status da sessão" | ✅ |
| 6 | Isolamento (`user.id` alheio → 404/`uid_mismatch`) | página mostra "Backend indisponível"; log sem id | Não testado com segunda conta real — aceito pela cobertura automatizada (`tests/test_miniapp_api_server.py::test_outro_usuario_e_404`, `test_log_nunca_contem_initdata_nem_token`), decisão do dono | ✅ (via suíte) |

## Pendências
- Nenhuma bloqueante. Isolamento com segunda conta Telegram real fica como validação futura opcional, não bloqueante (mecanismo já coberto por teste automatizado que exercita HMAC + binding de `user_id`).
