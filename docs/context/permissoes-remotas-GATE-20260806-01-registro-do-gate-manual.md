# Gate manual §1.1 — registro

Registro de execução do gate que destrava a Etapa B dos modos remotos. Ele existe porque a §1.1 do
[GAP de permissões remotas](permissoes-remotas-GAP-20260726-01-ciclo-de-vida-e-relay.md) exige sete
confirmações antes de qualquer linha do modo híbrido, e porque a §7 do mesmo documento mediu que
**agente em background não consegue concluí-lo**: o gate valida que tocar um botão no celular fecha
um diálogo aberto no terminal. Precisa de prompt interativo e de um dedo humano.

A Etapa A não depende disto. `legacy` é o default, o comportamento observável é o de sempre, e nada
do que já está commitado muda se o gate reprovar.

---

## Antes de começar

```powershell
python scripts/gate_manual.py --preparar
```

Confere Claude Code ≥ 2.1.216 e a existência de `--channels`, faz backup do `settings.json` e
esvazia `GATEKEEPER_REMOTE`.

**Por que desligar o remoto da suíte não é opcional.** O plugin oficial de Telegram assume um único
consumidor de `getUpdates` por token, e o ask remoto do gatekeeper também pesca. Os dois no mesmo
bot dão `409`, e o gate passaria a medir briga de poller em vez do relay.

**Use um token novo.** O passo `/telegram:configure` pede um; é o momento natural de usar o que
sair do BotFather depois de revogar o anterior.

## Roteiro

```powershell
claude plugin marketplace add anthropics/claude-plugins-official
claude plugin install telegram@claude-plugins-official --scope user
claude --channels plugin:telegram@claude-plugins-official
```

Na sessão:

```
/telegram:configure <token novo>
# mande qualquer mensagem ao bot — ele responde com um código
/telegram:access pair <codigo>
/telegram:access policy allowlist
```

Depois provoque algo que o guardião escale para `ask` — pedir um `rm` num arquivo descartável serve.

---

## Ambiente

| | |
|---|---|
| Data | |
| Claude Code | |
| Plugin telegram | |
| SO / shell | |
| `GATEKEEPER_REMOTE` durante o teste | (deve estar vazio) |

## Os sete itens

O roteiro da §10 traz quatro checagens; a §1.1 exige sete. Os itens **6 e 7 não estão escritos lá**
e precisam dos passos indicados.

### 1. O diálogo abre no terminal

- [ ] confirma
- Evidência:

### 2. A permissão chega ao Telegram com os botões esperados

Esperado: `🔐 Permission: Bash` com `[See more] [✅ Allow] [❌ Deny]`.

- [ ] confirma
- Evidência:

### 3. `Allow` no Telegram fecha o diálogo do terminal

- [ ] confirma
- Evidência:

### 4. Responder no terminal desativa ou encerra a mensagem remota

Provoque outro `ask` e responda no terminal.

- [ ] confirma
- Evidência:

### 5. Um callback posterior não muda a decisão

Depois de já ter respondido no terminal, toque um botão no Telegram.

- [ ] confirma — nada muda
- Evidência:

### 6. `Deny` local também encerra a mensagem remota

**Não coberto pela §10.** Repita o item 4 negando no terminal, em vez de permitir. O caminho de
recusa pode ter tratamento diferente do de aprovação, e é o que menos se exercita por acidente.

- [ ] confirma
- Evidência:

### 7. Duas sessões simultâneas não trocam permissões entre si

**Não coberto pela §10, e o de maior consequência.** Abra dois terminais com o mesmo comando,
provoque um `ask` em cada um, e responda no Telegram observando qual sessão recebe cada resposta.

O plugin oficial assume um consumidor de `getUpdates` por token e **descarta callbacks fora do
namespace dele**. Se as sessões trocarem permissões, o desenho da Etapa B muda: o broker deixa de
ser detalhe de implementação e passa a ser o único jeito de manter sessões separadas.

- [ ] sessão A respondeu apenas ao seu próprio pedido
- [ ] sessão B idem
- Evidência:

---

## Resultado

- [ ] **Os sete confirmam** — a Etapa B está destravada. Próximo passo: fase 7 do plano.
- [ ] **Algum falhou** — parar. A §1.1 manda não implementar o híbrido, não alterar o legado, e
  produzir relatório com versões, comandos e divergências. Anote abaixo qual item, o que aconteceu
  e o que se esperava.

Divergências:

---

## Ao terminar, em qualquer caso

```powershell
python scripts/gate_manual.py --restaurar
```

Religa `GATEKEEPER_REMOTE` a partir do backup. Esquecer disto deixa o remoto da suíte desligado em
silêncio, e o sintoma aparece dias depois como "o Telegram parou de avisar". Confira com
`python suite_cli.py doctor`.

O plugin oficial pode ficar instalado — ele só age quando a sessão sobe com `--channels`. Se
preferir tirá-lo:

```powershell
claude plugin uninstall telegram@claude-plugins-official
```
