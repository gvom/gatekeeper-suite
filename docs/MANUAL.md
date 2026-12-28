# Manual do Gatekeeper Suite

[In English](MANUAL.en.md)

O que ele faz, como configurar para o seu objetivo e o que muda quando você mexe em cada coisa. Todas as chaves, com padrão e valores, estão na [Referência de configuração](CONFIG_REFERENCE.md). Para instalar, veja [INSTALL.md](INSTALL.md).

## Para que serve

| Você quer | O Gatekeeper faz |
|---|---|
| Não aprovar comando por comando | Analisa cada ação e libera sozinho o que é seguro e faz parte da tarefa |
| Não perder arquivo nem vazar segredo | Barra destruição fora do projeto, envio de dados e mudança no próprio guardião |
| Sair de perto do computador | Manda permissões, perguntas e planos ao Telegram e à Mini App |
| Não bater no limite de uso no meio da tarefa | O governor pausa antes do limite e retoma quando ele renova |
| Saber se o trabalho terminou mesmo | O verificador confere cada item antes de aceitar a conclusão |
| Fazer sessões trabalharem juntas | Vínculo entre sessões, com papéis, pedidos e respostas |

## Os três modos

Cada sessão tem um modo. Sessão nova começa em **Manual**.

| Situação | Manual | Autônomo | Autônomo total |
|---|---|---|---|
| Ação segura, ou que faz parte do que você pediu | passa | passa | passa |
| Ação em dúvida, risco baixo ou médio | pergunta a você | passa | passa |
| Ação em dúvida, risco alto | pergunta a você | análise decide; se negar, o agente recebe uma alternativa | igual, com uma análise a mais |
| A análise falhou, risco alto | pergunta a você | nega | libera e registra |
| Envio de dados para fora, destruição fora do projeto | nega ou pergunta | nega | análise decide e registra |
| Mudança no próprio guardião | nega ou pergunta | nega | nega |
| Merge, force-push, deploy que você não pediu | pergunta a você | nega | nega |
| Pergunta do agente (`AskUserQuestion`) | vai a você | respondida sozinha | respondida sozinha |
| Plano pronto | vai a você | vai a você | executa e avisa; com a revisão de plano ligada, ela decide |
| Servidor MCP pede confirmação ou dados | vai a você | vai a você | recusa e avisa |
| Sessão terminou com pergunta | cartão com botões | segue sozinha; se insistir, cartão com botões | segue sozinha; se insistir, só aviso |
| Produção, em vínculo que você marcou como de produção | pergunta a você | **pergunta a você** | **pergunta a você** |

Como trocar:

| Onde | Como |
|---|---|
| Chat do Claude Code | `gk auto on`, `gk auto total`, `gk auto off` |
| Terminal | `gatekeeper-suite sessions mode manual\|auto\|total [id]` |
| Bot do Telegram | `/mode`, ou os botões do próprio pedido |
| Mini App | no cartão da sessão |

Um projeto pode fixar o modo no arquivo `.gatekeeper-suite.json` (`gatekeeper-suite policy set`). Nesse caso ele não muda pelas telas. O arquivo de uma pasta de cima também vale, no que o mais próximo não disser.

Restringir vale na hora. Para ligar o Autônomo ou o Autônomo total, o projeto precisa do seu aval, porque o arquivo vem junto com o repositório. O pedido chega uma vez, no terminal, no Telegram e na Mini App, e a sessão segue no modo dela enquanto você não responde. No Telegram e na Mini App, o aval vale até o arquivo mudar. No chat, `gk policy allow` vale só naquela sessão. Para recusar ou retirar, use `gk policy deny` ou o botão no cartão da sessão. Se o arquivo mudar, o aval cai e o pedido volta.

Se o arquivo não puder ser lido, as sessões daquele projeto ficam em Manual, com um aviso no início.

## Escolha pelo objetivo

Cada bloco parte de uma instalação padrão. Rode os comandos no seu terminal: o agente não pode mudar a configuração por você.

Se o terminal não reconhecer `gatekeeper-suite` (instalação pelo repositório, sem npm), use no lugar `python suite_cli.py`, de dentro da pasta do repositório.

### Quero segurança e estou no computador

Fique no modo Manual. Nada a configurar. Para ser mais rígido quando a análise falha:

```bash
gatekeeper-suite configure --advanced --set GATEKEEPER_FAILOPEN_MAX_RISK=low
```

### Quero que ele trabalhe sozinho

Use `gk auto on` na sessão. Escolha `gk auto total` só em projeto com cópia no git, porque o que ficar em dúvida passa. Para receber só o aviso final, deixe `GATEKEEPER_NOTIFY_COMPLETION=true` (padrão).

### Quero decidir pelo celular

```bash
gatekeeper-suite telegram setup
gatekeeper-suite miniapp setup
```

O primeiro comando conecta o bot e termina com uma permissão de teste para você tocar. Você precisa de um bot seu:

1. No Telegram, abra o [BotFather](https://t.me/BotFather) e envie `/newbot`.
2. Escolha um nome e um usuário terminado em `bot`.
3. Copie o token que ele devolve e cole quando o comando pedir. Ele fica no cofre local, nunca no `settings.json`.
4. Abra o chat do seu bot e envie `/start`. O comando descobre o chat sozinho.

O segundo liga a Mini App. Ele pergunta de onde vem a página (a oficial serve para todos) e como o celular chega ao computador. O túnel gratuito da Cloudflare precisa do programa `cloudflared`; o comando diz como instalar. Depois, abra o chat do bot e toque no botão de menu.

Se o computador perde a internet, o pedido vai direto ao terminal.

### Quero hospedar eu mesmo a página da Mini App

```bash
gatekeeper-suite miniapp export ./minha-pagina
gatekeeper-suite miniapp setup --page-url https://exemplo.com/gatekeeper/
```

São arquivos estáticos: publique a pasta em qualquer hospedagem https. A página é só a tela; os dados vão do celular direto ao computador. Se você já tem um endereço fixo para o computador, acrescente `--api-url https://seu-endereco`. Ao atualizar a suíte, exporte e publique de novo.

### Quero silêncio à noite

```bash
gatekeeper-suite configure --set GATEKEEPER_NOTIFY_QUIET_START=22 --set GATEKEEPER_NOTIFY_QUIET_END=7
```

O que espera uma resposta sua chega sem som. O resto fica guardado e chega num resumo só, às 7 h.

### Quero parar de aprovar sempre o mesmo comando

```bash
gatekeeper-suite decisions --recent
gatekeeper-suite rules allow <id> --days 7
```

Vale para aquele comando exato, naquela pasta, até o prazo (máximo de 30 dias). Só um comando simples de teste ou tarefa do projeto pode ser lembrado, como `npm test` ou `python script.py`: sem encadear, redirecionar, usar variável ou sair da pasta. Se o script citado ou o arquivo que define a tarefa (`package.json`, `Makefile`) mudar, volta a perguntar. `rules list` mostra as ativas e `rules revoke <id>` desfaz. Na Mini App: Status, **Ver decisões e permissões lembradas**.

### Quero saber qual modelo decide melhor

```bash
gatekeeper-suite eval --mark <id>
gatekeeper-suite eval
```

O segundo comando testa cada modelo da sua cadeia em casos com resposta conhecida e mostra acertos e tempo. O primeiro acrescenta aos casos uma decisão errada que você viu em `decisions --recent`. O teste faz chamadas reais: gasta cota do provedor.

### Quero responder em qualquer lugar

```bash
gatekeeper-suite configure --set GATEKEEPER_DUAL_SURFACE=true
```

A pergunta abre no terminal e no Telegram ao mesmo tempo, e vale a primeira resposta. Precisa do modo `hybrid`. Vem desligado. Se a suíte foi instalada no modo `hardened`, reinstale depois de ligar, como administrador: `python install.py --security-mode hardened`. Sem isso, a espera no celular dura só alguns minutos e a pergunta segue no terminal.

### Quero abrir e retomar sessões pelo celular

```bash
gatekeeper-suite configure --advanced --set GATEKEEPER_MINIAPP_SPAWN=true
```

Liga o botão **+** e o **Reabrir** do Histórico. É execução de comando a partir do celular, por isso só muda no computador.

### Quero que nada saia da minha máquina

```bash
gatekeeper-suite configure --preset private
```

Usa só o Ollama local. O Claude Code continua falando com a Anthropic; isto vale para as análises do Gatekeeper.

### Quero não ser pausado pelo limite de uso

```bash
gatekeeper-suite governor off
```

A pausa por uso acaba na hora. O risco: o Claude Code pode parar no meio da tarefa quando o limite chegar. A pausa que você faz em uma sessão continua valendo. `governor on` religa.

### Quero duas sessões trabalhando juntas

Vincule na Mini App (cartão da sessão, **Mais**, **Vincular**) ou no terminal:

```bash
gatekeeper-suite sessions
gatekeeper-suite link add <id-a> <id-b>
gatekeeper-suite link roles <vinculo> frontend backend --goal "tela de pagamento"
```

Pares de papéis: `planner`/`executor`, `frontend`/`backend`, `project`/`gatekeeper`, `local`/`production`, ou `free`/`free` (padrão). O papel orienta, não dá permissão. Só o vínculo com `production` conta como de produção: nele, toda escrita pedida pela outra sessão depende de você. Uma sessão nunca se marca como produção; quem marca é você. Entre dois computadores: `link invite` em um, `link accept <código>` no outro.

## Presets

`gatekeeper-suite configure --preset <nome>`; acrescente `--dry-run` para ver antes de gravar.

| | `recommended` | `private` |
|---|---|---|
| Quem analisa | serviços encontrados na máquina | só Ollama local |
| Modo ao ligar o autônomo | Autônomo | Autônomo |
| Libera sozinho se a análise falhar | até risco médio | até risco baixo |
| `claude -p` como último recurso | sim (gasta o seu limite) | não |
| Governor pausa em (janela de 5 h / semanal) | 92% / 97% de uso | 85% / 90% de uso |
| Retoma com | 50% livre | 60% livre |
| Margem: pausa se a previsão de chegar a 100% for menor que | 120 s | 300 s |

O instalador completo ainda oferece, para o governor, **relaxed**: pausa em 97% / 98%, retoma com 30% livre, margem de 60 s.

## Chaves que valem conhecer

| Chave | Padrão | Se você mudar |
|---|---|---|
| `GATEKEEPER_UI_LANGUAGE` | `en` | `pt` põe telas, pedidos e avisos em português |
| `GATEKEEPER_AUTO_FLOOR` | `balanced` | `open` faz `gk auto on` já ligar o Autônomo total |
| `GATEKEEPER_FAILOPEN_MAX_RISK` | `medium` | Menor = mais perguntas quando os modelos caem; `off` nunca libera nesse caso |
| `GATEKEEPER_SMART_REVIEW` | `false` (presets ligam) | Ligada, erra menos em edição suspeita e custa uma chamada a mais |
| `GATEKEEPER_CONTENT_ANALYSIS` | `local` | `all` manda código, com segredos mascarados, a provedores externos; `off` não lê o que o script faz |
| `GATEKEEPER_BACKEND_CHAIN` | vazio (só Ollama) | Ordem dos modelos: ponha o mais rápido primeiro; nome errado faz tudo virar pergunta |
| `GATEKEEPER_MODEL` | `qwen2.5` | Modelo maior decide melhor e demora mais |
| `GATEKEEPER_REMOTE_TIMEOUT` | `200` | Segundos de espera pela resposta do celular antes de voltar ao terminal |
| `GATEKEEPER_REMOTE_MODE` | `legacy` | `hybrid` atende várias sessões ao mesmo tempo e é exigido por `GATEKEEPER_DUAL_SURFACE` |
| `GATEKEEPER_DUAL_SURFACE` | `false` | Pergunta no terminal e no Telegram ao mesmo tempo, sem prazo na prática |
| `GATEKEEPER_MINIAPP_ENABLED` | `false` | Liga a Mini App |
| `GATEKEEPER_MINIAPP_SURFACE` | `chat` | `auto` usa a Mini App quando ela está no ar |
| `GATEKEEPER_MINIAPP_SPAWN` | `false` | Permite abrir e retomar sessões pelo celular |
| `GATEKEEPER_LIVE` | `false` | Espelha o terminal no Telegram; por sessão: `gk live on --aqui` |
| `GATEKEEPER_NOTIFY_COMPLETION` | `true` | Desligada, você não é avisado do fim |
| `GATEKEEPER_NOTIFY_PLAN_READY` | `true` | Desligada, plano parado não avisa |
| `GOVERNOR_ENABLED` | `true` | Desligada, nada pausa por uso |

Onde mudar: `gatekeeper-suite configure --set CHAVE=VALOR`, `/config` no bot ou **Configurações** na Mini App. Algumas chaves só mudam no computador; a referência diz quais. `configure --list` mostra os valores atuais, e `configure --find termo` procura.

### Quero acompanhar sem sair do Claude Code

Digite `/gatekeeper`. Abre o painel ao lado da conversa, na tela Início: uso, sessões abertas e pendências. O botão **Configurações** mostra as chaves principais. `/gatekeeper` de novo, ou **Minimizar**, fecha o painel e deixa só a faixa acima do prompt. `/gatekeeper faixa` esconde ou mostra a faixa.

- O painel altera só avisos, idioma e espelhamento. As outras chaves aparecem com o valor atual e se mudam na Mini App ou com `configure`.
- Precisa do serviço da Mini App ligado (`GATEKEEPER_MINIAPP_ENABLED`). Em terminal estreito, aparece acima do prompt.
- Quando o pedido de permissão também está no Telegram, o motivo do Gatekeeper aparece acima do pedido no terminal.
- Duas sessões que editam o mesmo arquivo em 30 minutos geram um aviso no terminal e no Telegram. Worktrees diferentes não contam.

### Sugestões e testes no fim do trabalho

Quando o Claude vê uma melhoria fora do que você pediu, ele anota em vez de fazer. No fim do turno, a lista chega ao Telegram e fica na aba **Ações** da Mini App. **Executar** manda a sugestão para a sessão, que precisa estar aberta. **Adiar** a mantém na aba Ações. **Recusar** a retira. No Autônomo total, nada vai ao chat: a lista fica só na aba Ações.

Em trabalho com plano ou lista de itens, o aviso de conclusão mostra os testes que rodaram, por exemplo "Testes: pytest passou". Se o último teste falhou, a sessão volta para corrigir em vez de concluir.

## Onde fazer cada coisa

| Função | Terminal | Chat do Claude Code | Bot | Mini App |
|---|---|---|---|---|
| Responder pedidos e planos | na própria janela | na própria janela | sim | sim, com edição do plano |
| Decidir sugestões | — | peça à sessão | sim | Ações |
| Ver sessões | `sessions` | `gk status`, `/gatekeeper` | `/sessions` | tela inicial |
| Pausar e retomar | `sessions pause`, `sessions resume` | — | `/sessions` | tela inicial |
| Encerrar | `claude stop` (segundo plano) | `/exit` | — | tela inicial, em Mais |
| Trocar o modo | `sessions mode` | `gk auto` | `/mode` | tela inicial |
| Dar ou retirar o aval do projeto | — | `gk policy` | botões do pedido | Ações e tela inicial |
| Mandar um pedido à sessão | na própria janela | na própria janela | — | tela inicial |
| Histórico e retomada | `claude --resume` | — | — | Histórico |
| Vincular sessões | `link` | a sessão sugere papéis | — | tela inicial |
| Configurar | `configure` | `/gatekeeper` (avisos, idioma, espelhamento) | `/config` | Configurações |
| Ver decisões e permissões lembradas | `decisions --recent`, `rules` | — | — | Status |
| Ligar o celular | `telegram setup`, `miniapp setup` | — | — | — |
| Diagnóstico e reparo | `doctor`, `repair`, `rollback` | — | — | Status (só leitura) |
| Desligar tudo | `disable`, `enable` | — | — | — |

Desligar tudo, segredos e reparo ficam fora do celular de propósito.

## Quando algo falha

| O que falhou | Manual | Autônomo | Autônomo total |
|---|---|---|---|
| Nenhum modelo responde, risco até `GATEKEEPER_FAILOPEN_MAX_RISK` (padrão: médio) | libera e registra | libera e registra | libera e registra |
| Nenhum modelo responde, risco maior | **pergunta a você** | **nega**, com alternativa para o agente | libera e registra |
| O próprio Gatekeeper não carrega | **pergunta no terminal** | **pergunta no terminal** | **pergunta no terminal** |
| O Telegram está fora de alcance | pergunta no terminal | — | — |
| A revisão de plano está ligada e não consegue decidir | **nega** o plano | **nega** o plano | **nega** o plano |
| O estado do governor sumiu ou está ilegível | não pausa | não pausa | não pausa |

Mudança nos arquivos do próprio guardião nunca é liberada por falha.

## Por que bloqueou?

```bash
gatekeeper-suite decisions --recent
gatekeeper-suite explain "o comando"
```

| Mensagem ou sintoma | Motivo | O que fazer |
|---|---|---|
| "mudança no próprio guardião" | O agente tentou mudar modo, configuração ou estado da suíte | Faça você, no terminal ou na Mini App |
| Publicação negada no autônomo | Merge, force-push ou deploy que você não pediu com todas as letras | Peça citando o alvo: "faça o merge do PR 12" |
| Commit, push de branch, PR ou ticket citado pediram confirmação | O pedido não ficou claro para a análise | Cite o ticket ou o PR no pedido |
| Tudo virou pergunta | Nenhum modelo respondeu | `gatekeeper-suite providers check` |
| Cartão de produção, mesmo no Autônomo total | O vínculo está marcado como de produção e a outra sessão influenciou este turno | Aprove, faça um pedido novo digitado por você, ou troque os papéis do vínculo |

## Problemas comuns

| Sintoma | Causa provável | Como resolver |
|---|---|---|
| A Mini App diz que o PC está desligado ou offline | Computador hibernando, sem internet ou túnel fora | Ela reconecta sozinha; enquanto isso, use `/sessions` se o bot responder |
| Botão antigo não faz nada | O pedido já venceu ou foi respondido | Abra a aba Ações da Mini App |
| Nada chega ao Telegram | Bot sem token, sem internet ou parado | `gatekeeper-suite remote check` |
| Sessão parada com "não verificada" | Nada provou que o trabalho terminou | Toque em Continuar, ou diga que terminou |
| Sessão pausada sem você pedir | O governor viu o limite perto | `gatekeeper-suite governor status` mostra quando volta |
| Mudou a configuração e nada aconteceu | Chave que exige reinício, ou variável de ambiente por cima | `configure --set` avisa nos dois casos |
| Suíte com comportamento estranho depois de atualizar | Hooks antigos nas sessões abertas | `/reload-plugins` ou abra a sessão de novo; depois `gatekeeper-suite doctor` |
| `/gatekeeper` diz que o serviço está parado | A API da Mini App não está no ar | `gatekeeper-suite miniapp status` |

## Limites

- O Gatekeeper reduz risco, não o elimina. Use git e cópias de segurança.
- `claude -p` e agentes de SDK não aparecem como sessão, não têm vínculo e não respondem pelo celular.
- O histórico começa a contar da instalação e guarda 30 dias: pasta, datas e um título curto com segredos mascarados.
- O texto dos planos fica 30 dias neste computador, com segredos mascarados, para comparar versões.
