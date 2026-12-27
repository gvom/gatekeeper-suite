# GATE-20261226-01 — Correções da crítica de design da Mini App

**Estado:** implementado, pendente de gate.

## Pedido

Corrigir os 32 pontos graves e médios da crítica de design da Mini App (23 de 40 pontos). Os leves ficaram de fora.

Escolhas de desenho: depois de decidir, mostrar o resultado por 1,5 s e fechar; no Início, deixar à vista o estado, o modo e uma ou duas ações, com o resto em **Mais**.

## Mudança

- **Contexto da decisão:** permissão, pergunta e plano mostram projeto e sessão. O cartão diz o que acontece quando o prazo passa. A lista de Ações começa pelo que vence antes e mostra a pergunta.
- **Risco:** risco alto, crítico ou máximo (`veto`) repete risco, projeto e comando na confirmação, dentro do limite de 256 caracteres do Telegram.
- **Envio:** os botões travam com "Enviando…"; uma falha os devolve e explica o que houve sem código HTTP.
- **Conexão:** após duas falhas seguidas, uma faixa diz desde quando os dados estão parados.
- **Voltar:** o botão do Telegram volta de tela e fecha antes o painel aberto. Todo painel tem **Fechar**.
- **Rascunhos:** o texto digitado sobrevive a fechar o painel ou recarregar. Enviar ou cancelar o apaga.
- **Início:** Live, vínculos e papéis ficam em **Mais**. Cada modo tem uma frase que o explica.
- **Configuração:** nome legível, unidade e categoria; a chave vem abaixo. Nomes em `suite_core/config_titles.py`.
- **Acessibilidade e estilo:** alvos de 44 px, foco visível, teclado nos blocos, nomes nos controles, contraste mínimo de 4,5, sem faixa lateral colorida.

### Endurecimento dos fluxos (auditoria de 26/12/2026)

- **Comandos exibidos:** Nova sessão, Histórico e o diagnóstico mandavam copiar um `configure --set` que o computador recusa. Agora trazem `--advanced`, e um teste confere todos.
- **Pergunta:** responder e tocar logo em **Próxima** pulava uma pergunta. Qualquer toque agora cancela o avanço automático.
- **Live:** mostra "Carregando…" até a primeira leitura; se ela falha, explica o motivo no lugar do texto.
- **Títulos:** cada tela tem um título principal e níveis em ordem. Os títulos do plano continuam títulos para o leitor de tela, com o botão de anotar dentro. A tela de decisões passou a se chamar **Decisões e permissões**.

### Hierarquia (auditoria de 26/12/2026)

- **Início:** primeiro a sessão que espera você, depois a que parou sem terminar; as outras ficam na ordem em que vieram.
- **Decidir:** a sessão que espera tem esse botão antes do modo. Com um pedido, abre o próprio pedido; com vários, ou se a consulta falhar, abre **Ações**. A etiqueta "Aguardando você" deixou de ser botão.
- **Ações:** permissão e pergunta têm o mesmo destaque do plano. A sugestão perdeu o destaque.
- **Pendente:** Ações ainda agrupa por sessão. Um pedido urgente pode ficar abaixo de outro menos urgente de uma sessão que já apareceu. Proposta: agrupar em "Esperando você", "Sessões paradas" e "Sugestões", com o nome da sessão em cada cartão. Mantive como está porque a trava negou a edição e pediu a decisão do dono.

### Primeiro uso e telas vazias (auditoria de 26/12/2026)

- **Início vazio:** não manda mais tocar em "+", que vem desligado. Diz para abrir o Claude Code no computador e oferece **Nova sessão** se o computador permitir, ou **Como abrir pelo celular** se não.
- **Ações, Histórico e Decisões:** dizem o que vai aparecer ali. Filtro sem resultado oferece **Ver todas**. Se a troca de filtro falhar, um aviso explica.
- **Status:** instalação padrão, sem cadeia escolhida, mostrava "Nenhum modelo configurado", embora o Ollama analise. Agora mostra o Ollama. Sem nenhum modelo de verdade, **Escolher modelos** leva à Configuração.
- Sem tour nem tela de boas-vindas: quem usa já conhece o Claude Code.

### Textos (auditoria de 26/12/2026)

- **Retomar e Reabrir:** Retomar tira a sessão da pausa, na Mini App e no bot. No Histórico, onde a ação abre outro terminal, o botão passou a **Reabrir**. Manual ajustado.
- **Tela de falha:** **Tentar de novo** é a ação principal; **Fechar** é secundária, e só ganha destaque quando não há o que tentar.
- **Cadeado da Configuração:** a legenda culpava o ambiente do processo. O cadeado marca chave que só muda no computador.
- **Sem nomes internos:** saíram "broker", "daemon", `link_send` e "prompt" dos textos. Um teste confere os três primeiros.
- **Versões diferentes, acesso vencido e live desligado:** agora dizem o que fazer.

### Tamanhos de tela (auditoria de 26/12/2026)

- **Até 360 px:** o modo aparece inteiro ("Autônomo total"), e o estado da sessão desce para baixo do nome.
- **Tabela do plano:** rola de lado em vez de partir palavras no meio.
- **Celular deitado:** o conteúdo vai até 720 px e as barras ficam mais baixas. O pedido de permissão cabe inteiro em 740x340.
- **Telegram no computador:** a barra de navegação alinha com o conteúdo, e os botões reagem ao mouse.
- **(gate)** Conferir no celular, deitado, e no Telegram do computador.

### Abertura mais rápida (auditoria de 26/12/2026)

- **Primeira tela:** os dados saem junto com o `whoami`, para o mesmo endereço, e só são desenhados depois da conferência. O número de pedidos não muda. Com 300 ms simulados por ida e volta, a abertura foi de cerca de 640 ms para 330 ms.
- **`empty.svg`:** mesmo desenho, com coordenadas arredondadas (svgo, precisão 0): de 139 KB para 38 KB; comprimido, de 45 para 12 KB. O espaço da imagem fica reservado.
- **(gate)** Medir a abertura no celular, pelo túnel real.

### Acabamento (auditoria de 26/12/2026)

- **Decisões:** "Negada" em vermelho, como no Status (o amarelo é de "aguardando você"); o comando ganhou fundo próprio, como na Permissão.
- **Decisões e Histórico:** o título não encosta mais nos filtros.
- **Configuração:** "Desfazer última" deixou de ter o peso de ação principal.
- **Plano:** "Pedir mudanças" cabe em uma linha a 390 px.
- **Botões de texto:** alinhados com a margem do conteúdo.
- **Não mudado:** o desfoque dos valores travados na Configuração é regra do `DESIGN.md`; tirar ou não é decisão do dono.

### Teclado e leitor de tela (auditoria de 27/12/2026)

- **Idioma:** a página declara português ou inglês, conforme o texto que mostra.
- **Pergunta:** na escolha única, um Tab chega ao grupo e as setas andam nele. Andar não escolhe, porque escolher já avança. O redesenho não perde mais o foco.
- **Painéis:** o Tab dá a volta no painel aberto.
- **Mais opções:** a seta informa se está aberta.
- **(gate)** Conferir com leitor de tela no celular.

### Contraste (auditoria de 27/12/2026)

- **Etiqueta vermelha** ("Negada" e "Esperando o limite renovar"): de 3,96 para 5,47, com o vermelho claro que já estava na escala do projeto (`--danger-text`).
- **Texto de exemplo dos campos:** usa `--hint`, com pelo menos 6,4 de contraste.

### Movimento reduzido (auditoria de 27/12/2026)

- **Pulsos:** o ponto de "Executando" e as barras de carregamento param. Antes, eram acelerados para 1 ms.
- **Painel:** aparece esmaecendo, sem subir. O botão confirma o toque por opacidade, sem encolher.
- **Plano:** tocar numa anotação leva direto ao trecho, sem rolagem animada.

### Acabamento (27/12/2026)

- **Configuração travada:** sem desfoque; os valores ficam legíveis, com os controles em cinza.
- **Ponto da etiqueta:** só pulsa em "Executando". "Concluída" e "Permitida" ficam verdes e paradas.
- **"Esperando o limite renovar":** cinza em vez de vermelho, porque nada foi negado (decisão do dono).
- **Tintas do acento:** partem do tom atual (`--btn`). "Ver em tabela" tem 44px de altura.

## Testes

`tests-node/miniapp_keyboard.test.mjs`, `tests-node/miniapp_polish.test.mjs`, `tests-node/miniapp_loading.test.mjs`, `tests-node/miniapp_wording.test.mjs`, `tests-node/miniapp_responsive.test.mjs`, `tests-node/miniapp_empty.test.mjs`, `tests/test_miniapp_overview.py`, `tests-node/miniapp_priority.test.mjs`, `tests-node/miniapp_hardening.test.mjs`, `tests-node/miniapp_decision_context.test.mjs`, `tests/test_miniapp_context.py` e os ajustes nos testes que cobriam o comportamento anterior.

## Risco

Os campos novos da API (`project`, `ts`, `title`, `unit`, `categoryLabels`) são opcionais: com um computador ainda não atualizado, a página mostra a sessão e a chave, como antes.

## Aceite

- [x] Testes automáticos das telas e das rotas.
- [x] Capturas em 390×844 das telas Permissão, Início, Plano, Configuração e Ações, com dados fictícios.
- [ ] (gate) Decidir uma permissão de risco alto no celular e ver a confirmação e o resultado.
- [ ] (gate) Tocar em **Decidir** no Início com um pedido aberto e cair direto nele.
- [ ] (gate) Abrir o Início sem sessão aberta e seguir o botão oferecido.
- [ ] (gate) Voltar pelo botão do Telegram, com e sem painel aberto.
- [ ] (gate) Desligar a rede do computador e ver a faixa de conexão.
- [ ] (gate) Digitar um comentário, fechar o painel e reabrir.
