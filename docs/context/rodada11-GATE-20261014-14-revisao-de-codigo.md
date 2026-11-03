# GATE-20261014-14 — Revisão de código da Rodada 11 e correções

**Escopo:** diff `8699c87..faa7068`. Revisor independente, só leitura. Ele rodou os casos contra
`quick_decision_command` no HEAD e no arquivo antigo.

**Resultado:** 0 CRITICAL, 2 HIGH, 4 MEDIUM, 5 LOW. Os dois HIGH e três MEDIUM foram corrigidos
nesta passada.

## HIGH

**1. Lista de bloqueio do awk contornável** (`_regra_awk`, Fase 9).
- O gawk aceita abreviação de opção longa e `-W opção`. Por isso estes casos eram liberados sem
  passar pelo LLM:
  - script em arquivo: `awk --fil=x.awk`, `-W file=…`;
  - sobrescrita de arquivo: `--pro=`, `-d…`, `--dump-variables=`, `-p`, `-o`.
- O código antigo mandava tudo isso ao LLM, então era regressão desta rodada.
- **Correção:** lista do que é **permitido**. Antes do programa, só `-F`, `-v` (juntos ou com o
  valor separado) e `--`. Qualquer outra opção vai ao LLM. A checagem de `system`, `|`, `>`,
  `getline` e `@include/@load` continua como segunda camada.

**2. `local_services` podia parar serviço alheio** (Fase 5).
- A marca `startedBySuite` nascia assim que o `Popen` devolvia um pid, e nunca era revalidada.
- Uma sonda lenta fazia a suíte subir uma segunda instância. Essa instância falhava na porta e
  morria, mas a marca ficava.
- Na parada, `omniroute stop` derrubava qualquer OmniRoute, inclusive o da tarefa agendada.
- `taskkill` num pid morto podia atingir um pid reaproveitado.
- **Correção:**
  - `start_service` devolve `{pid, procStart}` (instante de criação no Windows).
  - `confirm_started` exige saúde **e** o nosso pid vivo em até 20s. Senão a suíte derruba só o que
    acabou de criar e não grava marca.
  - `reconcile` descarta a marca quando `marker_alive` falha.
  - `stop_service` só mata a árvore do pid gravado, e só se pid e instante de criação conferem.
  - O OmniRoute sobe sem `--daemon`, para a árvore ficar sob esse pid. Não há mais
    `omniroute stop` global.

## MEDIUM

**3. git `--output` / `--ext-diff` / `--textconv`.**
- Em subcomandos de leitura, essas flags gravam arquivo ou executam programa. Já existia antes, e o
  `-C` deixou mais fácil de alcançar.
- **Corrigido:** `GIT_EXEC_FLAGS` mais qualquer `--output*` mandam ao LLM, com ou sem `-C`.

**4. Substituição dentro de `${…}` e de heredoc.**
- O bashlex não analisa esses trechos. Já existia antes, mas agora essa era a única defesa.
- **Corrigido:** `_SUBST_ESCONDIDA` impede a whitelist de liberar `$(`/crase nesses contextos.

**5. Lançador só lia `prompt`.**
- **Corrigido:** ele lê as mesmas três chaves do gatekeeper (`prompt`, `user_prompt` e
  `prompt_text`).

**6. Autônomo sem prazo deixa estado antigo válido para sempre.**
- É decisão do dono, então não houve mudança no comportamento.
- Fica registrado: um registro legado assinado de antes vale de novo. Desligar com `gk auto off`
  limpa.

## LOW

**Corrigido:**
- `_QUESTION_EXTRAS` é zerado no início de `_miniapp_take_answers`.
- As chaves de índice exigem dígito ASCII.

**Sem mudança** (confirmados seguros pelo revisor):
- texto livre na resposta (só vira resposta e nota, não decisão);
- `BaseException` no modo botões (nunca bloqueia, como o desenho pede);
- `.pyc` no hardened (`.claude/hooks/` é sensível);
- `_LazyModule`;
- `stdin` repassado pelo lançador.

**Verificado seguro pelo revisor:**
- `sleep`;
- `timeout` recursivo (`rm`, `git push`, `find -delete`, `sed -i`, `awk -f`, `bash -c` recusados);
- `git -C` combinado com `-c` / `--exec-path` / `--git-dir`;
- pipelines para `sh`.

## Testes

- `test_whitelist_r11.py` +3, com todas as variações do revisor recusadas:
  - awk: 9 casos, e `-F '\t' -v n=3 --` liberado;
  - git: 4 casos;
  - substituição escondida: 3 casos.
- `test_local_services.py` +2:
  - sem saúde depois de iniciar, não grava marca e derruba o que criou;
  - pid morto descarta a marca e não para o serviço de outro dono.
- `test_hook_startup_r11.py`: chaves `user_prompt`/`prompt_text`.

**Suítes:**
- pytest: **2179 passed**.
- `gatekeeper/test_gatekeeper.py`: **869 OK**.
