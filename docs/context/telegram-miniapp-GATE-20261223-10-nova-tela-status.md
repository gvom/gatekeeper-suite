# GATE-20261223-10 — Nova tela Status

**Estado:** aberto. **Fase:** 7. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Melhorar a tela Status: informação relevante, organizada, atual, sem redundância com o início e gráfica se preciso.

## Causa

- **Provado:** sessões, objetivo, fase e estado repetem a Home (`screens_read.js:88-104`).
- Já existe e não aparece: ritmo de consumo, previsão, limiar, idade da métrica, decisões e latência (`telemetry.jsonl`), saúde (`build_health_report`), circuito por LLM, fases do manifesto.
- Não há custo em dinheiro, só tokens e percentual.

## Mudança

Status responde "está tudo saudável, e por quê?":
1. veredito em uma frase;
2. conexões: PC, Telegram, broker, URL pública;
3. consumo 5h e semanal, com limiar e previsão;
4. decisões em 24 h por hora e latência por backend;
5. backends LLM;
6. sessão selecionada, com fases;
7. diagnóstico recolhido.

Rota `overview` com cache de 10 s e leitura incremental da telemetria. SVG sem biblioteca, cores do `DESIGN.md` (verde e vermelho são exclusivos de Permitir/Negar).

## Testes

- Rota sem telemetria, com arquivo grande e com linha corrompida; tela não mostra a lista de sessões.

## Risco

Custo de leitura: o arquivo tem 12,5 MB; nunca ler inteiro por consulta.

## Aceite

- [ ] Mostra veredito, conexões, consumo e decisões, sem repetir a Home.

## Execução

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
