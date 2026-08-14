# Gate manual da Etapa B revisada (Fase 7)

Nos moldes da [GATE-20260807-03](permissoes-remotas-GATE-20260807-03-planilha-de-coleta.md): cada
célula pede a **hora do log**, não uma impressão. Célula sem hora é fluxo não medido.

## Pré-requisito ÚNICO desta rodada (uma vez, terminal ELEVADO)

O hook novo da Fase 5 (`PostToolUse::CloseOnLocal`) está registrado no instalador, mas o modo
hardened guarda os hooks na política em `C:\Program Files\ClaudeCode\managed-settings.d\`, que só
administrador escreve. Num PowerShell **como administrador**:

```powershell
cd C:\Users\gvome\.claude\gatekeeper-suite
python -c "import install as inst; from suite_core import managed_settings as ms; print(ms.install_fragment(inst._hook_specs(inst.hooks_dir_for_policy(), ('gatekeeper','governor'))))"
```

Deve imprimir o caminho do fragmento. Sem isso, o fechamento-na-decisão-local não dispara em
sessão real e as células da Fase 5 abaixo sairão vermelhas por registro, não por defeito.

## Antes de cada bloco

```powershell
python scripts/medicao_remota.py --preparar
# ... rode o fluxo ...
python scripts/medicao_remota.py --relatorio
```

Modo de permissão **default** (não auto), sem `--channels`, plugin oficial desabilitado, sem `bun`
vivo. Para trocar de modo: gravar `GATEKEEPER_REMOTE_MODE` no settings.json e abrir **sessão
nova** (o modo é congelado por processo). Para o híbrido, o daemon do governor precisa estar de
pé (ele sobe o broker sozinho; `suite_cli.py doctor` mostra `hybrid_broker`).

## Bloco A — Legado (não pode regredir vs 2026-08-13)

| Fluxo | Cenário | Resultado esperado | Hora no log |
|---|---|---|---|
| Permissão | RD | chega, destrava (D12 corrigido) | |
| Permissão | RL | mensagem fica até expirar (opt-in OFF) | |
| Permissão | RL com `GATEKEEPER_CLOSE_ON_LOCAL=1` | mensagem encerra ao rodar a ferramenta | |
| Permissão | 2S | 1ª envia; 2ª recusa limpa, decide local; zero 409 | |
| AskUserQuestion | RD | chega e aplica | |

## Bloco B — Híbrido (o que a Etapa B comprou)

| Fluxo | Cenário | Resultado esperado | Hora no log |
|---|---|---|---|
| Permissão | RD | chega, destrava | |
| Permissão | RL | mensagem encerra ao rodar a ferramenta (padrão do modo) | |
| Permissão | **2S** | **as DUAS sessões recebem no celular** — o critério central | |
| AskUserQuestion | RD | chega e aplica | |
| Plan review | RD | decisão aplicada | |
| Conclusão | — | aviso-rótulo no celular ao concluir (sessão curta + fases N/M) | |
| `/status` | — | reporta a sessão VIVA (D13 corrigido) | |

## Bloco C — Células de corrida (uma por invariante do painel)

| Célula | Como provocar | Esperado | Hora |
|---|---|---|---|
| Matar o broker durante ask pendente | `taskkill /PID <pid do broker> /F` no meio da espera | decisão volta ao terminal; broker renasce no ciclo do daemon; nenhum clique perdido após o restart | |
| Sessão legada viva + sessão híbrida | abrir uma de cada | `ensure_broker` recusa com "poller direto vivo (pid X)" no log do governor | |
| 2S da Fase 5 | duas sessões, mesmo comando; B decide local | teclado de A continua vivo; só o de B encerra | |
| Timeout do híbrido | não responder | cai no terminal em ~`GATEKEEPER_REMOTE_TIMEOUT` (o prazo VALE no híbrido) | |
| Partida concorrente | duas sessões híbridas abrindo juntas | um broker só; sem "degradado" falso no log | |
| União de filtros | `/config` no chat com uma permissão pendente | os dois respondem; nenhum some | |

Elicitação MCP e governor: fora da planilha **pelo mesmo motivo de 2026-08-13** (não provocáveis),
não por omissão.

## Critério de aprovação

- Bloco B: 2S entrega nas duas sessões;
- Bloco A: reproduz os resultados de 2026-08-13 ou melhora;
- Bloco C: nenhuma célula vermelha.

## Resultado

| Pergunta | Resposta |
|---|---|
| o híbrido entrega a multiplexação prometida? | |
| o legado regrediu em algo? | |
| células de corrida verdes? | |
