# GATE-20261223-05 — Compatibilidade com as versões novas do Claude Code

**Estado:** implementado; pendente de gate ao vivo. **Fase:** 0 e 11. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Ver o que mudou no Claude Code desde a última rodada, corrigir o que parou e incorporar o que vale.

## Causa

- Última conferência: 2.1.296 ([GATE-20261010-02](claude-code-GATE-20261010-02-compat-2-1-296.md)). Instalada em 23/12: 2.1.357.
- **Provado:** mods não têm `crypto.subtle.importKey` (ticket 19).
- Já corrigido: `updatedInput` validado desde a 2.1.300 ([GATE-20261222-03](pergunta-GATE-20261222-03-resposta-perdida-com-previa.md)).

## Mudança

- Fase 0: leitura linha a linha do changelog; tabela abaixo.
- Fase 11: `$.fs.remove` na inbox; `$.prompt.submit({wait:false})` para play com sessão ocupada; avaliar `quota_auto_resume_*` contra o governor.

## Testes

- Um teste por item classificado como "quebrou".

## Risco

O changelog não cita tudo: `importKey` não aparece nele.

## Aceite

- [ ] Tabela mudou/quebrou/adotar/ignorar até a versão instalada; todo "quebrou" corrigido, todo "adotar" entregue ou com motivo.

## Tabela de mudanças

Changelog lido inteiro de 2.1.299 a 2.1.357 (não há seções 2.1.297 e 2.1.298). A coluna "Prova" separa o
que foi medido do que é leitura do changelog somada à leitura do código.

| Versão | Mudança | Classe | Efeito na suíte | Destino | Prova |
|---|---|---|---|---|---|
| 2.1.300 | `updatedInput` validado: chave desconhecida cai, input inválido nega | quebrou | Resposta de pergunta com prévia se perdia | Corrigido em 22/12; manter teste | medido |
| 2.1.345 | Hook `async` que falha passa a aparecer; exit 2 chega ao agente | corrigir | `governor_inflight_end.py` ausente avisaria a cada ferramenta | Fase 11: `doctor` confere o arquivo | leitura |
| 2.1.334 | Mod pode ouvir `session.start` duas vezes | corrigir | `register.mjs:244-262` cria o relógio sem guarda; pedido em dobro | Fase 2, junto do ticket 19 | leitura |
| 2.1.321 | Mods escritos na sessão ligam sem perguntar; `$.tool.call` não gera prompt | corrigir | Módulo de hooks novo age fora do Gatekeeper | Fase 1: escrita de módulo de hooks vira `guard_state` | leitura |
| 2.1.314 | Hooks de `Bash` rodam nos comandos do Monitor | corrigir | Pedido com nome `Monitor` não passa pelo piso | Fase 1: tratar `Monitor` com `command` como Bash | leitura |
| 2.1.300 | Transcript grava prompt de sistema e parâmetros de cada chamada | corrigir | Caudas de 256 KB podem não achar a conversa (`gatekeeper.py:7753`, `live_mirror.py:186`) | Fase 7 | leitura |
| 2.1.323 | Limite de mensagens entre sessões foi de ~20 para 100.000 | corrigir | Duas sessões podem entrar em laço | Fase 10: limites de salto e de turno | leitura |
| 2.1.299, 310 | Windows sem Git Bash: o hook bloqueia em vez de liberar | corrigir | A ferramenta trava sem explicação | Fase 11: checar no `doctor` | leitura |
| 2.1.314 a 319 | `claude -p` sai 1 em falhas que davam 0 | corrigir | `plan_review/reviewers.py` ignora o código de saída | Fase 8 | leitura |
| 2.1.354 | Modelos padrão mudaram | corrigir | Revisor de plano troca de modelo e custo sem aviso | Fase 8: modelo configurável | leitura |
| 2.1.299 | Modo plano não executa escrita liberada pelo hook | observar | Mais perguntas no modo plano | Sem mudança: comportamento correto | leitura |
| 2.1.345 | Depois de uma pergunta, as outras ações da mesma resposta não rodam | observar | Marcador em voo pode ficar até o TTL | Fase 5, junto de chamadas por sessão | leitura |
| 2.1.352 | `PostToolUse` chega antes do fim em comando movido para segundo plano | observar | Uso em voo subestimado | Limite documentado | leitura |
| 2.1.319 | `PostToolUse` roda após interrupção, com até 10 s | adotar | Fecha card remoto depois de Esc | Fase 6: manter o caminho abaixo de 10 s | leitura |
| 2.1.333 | `$.prompt.submit({wait:false})` | adotar | Play chega com a sessão ocupada | Fase 11 | leitura |
| 2.1.333 | Evento `session.state` | adotar | Estado hoje é inferido | Fase 11, alimenta a Fase 5 | leitura |
| 2.1.335 | Hook `Interrupt` | adotar | Esc deixa card e marcador abertos | Fase 6, depois de medir o payload | leitura |
| 2.1.345 | `model` e tamanho do contexto nos hooks | adotar | Dado novo para a tela Status | Fase 7 | leitura |
| 2.1.323 | `engines["claude-code"]` no `plugin.json` | adotar | Mod não declara versão mínima | Fase 11 | leitura |
| 2.1.319 | `permissions.denyInsteadOfPrompting` | não adotar | Pode impedir que o pedido chegue ao Telegram | Sem teste isolado, fica fora | leitura |
| 2.1.348 | `attachments` no `UserPromptSubmit` | não adotar | Nenhum uso hoje | Fora do escopo | leitura |

Sem entrada no changelog: `crypto.subtle.importKey` e o fim de vida de `Ask` em mods. Os limites de tempo de
hooks `command` não mudaram.

## Execução

- Baseline vermelha: `tests/test_doctor_git_bash_r12.py` falhava (função ausente). Os dois testes do inbox em `tests-node/mod_session.test.mjs` foram escritos depois do código.
- Entregue na Fase 11: `$.fs.remove` na inbox; play com o turno em andamento usa `wait:false`; `session.state` diz se há turno; `engines["claude-code"] >= 2.1.333`; `doctor` confere o Git Bash. O arquivo `governor_inflight_end.py` ausente já era apontado pelo `doctor`. A Mini App ganhou "Enviar pedido" na sessão que está trabalhando.
- Conferência final (`31ba099`): a revisão de plano aceita `planReview.model` e recusa saída com código de erro; a leitura do fim do transcript cresce até achar a fala (o limite fixo de 256 KB escondia o texto antes de um resultado grande).
- Commit: `a0ea47d`.
- Gate ao vivo: pendente.

### Adotar, sem entrega, com motivo

| Item | Motivo |
|---|---|
| Hook `Interrupt` | O formato do evento não foi medido; Esc depende de uma pessoa no terminal. Entra na sonda ao vivo da Fase 0 |
| `model` e contexto nos hooks | A tela Status mostra uso por conta e sessão; modelo por sessão não muda nenhuma decisão do dono |
| `quota_auto_resume_*` | O governor já pausa antes do limite e retoma. Dois mecanismos de retomada para a mesma sessão podem enviar o pedido em dobro |
