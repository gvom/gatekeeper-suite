# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Principal:** quem programa sozinho com o Claude Code, deixa sessões longas rodando e se afasta do computador. Precisa que o trabalho continue, e quer decidir pelo celular só o que depende de uma pessoa. Quando prioridades entrarem em conflito, é esta pessoa que decide.

**Também atendidos:** quem fica no terminal e quer menos pedidos de permissão; quem roda várias sessões, inclusive em mais de uma máquina.

O produto é feito para outras pessoas instalarem, não só para uso próprio.

## Product Purpose

Duas guardas para o Claude Code, usadas juntas ou separadas. O **Gatekeeper** decide se uma ação pode rodar. O **governor** decide quando: pausa antes do limite de uso e retoma depois da renovação.

Sucesso é a pessoa voltar e encontrar o trabalho feito, tendo respondido só ao que era realmente dela, sem perda de arquivos nem vazamento de segredos.

## Positioning

**O trabalho segue sem você.** O que é seguro passa sozinho; o que exige decisão chega ao celular; perto do limite de uso, a própria chamada pendente fica retida e é liberada após a renovação, sem novo prompt nem resumo.

As permissões nativas do Claude Code não trazem essa espera pelo limite, e medidores de uso não decidem permissões. A diferença está em juntar as duas coisas numa instalação.

## Operating Context

- **Superfícies:** terminal, conversa do Claude Code (`gk …`, painel `/gatekeeper`), bot do Telegram e Mini App.
- **Mini App:** página estática aberta dentro do Telegram, no celular. Conversa com um serviço que roda no computador da pessoa, por túnel. Se o computador dormir ou ficar sem internet, ela não responde.
- **Hospedagem:** há uma página oficial única. A pessoa pode alterar ou hospedar a própria.
- **Uso típico no celular:** consulta curta para responder a permissão, pergunta ou plano; ver sessões; mudar de modo; pausar e retomar.
- **Três modos por sessão:** Manual, Autônomo e Autônomo total. Toda sessão nova começa em Manual.
- **Plataformas:** Windows em uso diário. Linux e macOS passam nos testes automáticos, ainda sem uso real.

## Capabilities and Constraints

- **Requisitos:** Python 3.9+ e Claude Code. Telegram, Mini App e chaves de modelos são opcionais.
- **Análise:** regras locais mais uma cadeia ordenada de modelos, locais ou externos. Com o Ollama, o código fica na máquina; a provedores externos vai uma versão reduzida e com segredos mascarados, salvo se a pessoa liberar mais.
- **Quando algo falha:** o governor libera; o Gatekeeper pergunta, nega ou libera conforme o risco e o modo. Mudança nos arquivos da própria trava nunca é liberada por uma falha.
- **Autonomia tem limites:** ação em vínculo marcado como produção espera a pessoa em todos os modos; mudar a própria trava é sempre negado ao agente nos modos autônomos.
- **Fora do celular de propósito:** desligar tudo, segredos e reparo.
- **Não é isolamento de sistema:** reduz risco, não substitui contêiner, máquina virtual ou backup.
- **Dependência frágil:** o governor lê um endereço de uso interno e não documentado, que pode mudar.
- **Mini App:** HTML, CSS e JavaScript sem framework, com política de conteúdo restrita (CSP).
- **Fora do escopo atual:** equipes, nuvem e assinatura; reescrever a Mini App em framework.

**Vocabulário:** sessão, permissão, pergunta, plano, modo, vínculo, governor, pendência. "Pendente de gate" é o que foi implementado e ainda não foi testado ao vivo.

## Brand Commitments

- **Nome:** Gatekeeper Suite; as partes são Gatekeeper e governor.
- **Português e inglês sempre:** todo texto novo nasce nos dois idiomas, sem mistura na mesma mensagem.
- **Identidade visual:** registrada em `DESIGN.md`.

## Evidence on Hand

- Manual em `docs/MANUAL.md` e `docs/MANUAL.en.md`; segurança e privacidade em `docs/SECURITY.md`.
- Testes automáticos em Windows, Linux e macOS, com selo no `README.md`.
- Registros de decisões e testes ao vivo em `docs/context/`.
- Código aberto, licença MIT.

**Não existe, e não deve ser inventado:** depoimentos, clientes, número de usuários, medições comparativas, estudos de caso, preços, logotipo, capturas de tela ou vídeos do produto no repositório.

## Product Principles

1. **Só interromper quando a decisão for da pessoa.** Cada pedido desnecessário quebra a promessa.
2. **Decidir pelo celular deve bastar.** O pedido traz o contexto e o motivo; responder em um lugar resolve em todos.
3. **Dizer a verdade sobre o estado.** Concluído só quando comprovado; falha e falta de conexão são explicadas, não escondidas.
4. **Autonomia não afrouxa a própria trava.** Nenhum modo permite ao agente mudar as regras que o limitam.

## Accessibility & Inclusion

A Mini App já traz contraste revisado, foco visível, tecla Esc, movimento reduzido e avisos anunciados a leitores de tela. Se um nível formal, como WCAG AA, é obrigatório: **em aberto**.
