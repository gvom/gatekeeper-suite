# Programa 2026-08-18 — 15 tópicos em 11 planos independentes

Cada plano roda numa sessão própria, na ordem que o dono quiser. **Regra de ouro:** todo plano
começa pela Etapa 0 (revalidar se o problema ainda existe — outro plano pode tê-lo resolvido).
A sessão executora atualiza o **Registro de Execução** do próprio arquivo E a tabela abaixo.

## Status

| Plano | Tópicos | Tema | Status | Atualizado |
|---|---|---|---|---|
| [P01](P01-cadeia-llm-exaustao-e-open.md) | 1, 2 | Cadeia LLM: exaustão total + piso open decide tudo | **CONCLUÍDO** | 2026-08-18 |
| [P02](P02-autonomo-por-sessao-ux.md) | 3 | Autonômo por sessão: bug real vs TTL/sessões + UX | **CONCLUÍDO** (Etapa 0: bug NÃO reproduz; entregue UX + TTL 5h) | 2026-08-18 |
| [P03](P03-entrega-telegram-confiavel.md) | 4 | Entrega Telegram: expiração/botões/não-chega + 200s | **CONCLUÍDO** | 2026-08-18 |
| [P04](P04-composicao-piso-conteudo-smart-review.md) | 5.1, 6, 13 | Piso×conteúdo×smart review + calibração | CONCLUÍDO | 2026-08-18 |
| [P05](P05-log-diario-permissoes-gc-store.md) | 5.2, 10 | Log diário de permissões + GC do store | pendente | — |
| [P06](P06-teclado-autonomo-sem-allow.md) | 7 | Teclado: estado sem allow, re-edição in-place | pendente | — |
| [P07](P07-config-cli-standalone-avancado.md) | 8-config, 9 | Config: auditoria + CLI standalone + avançado + disable | pendente | — |
| [P08](P08-docs-readme-visual.md) | 8-docs | Docs completas + README visual (SVG/Mermaid) | pendente | — |
| [P09](P09-contexto-no-ask-e-aviso-plano-pronto.md) | 11, 12 | Contexto no AskUserQuestion + aviso de plano pronto | pendente | — |
| [P10](P10-analise-conteudo-grande-map-reduce.md) | 14 | Conteúdo grande: chunking semântico + map-reduce | pendente | — |
| [P11](P11-modo-live.md) | 15 | Modo live: espelho do terminal no Telegram | pendente | — |

Status possíveis: `pendente` · `em execução` · `CONCLUÍDO` · `NÃO REPRODUZ` (Etapa 0 provou já
resolvido) · `bloqueado (motivo)`.

## Ordem recomendada e dependências

Prioridade do dono: P01 → P02 → P03 → P04 → P05 → P06 → P07 → P08 → P09 → P10 → P11.
- **P02 antes de P06** (os dois tocam a mensagem/teclado de permissão).
- **P03 antes de P09 e P11** (features novas em cima de transporte já confiável).
- **P01 antes de P04** (a composição de vereditos muda quando a cadeia mudar).
- **P07 antes de P08** (P08 documenta o CLI/configs que P07 cria).
- P05 e P10 são independentes de tudo; P08 idealmente por último (documenta o que rodou).

## Prompt de execução (colar numa sessão nova, trocando P0X)

```
Leia e execute o plano docs/plans/programa-20260818/P0X-<nome>.md deste repositório
(C:\Users\gvome\Documents\GitHub\gatekeeper-suite). Regras: comece SEMPRE pela Etapa 0 do
arquivo (revalidar se o problema persiste — pode já ter sido resolvido por outro plano);
registre as fases da execução via ExitPlanMode antes de codar; siga o rito DEFINIDO NO
PRÓPRIO ARQUIVO (a composição do painel de revisores varia por plano — P08 usa revisor
único de docs; os demais, painel de 3), com pytest tests/ governor/tests/ + harness
gatekeeper/test_gatekeeper.py verdes e python install.py quando tocar hook; ao terminar,
atualize a seção "Registro de Execução" do próprio arquivo e a linha do plano em
docs/plans/programa-20260818/INDEX.md, e commite tudo.
```

## Contexto herdado (não perder)

- Branch `feat/remote-modes`, 110+ commits à frente do master. Gate da Etapa B APROVADO
  (docs/context/permissoes-remotas-GATE-20260814-02-gate-da-etapa-b.md); triagem pós-gate e
  programa dos 4 itens concluídos (docs/context/permissoes-remotas-SUBGAPS-20260817-01-*).
- Cadeia de backends do dono: `gemini,cerebras,ollama` (restaurada 2026-08-18; cerebras com
  conta sem billing → 402; ollama CPU-only, 22-115s/inferência).
- Rito do projeto: âncoras por rg (nunca linha antiga), diff → painel 3 revisores → consenso →
  guardas por mutação → suíte+harness → install.py se tocar hook → commit.
- Decisões do dono (2026-08-18): autonômo POR SESSÃO com UX clara; piso `open` SEM exceção de
  veto (com log de auditoria); assets em SVG+Mermaid.
