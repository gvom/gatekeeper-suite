# GATE-20261224-01 — Revisão de código e simplificação do repositório inteiro

**Estado:** corrigido no código e coberto por testes; pendente de gate ao vivo (reinstalar, celular,
desinstalação real). **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Achados corrigidos

| # | Onde | Problema |
|---|---|---|
| A1 | `run_manifest.open_run` | Plano novo no mesmo arquivo herdava as fases do anterior |
| A2 | `governor_barrier` | `governor override` não soltava chamada já presa |
| A3 | `plan_review` | Espera somada passava do teto de 420 s do gancho |
| A4 | `plan_review/store` | Voltar a um plano já aprovado era negado para sempre |
| A5 | `plan_review/state_machine` | Painel fora do ar impedia o dono de decidir |
| A6 | `completion_check` | Permissão aberta em outra sessão mudava o veredito |
| A7 | `locks`, `governor/monitor` | Lock recém-criado e vazio era tomado |
| B1 | `gatekeeper.py` (elicitação) | f-string só válida no Python 3.12+ |
| B2 | `gatekeeper.py` (pré-filtro) | Atalhos liberavam a linha inteira vendo só uma parte |
| B3 | `gatekeeper.py` (risco) | `bash -c`, `xargs`, `find -delete` contavam como risco baixo |
| B4 | `gatekeeper.py` (PowerShell) | "Só leitura" aceitava apelidos e `>` |
| B5 | `guard_policy.writes_state` | Opção antes do `-c` escondia a escrita |
| B6 | `gatekeeper.py` | `deny` do modelo era descartado como inválido |
| B7 | `gatekeeper.py` | Caminho sensível só era reconhecido com `/` |
| B8 | `gatekeeper.py` (whitelist) | `sed -Ei`, `sort -o`, `echo x \| python` |
| B9 | `content_analysis` | Revisão do corpo liberava o comando inteiro |
| B10 | `task_intent` | "Não, por ora, faça push" lido como pedido |
| B11 | `gatekeeper.py` | Falha ao gravar o pedido deixava botões mortos |
| B12 | `gatekeeper.py` | Reescrita perdia campos; surrogate derrubava o gancho; arquivo temporário fixo; `gk floor` sem conferir |
| C1 | `production_detect` | `$x = Set-Content` não contava como escrita |
| C2 | `live_mirror` | Cortava antes de esconder segredo |
| C3 | `link_roles.define` | Falha ao enviar o papel ao outro computador era ignorada |
| C4 | broker, convites, sessão nova | `CursorGap` travava; convite revivido; toque duplo |
| D1 | Mini App | Resposta atrasada desenhava em outra tela |
| D2 | `bin/gatekeeper-suite.js` | Rodava na pasta do pacote; `python -c` sem `-I` |
| D3 | Mini App | Pedido de mudança longo sempre falhava; status antigo; salvar sem rede |
| D4 | mod `links.mjs` (1.2.2) | Envio que lançava erro não era desfeito |
| E1 | `uninstall.py` | Política gerenciada ficava; ordem errada; monitor, API, túnel e broker seguiam vivos |
| E2 | `settings_writer`, `install.py` | `settings.json` ilegível era sobrescrito |
| E3 | `session_mod` | `repair` apagava o mod |
| E4 | `package.json` | Pacote npm sem arquivos obrigatórios |
| E5 | `redaction` | Pacote de suporte podia levar segredo |
| E6 | instalador | Perfil perdia segredos; assistente zerava escolhas; bloco misto; manifesto truncado; silêncio inerte |
| F | vários | Código morto, imports sem uso e leitura repetida dos arquivos de configuração |

## Limites

- Heredoc sem aspas no delimitador só recebe a liberação por conteúdo quando o corpo não tem `$`,
  crase nem barra: nesses casos o shell mudaria o texto que foi revisado.
- O horário de silêncio passa a ser gravado em `notifications.json`, o arquivo que é lido.

## Segunda passada

- **Sessão nova com `claude.cmd` (npm):** confirmado em teste local que o texto do pedido com aspas e
  `&` executava um segundo comando. Agora o alvo real sai do `package.json` do pacote (`.exe`, ou
  `node` com o script). Atalho `.cmd` sem pacote conhecido não abre (`no_claude`).
- **`uvx --version` e `Out-File`:** os dois padrões tinham o caractere de retrocesso no lugar de `\b` e
  nunca casavam. `Out-File` já era barrado por outra conferência.
- **`gatekeeper.py`:** um só leitor de JSON de modelo; `json_repair` só é importado quando a resposta
  vem quebrada (cerca de 0,1 s a menos por gancho); saíram a pontuação de risco sempre zero e o desvio
  para httpx antigo.
- **Ambiente com segredos:** `secrets.settings_env_with_secrets`, usado pela CLI e pela Mini App, com
  teste de precedência e de que nada é exibido nem gravado.

## Terceira passada: as três peças sem uso (decisão do dono)

- **`GOVERNOR_STATE_CHANGE_NOTIFICATION_MODE` removida.** Só aceitava `polling` e nada a lia. Valor já
  gravado no `settings.json` é ignorado.
- **Sugestões (`suite_core/suggestions.py`).** O agente registra com `manifest suggest`; o texto do
  início da sessão ensina o comando, e a trava só o aceita com o id da própria sessão. A CLI não decide.
  - Fim do turno: a lista vai ao Telegram. No Autônomo total nada vai ao chat; fica na aba Ações.
  - Executar envia o texto à sessão pelo inbox assinado, uma vez só. Sessão fechada ou entrega com
    falha: a sugestão continua aguardando. Adiar mantém na aba Ações; recusar tira.
  - O título (120) e o motivo (240) aparecem inteiros nas duas telas, porque são o que a sessão recebe.
  - Os botões do Telegram apontam para o id da sugestão. Pela posição, uma decisão na Mini App faria o
    botão antigo aprovar outra.
  - Sessão sem plano nem lista ganha um manifesto já fechado (`source: suggestions`), que não é cobrado.
- **Testes automáticos.** O resultado sai do transcript, sem gancho novo, em execuções com plano ou lista.
  - Uma falha só sai quando passa depois algo que a cobre: o mesmo comando, a pasta ou o programa
    inteiro. Outro arquivo, um filtro (`-k`) ou outro programa não a apagam.
  - Falha volta à sessão como trabalho a fazer; só chega ao dono quando as devoluções não andam.
  - Comando negado, interrompido ou com erro de outra parte não conta como falha de teste.
  - O aviso de conclusão leva só o nome do programa, sem caminho.
  - Com duas verificações no mesmo comando, a falha não é registrada: não se sabe qual quebrou.
  - Limite: sugestão aprovada com a sessão aberta mas sem o mod carregado expira no inbox em 120 s.

## Para o dono decidir

- `cp` e `mv` estão na lista de comandos seguros.
