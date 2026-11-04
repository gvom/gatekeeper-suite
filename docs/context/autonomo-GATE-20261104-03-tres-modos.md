# GATE-20261104-03 — Três modos: Manual, Autônomo e Autônomo total

**Pai:** [GATE-20261014-02](autonomo-GATE-20261014-02-liga-desliga.md) (autônomo liga/desliga).

**Estado:** implementado e testado. Falta o dono reinstalar, e conferir pelo celular (checklist
[GATE-20261104-02](pendencias-GATE-20261104-02-confirmacao-pelo-dono.md), item 5).

## Pergunta do dono

> "analise e me explique a diferença de funcionamento e comportamento entre cada piso autonomo
> incluindo o modo não autonomo. preciso de uma analise que possibilite decidir se vale a pena
> manter essas separações ou se vale a pena combinar/condensar as opções de pisos/modos"

Depois da análise, o dono escolheu a **recomendação B**: três posições num controle só.

## Análise (antes da mudança)

Eram quatro posições: autônomo desligado, mais os pisos `strict`, `balanced` e `open`.

| Situação | Manual | strict | balanced | open |
|---|---|---|---|---|
| `ask` com risco low/medium | Telegram/terminal | allow direto | igual | igual |
| `ask` high/veto ou `deny` base | ask ao dono / deny | resolvedor LLM | igual | igual + headless `claude -p` |
| Bloqueio imediato (hard-stop) | — | exfil, destroy_outside, sudo/sistema, secrets, unparseable, guard_state | exfil, destroy_outside, guard_state | só guard_state |
| O que o hard-stop faz | — | deny com alternativa genérica | igual | igual |
| Resolvedor falhou/esgotou | — | deny | deny | **allow** |
| Painel de plano aprova sozinho | não | **não** | sim | sim |

**Por que o `strict` saiu:**
- **O strict só negava mais, sem LLM.** Ele foi desenhado para "parar e perguntar" no que é
  sensível, mas desde a Rodada 7 o autônomo nunca pergunta ao dono: o hard-stop virou deny com uma
  alternativa genérica. Inclui todo Bash que o parser não entende (`unparseable`).
- **O strict era incoerente com o próprio autônomo.** No strict, o painel de plano ficava
  consultivo e esperava o dono aprovar o plano.
- **Strict e balanced diferiam pouco.** A diferença era só sudo, secrets e unparseable (negados
  direto contra analisados), e o comportamento de falha era o mesmo (deny).
- **Uso real.** O log tinha 177 decisões autônomas, todas `piso=open`, e 0 em strict ou balanced.

**Inconsistência achada:** o painel de plano lia o piso **global** (`plan_review/autonomy.py`,
`effective("GATEKEEPER_AUTO_FLOOR")`) e ignorava o piso por sessão que o card e a Mini App gravam.

## Decisões do dono (AskUserQuestion, 2026-11-04)

- **Nomes na interface:** Manual · Autônomo · Autônomo total. Internamente continuam
  `balanced` e `open` (env, `.gatekeeper-suite.json`, estado da sessão).
- **Tela de decisão da Mini App:** um select de modo **sempre visível**. Trocar o modo não decide a
  permissão.
- **`strict` legado:** é aceito e vale como `balanced`, com aviso `[CONFIG]` uma vez por dia
  quando vier do env. O CLI aceita `--floor strict` com aviso.
- **Telegram:** a segunda linha leva direto às outras duas posições.

## Matriz final

| Situação | Manual | Autônomo (`balanced`) | Autônomo total (`open`) |
|---|---|---|---|
| `ask` com risco low/medium | Telegram/terminal | allow direto | allow direto |
| `ask` high/veto ou `deny` base | ask ao dono / deny | resolvedor LLM | resolvedor LLM + headless |
| Hard-stop | — | exfil, destroy_outside, guard_state | guard_state |
| Resolvedor falhou/esgotou | — | deny com alternativa | allow (`[OPEN]`) |
| Auditoria `[OPEN-OVERRIDE]` | — | — | exfil, destroy_outside, privilege_system, secrets |
| AskUserQuestion | formulário ao dono | resolvedor responde | resolvedor responde |
| Painel de plano aprova sozinho | não | sim | sim |
| Impasse do painel | pergunta | corrige e depois pergunta | corrige e decide |

## O que mudou

**Guardião (`gatekeeper/gatekeeper.py`):**
- `_FLOORS = ("balanced", "open")`.
- Em `_FLOOR_ALIASES`, `strict`/`1`/`2`/`safe`/`rigido`/`auto` → `balanced` e `3`/`total`/`yolo`
  → `open`.
- O padrão passa a ser `balanced`.
- `_FLOOR_BLOCKS` perde `strict`, e a auditoria do open vira a constante `_OPEN_AUDIT` (mesmo
  conjunto de antes).
- `_mode_label`: nome do modo para o dono.
- Cabeçalho do pedido: "modo: Autônomo total · ligado há…". `gk status` mostra "Modo: …".
- Teclado:
  - A = Autônomo, O = Autônomo total, C = Manual;
  - `U`/`B` de mensagens antigas viram O/A;
  - `_apply_remote_mode` confirma relendo e nunca anuncia um modo que não gravou;
  - com o piso fixado pelo projeto, não troca de piso.
- Comandos: `gk auto total` (alias) e a ajuda nova.
- `_lower_floor` saiu, porque ficou sem uso.

**Outros arquivos:**
- `suite_core/session_auto.py`: `normalize_floor`. `strict` gravado ou pedido vale `balanced`.
- `suite_core/config_registry.py`: enum `balanced|open`, padrão `balanced`. `strict` continua
  válido como legado.
- `suite_core/project_policy.py` e `suite_core/policy.py`: `strict` lido como `balanced`.
- `plan_review/autonomy.py`:
  - `session_floor` lê o piso **da sessão** via `_auto_floor` do guardião;
  - piso ilegível vira `UNKNOWN_FLOOR`, e o painel fica consultivo. Esse é o lado restritivo
    mantido: sem o strict, o piso mais baixo que sobrou já aprova plano.
- `suite_core/miniapp/routes_sessions.py`: normaliza `strict` e recusa piso que não seja texto.
- **Mini App** (`screens_sessions.js`, `app.js`, `?v=35`):
  - `modeSelect` substitui o switch de autônomo e o select de piso, no card e na tela de decisão;
  - confirmação ao subir de modo, com texto próprio para o total.
- `installer_wizard.py`:
  - os presets usam `balanced`;
  - sai o preset "Balanced automation policy", que só diferia por usar balanced;
  - o escolhedor customizado tem dois pisos.
- `suite_cli.py`: `_floor_arg` mapeia `strict` com aviso.

## Testes

| Suíte | Resultado |
|---|---|
| `tests/test_tres_modos.py` (novo) | 11 OK |
| `tests/test_plan_review_autonomy.py` | 38 OK (strict → balanced; piso da sessão; ilegível = consultivo) |
| Afetados (`session_auto`, `config_registry`, `i18n`, `installer`, `miniapp_*`, `web_static`, `config_ui`) | verdes, exceto 2 de `config_ui` que já falhavam antes (conferido com `git stash`) |
| `gatekeeper/test_gatekeeper.py` | teclado, callbacks O/A/C/U/B, pisos e normalização reescritos pelo contrato novo |

## Riscos

- **MÉDIO:** quem tinha `strict` passa a ter sudo/sistema, secrets e unparseable analisados pelo
  resolvedor, e não negados direto. É a decisão B. O resolvedor continua negando quando falha, e o
  aviso `[CONFIG]` informa.
- **Fora do escopo:** o impasse do painel de plano no Autônomo ainda pergunta ao dono
  (`FIX_THEN_ASK`).

## Para valer

O dono reinstala como admin e roda `/reload-plugins`. A Mini App é publicada em `?v=35`.
