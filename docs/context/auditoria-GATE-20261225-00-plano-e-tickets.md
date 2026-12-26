# GATE-20261225-00 — Auditoria do produto: plano e tickets

**Decisões do dono:** produto para outras pessoas; código pode ir a modelos externos para melhorar a análise;
página oficial única da Mini App é o padrão, com opção de alterar ou hospedar a própria.
**Fora do escopo:** equipes e nuvem, reescrever a Mini App em framework, mais modelos na cadeia, dividir
`gatekeeper.py` antes da CI, mais chaves de configuração.

"Feito" quer dizer implementado e testado no repositório; nada aqui foi instalado ou testado ao vivo.

| Ticket | Estado | O que entrou / o que falta |
|---|---|---|
| A1 Lançamento | feito | Versão única testada, publicação por tag (`release.yml`), pacote npm só com o necessário. Falta do dono: segredo `NPM_TOKEN` |
| A2 Retenção | feito | Backups (5), logs e telemetria com rodízio, sessão sem `.tmp`, limpeza diária |
| A3 Resistência | feito | Número inválido vira padrão; falha de carga pergunta; sem chave fixa de assinatura |
| A4 Privacidade | feito | Máscara em um só ponto, versão reduzida nunca vira completa, documentação do que sai |
| A5 Backend lento | feito | Modelo lento sai da vez e volta sozinho |
| A6 CI | feito | Windows, Linux e macOS, Python 3.9 e 3.12, instalação incluída. Roda no primeiro envio da branch |
| A7 Estado por sessão e travas | feito | Travas que não apagam a de outro processo, histórico por sessão |
| A8 Headless e governor | feito | Governor não roda mais `claude update`; `Retry-After` respeitado |
| A9 Endurecimento no código-fonte | feito | `harden_gatekeeper.py` só confere. Saiu a trava externa que impedia o pedido de chegar ao celular no modo legado com duas sessões |
| A10 Plataformas | feito | Credencial no Keychain, ambiente virtual próprio (PEP 668), terminais Linux e macOS. Pendente de teste ao vivo em Linux e macOS |
| Q1 Lançador npm | feito | Repassa todos os comandos da CLI |
| Q2 Decisão na Mini App | feito | Negar ao lado de Permitir, próxima pendência, avisos acima dos painéis |
| Q3 Predefinições do governor | feito | Gravam os limites de 5 h e semanal |
| Q4 Diagnóstico | feito | `decisions` sempre exibe, `explain` por modo, UTF-8, último evento de cada tipo |
| Q5 Lista e erros da Mini App | feito | Número de pendências na aba Ações; prazo, contexto e motivo do erro em cada pedido; resumo ao salvar várias configurações; Modificar abre o plano já no campo do que mudar |
| Q6 Documentação e desinstalação | feito | Tabela de falhas testada contra o código, manual e referência em inglês, guia do bot e da página própria, `uninstall --everything` |
| Q7 Acessibilidade | feito | Contraste, foco, Esc, movimento reduzido, avisos anunciados |
| F1 Diferença no cartão | feito | Chat e Mini App, com cores e segredos mascarados |
| F2 Recibo de entrega | feito | A Mini App diz se a sessão recebeu e guarda o texto não entregue |
| F3 Decisões recentes e avaliação | feito | `decisions --recent`, `eval`, tela de decisões na Mini App |
| F4 Configuração guiada | feito | Telegram no assistente, `telegram setup`, `miniapp setup` e `export`, saídas quando não há modelo. Pendente de teste ao vivo em máquina limpa |
| F5 Silêncio e resumo | feito | Um horário só, sem som para o que espera resposta, resumo no fim |
| F6 Permissão por projeto | feito | Comando exato, pasta e prazo (`rules`) |

**Regra de produção e vínculo `free/free`:** conferido, sem mudança. A regra só vale em vínculo marcado como de
produção; a negação de antes veio da versão anterior, que também tomava o relatório de um subagente por mensagem de par.

**Achado durante a execução:** o revisor do autônomo via só 1.200 caracteres de arquivo novo e negava pelo
próprio corte. Agora vê até 6.000 e, acima disso, o começo e o fim.
