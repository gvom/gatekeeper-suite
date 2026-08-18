# P02 — Autonômo por sessão: bug real vs TTL/sessões + UX clara (tópico 3)

## 1. Contexto

**Dono:** ativou o autonômo na 1ª permissão ("🤖 Aprovado + modo autonomo ATIVADO") e a 2ª
permissão veio pedindo de novo, mostrando o modo inativo. Também pergunta se "risco low +
pedido de permissão" é erro de lógica (o motivo mostrava `[NATIVA] a plataforma exige decisao
para esta chamada (regra 'ask' sobrepoe o allow do hook)`).

**Evidência do dono (verbatim, encurtada):** 1ª permissão em
`C:/Users/gvome/Documents/Projetos/Langgo Backend/.../pr60-merge` (git push); 2ª em
`/c/Users/gvome/AppData/Local/Temp/claude/C--Users-gvome-Documents-GitHub-gatekeeper-suite/...
/scratchpad` (pytest). **São CWDs de sessões diferentes** — hipótese primária: não é bug, é o
escopo por-sessão fazendo o que promete, com UX que não deixa isso visível.

**Decisão do dono (2026-08-18): manter POR SESSÃO + UX clara** (mensagem mostra a sessão de
origem e o escopo do modo).

Fatos ancorados: `_is_autonomous` (gatekeeper/gatekeeper.py:885-897) lê por `session_id` com
`AUTONOMOUS_TTL` default 3600s (:861) — **expira em 1h**; `_apply_autonomous` (:7760+) grava e
confirma relendo. Duas causas possíveis do "desativou": (a) sessão diferente; (b) TTL vencido.

## 2. Etapa 0 — Revalidação

1. Reproduzir na MESMA sessão: ativar autonômo via botão (código `A`), depois gerar segunda
   permissão < 1h na mesma session_id → o teclado deve vir com "sair do autonômo" (ativo).
   Se vier "Allow + Autônomo" (inativo), há bug real de persistência — investigar
   `_save_session_full`/arquivo de sessão.
2. Conferir se os casos do dono eram mesmo sessões distintas (os CWDs indicam que sim).
3. Sobre o `[NATIVA]`: risco low + allow do hook + regra 'ask' nativa exibe prompt MESMO com
   allow — comportamento da plataforma, não bug nosso. Validar que o texto atual explica isso.

## 3. Investigação

- Persistência real na mesma sessão (item 1 acima) — se falhar, achar a causa (escrita,
  session_id divergente entre PreToolUse e PermissionRequest do MESMO tool call?).
- TTL: 1h é curto para o uso do dono? (as sessões dele passam de 1h fácil).
- Onde a mensagem do Telegram é montada (cabeçalho `ask_header`/`ask_tool`, :7266+): não mostra
  sessão nem estado do autonômo hoje.

## 4. Desenho proposto (mínimo)

- **Cabeçalho da permissão** ganha linha `Sessao: <cwd-curto|id8> · autonomo: <ativo piso X|
  inativo>` — o dono vê DE ONDE veio e o estado do modo daquela sessão antes de decidir.
- **Desfecho do botão A** passa a dizer o escopo: `🤖 Aprovado + autonomo ATIVADO (so nesta
  sessao <id8>, expira em ~Nmin)`.
- **TTL**: subir default para 4h OU herdar duração da sessão? Decidir na execução com o dono
  se a Etapa 0 apontar TTL como causa; mínimo: mensagem de ativação já mostra a expiração
  (parcialmente existe, :7792).
- Se a Etapa 0 achar bug real de persistência na mesma sessão: corrigir a causa raiz
  (prioridade sobre a UX).

## 5. Guardas

- Mesma sessão, < TTL: teclado da 2ª permissão reflete ativo (teste com session_id fixo).
- Sessões diferentes: B não herda de A (contrato do escopo).
- TTL vencido: teclado volta a inativo E o cabeçalho mostra "inativo".
- Cabeçalho contém `Sessao:` e estado em TODA permissão remota.

## 6. Rito

ExitPlanMode; painel 3 revisores; suíte+harness; `install.py` (toca hook); commit.

## 7. Registro de Execução

**2026-08-18 — EXECUTADO. Etapa 0: NÃO REPRODUZ bug de persistência** (provado
programaticamente: persiste na mesma sessão e entre processos; sessões concorrentes não se
sobrescrevem; sessão B não herda de A; TTL expira — o falso positivo inicial era manipulação
do campo errado no teste). Causas do relato: sessões DIFERENTES (CWDs distintos) + TTL de 1h
vencendo em sessões longas. O `[NATIVA] regra 'ask' sobrepõe allow` é plataforma, não bug.

**Executado (escopo UX + TTL):** linha `Sessao: <cwd-curto> · autonomo: <ativo, piso X ·
expira ~Nmin | inativo>` no cabeçalho de toda permissão remota (`_ask_session_line`,
best-effort, redact, chaves i18n espelhadas); desfecho do botão A com escopo explícito
(`outcome_auto_scoped`: "só nesta sessão <sid8>, expira em ~N min"); **TTL default 3600→18000
(5h, decisão do dono)** em código/help/config_registry/CONFIGURATION.md.

**Painel 3-0** (segurança: cwd só vai ao chat do próprio dono, nota menor de username em cwd
raso; concorrência: leituras best-effort pré-existentes, efeito só cosmético e conservador;
compat: cabeçalho não é parseado por posição, fallback `outcome_auto` intacto, paridade nos 4
lugares do TTL). Harness 758 OK (+8 chks), suíte 1837, i18n 25, install.py aplicado.
**Status: CONCLUÍDO.**

## 8. Conflitos

- **P06** redesenha o teclado — executar P02 ANTES; se P06 já rodou, re-ancorar o teclado.
- P03 toca a montagem/envio da mensagem (cabeçalho compartilhado).
