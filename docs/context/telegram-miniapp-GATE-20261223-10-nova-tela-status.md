# GATE-20261223-10 — Nova tela Status

**Estado:** implementado, sem gate ao vivo. **Fase:** 7. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- [x] Mostra veredito, conexões, consumo e decisões, sem repetir a Home.

## Execução

- Baseline vermelha (23/12/2026): `tests/test_miniapp_overview.py` não coletava (`cannot import name 'overview'`); `tests-node/miniapp_status.test.mjs` falhava em todos os testes, porque a tela ainda pedia a rota `status`.
- Rotas novas: `overview` (cache de 10 s, refeita antes se alguma entrada mudar) e `diagnostics` (cache de 60 s, só pedida quando o bloco é aberto, sem caminho de pasta). Código em `suite_core/miniapp/overview.py` e `telemetry_window.py`; tela em `miniapp/web/screens_status.js`.
- Telemetria: a primeira leitura vai do fim para o começo e para na linha mais velha que 24 h (teto de 8 MB); depois lê só o trecho novo. Medido com arquivo sintético de 13 MB: 640 ms na primeira vez, 15 ms nas seguintes. Se o teto chegar antes, a tela diz que a contagem é parcial.
- Bloco que não pôde ser lido diz isso; Governor desligado não mostra número; sem amostra não vira latência zero.
- No modo legado o Telegram aparece como "Sem teste": a tela não chama a API do Telegram.
- PC sem a rota `overview` mostra o resumo antigo, sem a lista de sessões.
- Conferido em navegador sem janela, 390 px, claro e escuro, pt e en, com a API real e dados sintéticos. A paleta é uma só, então claro e escuro são iguais.
- Commit: `3b51e05`.
- Gate ao vivo: pendente (publicar a página `?v=38`, reiniciar a API da Mini App e abrir no celular).
