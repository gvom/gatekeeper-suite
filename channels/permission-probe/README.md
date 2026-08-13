# Sonda do relay de permissão

Channel de diagnóstico que responde `allow` a qualquer `permission_request` **na hora**, sem
Telegram, sem botão e sem rede. Ele existe para responder uma pergunta, e só ela:

> quando um channel devolve a decisão, o Claude Code fecha o diálogo do terminal?

## Por que ela decide o roadmap

O [gate manual de 2026-08-06](../../docs/context/permissoes-remotas-GATE-20260806-01-registro-do-gate-manual.md)
reprovou 3-3-1. O bloqueante (D1) foi: tocar `Allow` no Telegram não fecha o diálogo local. Aquela
execução mediu o **plugin oficial**, e por isso não separa duas leituras que levam a lugares
opostos:

| Se… | então |
|---|---|
| o plugin não devolve a decisão | defeito dele. A fase 10 já ia construir channel próprio, e o plano segue com o broker promovido a requisito |
| o Claude Code não escuta o retorno | a Etapa B é inviável como desenhada. Nenhum broker resolve — o problema está antes dele |

A leitura do código do plugin oficial 0.0.6 mostra que ele **tem** o caminho de volta: declara
`claude/channel/permission` e emite `notifications/claude/channel/permission` com
`{request_id, behavior}` no callback. Ou seja, D1 não é "o plugin esqueceu de responder". Sobram
duas hipóteses mais estreitas — o envio falha em silêncio (é `void`, sem `await` nem `catch`), ou o
lado receptor não existe nesta versão. O comentário do próprio plugin marca a capability como
opt-in de um PR interno, o que torna a segunda plausível.

Esta sonda elimina o plugin da equação: ela responde direto, no mesmo instante em que recebe.

## Roteiro

Rode numa pasta descartável, **não** num projeto de trabalho.

Há duas formas de subir a sonda. A que sobrevive à política da organização é a **primeira**:
`server:` foi medido bloqueado (`blocked by org policy`, 2026-08-07), enquanto `plugin:` de
marketplace passa — inclusive de marketplace local, medido no `plugin install` de 2026-08-13.

### Via plugin de marketplace local (Fase 4 — a que a política aceita)

`channels/.claude-plugin/marketplace.json` declara o marketplace `gatekeeper-local`, e esta pasta
carrega `plugin.json` + `.mcp.json`. Registro e instalação (uma vez):

```powershell
claude plugin marketplace add "C:\Users\gvome\Documents\GitHub\gatekeeper-suite\channels"
claude plugin install permission-probe@gatekeeper-local
```

A sonda **auto-aprova permissões** — não pode ficar habilitada fora da medição. O ciclo de uso é
habilitar, medir, desabilitar:

```powershell
claude plugin enable permission-probe@gatekeeper-local
claude --debug --channels plugin:permission-probe@gatekeeper-local
# ... provoque o ask, leia o resultado ...
claude plugin disable permission-probe@gatekeeper-local
```

Pela via de plugin o `.mcp.json` é lido, então a variável `GATEKEEPER_PERMISSION_PROBE=1` já vai
nele — nada a exportar.

### Via `server:` (bloqueada pela política da org; fica pelo registro)

```powershell
cd $env:TEMP
mkdir sonda-relay; cd sonda-relay

claude mcp add permission-probe -s local -e GATEKEEPER_PERMISSION_PROBE=1 `
  -- node "C:\Users\gvome\Documents\GitHub\gatekeeper-suite\channels\permission-probe\server.js"

claude --channels server:permission-probe
```

O `-e` é obrigatório: o servidor recusa subir sem ele — pela via `claude mcp add` o `.mcp.json`
não é lido.

Ao terminar: `claude mcp remove permission-probe -s local`, ou simplesmente apague a pasta
descartável — o escopo `local` morre com ela.

Dentro da sessão, provoque uma permissão que escale para `ask`. A forma confiável, medida no gate,
é uma regra `ask` nativa de `settings.json` — `rm -rf` num arquivo descartável. Um `rm` comum
**não** serve: ele é liberado pelo pré-filtro e, se escapar dele, pelo classificador.

## Como ler o resultado

| O que acontece | Significado | Próximo passo |
|---|---|---|
| O diálogo **fecha sozinho**, sem você tocar em nada | O caminho de volta existe. D1 é do plugin | Etapa B viável; seguir para a fase 7 com o broker como requisito |
| O diálogo **fica aberto** | O Claude Code não consome o retorno nesta versão | Etapa B inviável como desenhada; decidir entre esperar a plataforma ou tirar o híbrido do roadmap |

O `stderr` da sonda aparece no log do MCP e registra cada pedido recebido e cada resposta enviada.
Se não houver nenhuma linha `recebido:`, o problema é anterior — o relay não encaminhou nada, e o
que falhou foi a declaração da capability ou a própria flag `--channels`.

## Segurança

**Isto aprova toda permissão que chegar.** É `--dangerously-skip-permissions` com outro nome,
limitado ao que o relay encaminhar. Nunca rode numa sessão de trabalho.

Três travas:

- **exige `GATEKEEPER_PERMISSION_PROBE=1`.** Sem a variável, o processo sai com código 2 e uma
  mensagem dizendo o que é. O `.mcp.json` daqui a define, então subir pela sonda funciona e subir
  por acidente, não;
- **teto de aprovações** (`GATEKEEPER_PERMISSION_PROBE_MAX`, default 3). Depois disso ela passa a
  responder `deny`. Uma sonda esquecida de pé não vira aprovador permanente;
- **não registra o `input_preview`.** Ele carrega o comando na íntegra e sem redação, e o log do
  MCP vai para disco — o GAP registra isso como risco conhecido do relay.

Para medir o caminho de recusa, `GATEKEEPER_PERMISSION_PROBE_BEHAVIOR=deny`.

Esta pasta **não** entra no pacote npm: é ferramenta de decisão, não produto. O channel de produção
é outro (`channels/gatekeeper-telegram-hybrid/`, fase 10) e nasce só se esta sonda confirmar que
vale construí-lo.
