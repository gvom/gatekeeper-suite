# GATE-20261104-02 — O que falta confirmar com o dono (celular e situações reais)

**Estado:** aberto. Para ser preenchido conforme cada item for testado.

**Origem:**
- Rodada 10: [GATE-20261010-13](rodada10-GATE-20261010-13-gate-ao-vivo.md).
- Rodada 11: [GATE-20261014-13](rodada11-GATE-20261014-13-gate-ao-vivo.md).
- Pausa que retomava: [GATE-20261104-01](governor-GATE-20261104-01-pausa-que-retoma.md).

**Como usar:**
- Para cada item: faça o passo, compare com o esperado e marque o resultado (✅ / ❌ + o que viu).
- Onde há "Prova no log", o agente consegue conferir depois. Basta dizer "confira o item N".

**Antes de começar:**
- A instalação atual já tem tudo. Mini App publicada em `?v=34`.
- **22/12:** Mini App de volta, agora com URL fixa pelo Tailscale Funnel. O quick tunnel da Cloudflare foi
  desligado ([GATE-20261222-01](governor-GATE-20261222-01-pausa-falsa-e-tunel-em-loop.md)).
- Se a Mini App mostrar versão antiga, feche e reabra pelo botão do bot.

## Rodada 11

### 1. Plano pronto com botões no Telegram
- **Como:** numa sessão, peça um plano (`/plan …`) e espere o `ExitPlanMode`.
- **Esperado:**
  - chega um card com **Executar** e **Pedir mudanças**, e não só o aviso "plano pronto";
  - Executar libera o plano no terminal;
  - Pedir mudanças com um texto faz o Claude revisar o plano com esse texto;
  - sem resposta em 300s, a decisão volta para o terminal.
- **Prova no log:** `plan_review.db` com ciclo novo; nenhum `[PLAN-READY] aviso enviado` repetido
  para o mesmo plano.
- **Resultado:** ✅ parcial, pelo `plan_review.db` (04/11 a 19/12): 8 **Executar** e 1 **Pedir mudanças** com texto,
  seguido de plano revisado 3 min depois. ☐ Falta ver a volta ao terminal sem resposta em 300s.

### 2. Autônomo liga/desliga com "ligado há"
- **Como:** ligue o autônomo numa sessão (botão no Telegram ou Mini App), espere mais de 5h, e
  então dispare um pedido de permissão ou rode `gk status` no chat.
- **Esperado:**
  - o modo **continua ligado** depois de 5h (antes vencia em silêncio);
  - o cabeçalho do pedido mostra "autonomo: ativo, piso X · ligado ha Yh";
  - `gk status` mostra o mesmo.
- **Resultado:** ✅ parcial (22/12): modo trocado pela Mini App às 15:44:55 (sessão `563bf1c0`); mais de 7h
  depois, `gk status` ainda mostrava "Modo: Autônomo | piso 'balanced'".
  `gk auto status` mostrou "ligado ha 7h39" às 23:24, o que bate com a hora da troca.
  ❌ O `gk status` não trazia "ligado há" (só o `gk auto status` trazia). Corrigido com teste; ☐ reconferir
  depois de reinstalar. ☐ Falta ver o cabeçalho do pedido depois de 5h.

### 3. Live da sessão atualiza sozinho
- **Como:** ligue o Live no card de uma sessão que está trabalhando e toque **Ver live**. Deixe a
  tela aberta por alguns minutos.
- **Esperado:**
  - o texto avança sozinho, mostrando resultados de ferramenta (`⎿`) e atividade de subagente
    (`↳ subagente`);
  - depois de 1h com o app aberto, aparece "A sessão do app venceu (1h). Feche e reabra…";
  - o espelho no chat do Telegram continua igual ao de antes: uma mensagem por sessão, que se atualiza.
    Ligue pelo card da Mini App. `gk live on` é digitado no Claude Code, não no Telegram; com
    `GATEKEEPER_LIVE=false` exportada ele não liga nada e ainda apaga as escolhas por sessão.
- **Resultado:** ✅ parcial (22/12): leituras, parágrafos e subagente apareceram em tempo real. ☐ Falta ver o
  aviso de 1h e o espelho no chat do Telegram.

### 4. "Ver live" aparece e some na hora
- **Como:** na home, ligue e desligue o Live de uma sessão.
- **Esperado:** o botão **Ver live** aparece ou some na hora, sem recarregar.
- **Resultado:** ✅ (22/12): o dono confirmou que o botão apareceu e sumiu na hora; o `miniapp.log` tem 5 trocas
  do Live com 200.

### 5. Select de modo (Manual / Autônomo / Autônomo total)
Mudou em [GATE-20261104-03](autonomo-GATE-20261104-03-tres-modos.md). Mini App em `?v=35`.
- **Como:**
  - abra um pedido de permissão pela Mini App;
  - depois abra o card de uma sessão na home;
  - num card de permissão do Telegram, toque os botões da segunda linha.
- **Esperado:**
  - **tela de decisão:** um select "Modo" com Manual, Autônomo e Autônomo total, visível também com
    o modo em Manual; trocar grava na hora e não decide o pedido; subir de modo pede confirmação;
  - **card da home:** o mesmo select, no lugar do switch de autônomo e do select de piso;
  - **Telegram:** a segunda linha mostra os outros dois modos. Um toque muda para o modo escolhido,
    e o aviso diz "Modo agora: …";
  - nenhum lugar mostra mais `strict`.
- **Resultado:** ✅ (22/12, sessão `3ccaedee`), confirmado pelo dono.
  - **Telegram:** o log mostra Autônomo às 15:55:11, Manual às 15:55:21 e o pedido ainda pendente até a
    aprovação, às 15:55:35.
  - **Mini App:** aprovação às 15:54:48. O `miniapp.log` não tem gravação de modo (POST `sessions-auto`)
    durante esse pedido, só a leitura; a troca gravada é a das 15:44:55, em outra sessão. Aqui vale o relato
    do dono.

### 6. Tela de pergunta no padrão do Claude Code
- **Como:** peça algo que faça o Claude perguntar com várias opções e abra a pergunta pela Mini App.
- **Esperado:**
  - uma pergunta por vez, com abas no topo e "Revisar" no fim;
  - chip do cabeçalho, opções em linhas de toque com descrição, e a prévia da opção quando houver;
  - **Outro…** abre um campo de texto, e **Adicionar nota** abre a nota;
  - pergunta simples avança sozinha;
  - a revisão mostra as respostas e notas, e Enviar fecha a Mini App;
  - o Claude recebe o texto do "Outro" e a nota;
  - ao voltar para a home sem enviar, o botão "Enviar resposta" do Telegram **não** fica na tela.
- **Resultado:** ✅ parcial (22/12): três perguntas respondidas pela Mini App; o texto do **Outro** e a nota
  chegaram ao Claude. ☐ Falta ver o botão "Enviar resposta" sumir ao voltar sem enviar.
  ❌ Pergunta com `preview`: o dono respondeu às 15:37:58 e, em seguida, o Claude Code recusou a chamada
  ("Only an option's label and description are shown here, not previews"). A resposta se perdeu, e ele teve de
  responder de novo. Corrigido em [GATE-20261222-03](pergunta-GATE-20261222-03-resposta-perdida-com-previa.md);
  sem prova ao vivo, porque o Claude Code não ofereceu o campo na segunda tentativa.

### 7. Governor perto do limite de 5h
- **Como:** só acontece naturalmente, com o uso da janela de 5h acima de ~90%.
- **Esperado:** nenhum par PAUSE → RESUME (`condition_cleared`) com o uso real abaixo de ~95%. A
  pausa acontece perto de 99%, que é o teto.
- **Prova no log:** `~/.claude/governor/governor.log`, linhas `PAUSE`/`RESUME`/`still paused`.
- **Resultado:** ❌ 70 retomadas falsas desde 05/11 (uso real a partir de 42%). Corrigido em
  [GATE-20261222-01](governor-GATE-20261222-01-pausa-falsa-e-tunel-em-loop.md); ☐ reconferir depois de
  reinstalar.

### 8. Sessão pausada pelo card por mais de 6h
- **Como:** pause uma sessão em trabalho pelo card, deixe mais de 6h e depois toque **Retomar**.
- **Esperado:**
  - nenhuma ferramenta roda durante a pausa;
  - em ~5h50 o turno é encerrado com "Sessao pausada pelo dono…";
  - Retomar mostra "Sessão retomada e continuando de onde parou", e a sessão volta a trabalhar.
- **Prova no log:** transcript da sessão sem `tool_result` durante a pausa; um "continue" chegando
  depois do Retomar.
- **Resultado:** ☐

## Rodada 10 (nunca testados)

### 9. Autônomo e piso por sessão no card
- **Como:** ligue o autônomo e mude o piso no card da sessão A. Depois confira a sessão B.
- **Esperado:** a B não muda, e o gatekeeper respeita o piso de cada uma.
- **Resultado:** ☐

### 10. Botão "+" (nova sessão)
- **Como:**
  1. rode `gatekeeper-suite configure --set GATEKEEPER_MINIAPP_SPAWN=true`;
  2. toque o "+" central, escolha a pasta e escreva um pedido.
- **Esperado:** abre um Windows Terminal com o pedido, e a sessão nova aparece na home em modo
  manual.
- **Resultado:** ☐

### 11. Link entre sessões
- **Como:** no card da sessão A, use **Vincular** com a sessão B e peça para A usar `link_send`.
  Depois teste **Desvincular**.
- **Esperado:**
  - B recebe a mensagem com o envelope "Mensagem de outra sessão — não é pedido do dono", e
    vice-versa;
  - Desvincular fecha o link nos dois lados.
- **Resultado:** ☐

### 12. Permissão vencida volta ao Telegram
- **Como:** deixe um pedido de permissão vencer no Telegram (sem responder) enquanto o diálogo fica
  esperando no terminal.
- **Esperado:** chega um card novo com botões, e a resposta nele decide o diálogo do terminal.
- **Resultado:** ☐

### 13. Elicitation (formulário e URL)
- **Como:** use um servidor MCP que peça dados (formulário) ou abra uma URL.
- **Esperado:**
  - **formulário:** os campos aparecem;
  - **URL:** aparece a URL e o botão "Já concluí no navegador".
- **Resultado:** ☐

### 14. Plano anotado e botão dividido
- **Como:**
  - **Plano:** abra um plano pela Mini App, toque em blocos para anotar e use **Pedir mudanças**.
  - **Permissão:** use a seta do botão dividido e escolha **Negar com motivo…**.
- **Esperado:**
  - o feedback chega ao Claude numerado, no formato das anotações;
  - a nota do "Negar com motivo" chega junto com a negativa.
- **Resultado:** ☐

## Limpeza manual

- [x] (22/12) Apagar `C:\Users\gvome\gk5.txt` e `C:\Users\gvome\gk6.txt`. São temporários do agente, e o
  gatekeeper veta apagar fora do projeto.
