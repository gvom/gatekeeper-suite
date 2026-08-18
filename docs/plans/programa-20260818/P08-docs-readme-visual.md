# P08 — Docs completas + README visual (tópico 8-docs)

## 1. Contexto

**Dono:** (a) documento de configuração DETALHADO — cada chave, o que faz, o que muda em cada
valor, sem deixar dúvida de como configurar por intenção de uso; (b) atualizar TODAS as docs
com as mudanças desta branch vs master; (c) README com as finalidades da suite + imagens
explicativas + banner + gráficos comparativos Claude Code com/sem a suite.
**Decisão do dono:** assets em **SVG + Mermaid** versionados no repo.

Fatos ancorados: docs/ tem ARCHITECTURE, BACKLOG_STATUS, CONFIGURATION (303 linhas),
IMPLEMENTATION_PLAN, INSTALL, NPM, OPERATIONS, SECURITY + context/. README 304 linhas. Branch
está **110 commits à frente do master** — hybrid/broker/hold/CLI broker/watchdog/telemetria
novos provavelmente ausentes das docs.

## 2. Etapa 0 — Revalidação

1. `git diff master...HEAD --stat` — inventário das áreas mudadas.
2. rg nos docs por termos novos: `hybrid|broker|hold|watchdog|IDLE_WATCHDOG|not_published|
   CLOSE_ON_LOCAL|sent_ts` — o que já está documentado?
3. Conferir se P07 rodou (comando `configure`/`disable` e config-audit existem para
   documentar). Se não rodou, documentar o estado ATUAL e marcar os pendentes.

## 3. Investigação

- Extrair do config_registry a lista completa de chaves+defaults+descrições (fonte da verdade
  para CONFIGURATION.md — considerar GERAR a tabela por script para nunca defasar:
  `scripts/gen-config-doc.py` + teste de paridade).
- Levantar números REAIS para os comparativos (nada inventado): p.ex. contagem de decisões
  auto vs pedidas no telemetry.jsonl da máquina, latência por backend medida, casos do gate.
  Comparativo "com/sem suite" é QUALITATIVO onde não houver número (riscos bloqueados,
  aprovação remota, pausa por quota) — sem inventar métrica.

## 4. Desenho proposto

- **docs/CONFIGURATION.md** reescrito: seção por grupo; por chave: nome, default, valores
  aceitos, efeito prático de cada valor, quando mudar (receitas por intenção: "máquina só
  local", "remoto no celular", "CI"), interações entre chaves; tabela gerada por script.
- **Atualização geral**: ARCHITECTURE (modo hybrid/broker, watchdog, fluxo de decisão),
  OPERATIONS (CLI broker/hold, doctor novo, decisions log se P05 rodou), INSTALL
  (configure standalone se P07 rodou), SECURITY (contrato "vazio remove", UA, open-sem-veto
  se P01 rodou).
- **README**: finalidades (guardião de permissões + governor de quota + remoto Telegram +
  verificador de conclusão); banner SVG (`docs/assets/banner.svg`); diagrama Mermaid do fluxo
  de decisão e da arquitetura; tabela comparativa com/sem suite (aprovação em qualquer lugar,
  fail-open controlado, pausa antes do rate-limit, auditoria) + gráficos Mermaid (xychart)
  com os números reais coletados; quickstart; link para CONFIGURATION.
- Idioma: seguir o existente (misto pt/en — manter o de cada doc).

## 5. Guardas

- Teste de paridade: toda chave do registry aparece em CONFIGURATION.md (e vice-versa).
- Links internos válidos (script simples de verificação de âncoras/arquivos).
- SVGs válidos (parse XML) e sem texto de segredo; Mermaid renderizável (sintaxe checada).

## 6. Rito

ExitPlanMode; revisor único de docs (fidelidade técnica vs código) — painel triplo
desnecessário para docs, salvo se algum script novo; suíte (paridade nova); commit.

## 7. Registro de Execução

(vazio)

## 8. Conflitos

- Rodar DEPOIS de P07 (documenta o CLI novo) e idealmente por último no programa — qualquer
  plano anterior muda docs. Se rodar antes: marcar seções "pendente Pxx".
