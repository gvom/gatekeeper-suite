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

## Para o dono decidir

Nada abaixo foi alterado: a pergunta foi o que cada peça faria, e recurso novo espera o pedido.

- `GOVERNOR_STATE_CHANGE_NOTIFICATION_MODE` aparece na configuração, mas nada a lê. Faria a barreira
  acordar na hora, em vez de reconsultar a cada 15 s. Recomendação: remover.
- `add_suggestion`: falta o comando para registrar a sugestão e o início do trabalho ao aprovar; a
  tela do Telegram já existe. Recomendação: implementar, com a lista também na aba Ações.
- `record_test`: gravaria comando e resultado de cada teste rodado. Recomendação: só o registro
  automático, em que uma nova execução com sucesso substitui a falha anterior.
- `cp` e `mv` estão na lista de comandos seguros.
