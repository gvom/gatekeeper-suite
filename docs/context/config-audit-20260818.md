# Auditoria de configuração — P07 (tópicos 8-config e 9)

Data: 2026-08-20 (execução do plano de 2026-08-18). Inventário no momento da auditoria:
**131 chaves** no registry (128 pré-P07 + `GATEKEEPER_SUITE_DISABLED` +
`GATEKEEPER_NOTIFY_QUIET_START/END`), 7 categorias
(guardiao 37, backends 34, governor 28, remoto 11, http 10, notificacoes 9→10, interface 1→2),
82 editáveis remotamente.

**Regra desta auditoria (fixada no plano):** NADA é removido nesta fase. Remoção de chave é
breaking; cada proposta abaixo fica aguardando aprovação do dono para virar plano próprio.

## Fantasmas encontrados e já corrigidos (não-breaking)

| Achado | Correção |
|---|---|
| `GATEKEEPER_NOTIFY_QUIET_START/END` lidas por `notifications.py` mas ausentes do registry | adicionadas ao registry+help (kind `text`: hora 0-23 ou vazio) |
| `GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA` no `.env.example` sem chave própria | é o padrão DINÂMICO `GATEKEEPER_PER_BACKEND_TIMEOUT_<BACKEND>` (gatekeeper.py:475) — legítimo; o teste de paridade novo reconhece o prefixo |

## Paridade medida (fica para o P08 fechar)

- `.env.example`: 58 chaves ≪ 131 do registry — 73 não documentadas ali.
- `docs/CONFIGURATION.md`: cita ~69 — cobertura parcial.
- Teste novo garante a direção que NÃO apodrece: toda chave citada em `.env.example` e
  `docs/CONFIGURATION.md` existe no registry (ou casa o prefixo dinâmico). A direção
  registry→docs (cobertura total) é trabalho de documentação do P08.

## Propostas de simplificação (AGUARDANDO APROVAÇÃO — nenhuma aplicada)

1. **`GATEKEEPER_BACKEND` vs `GATEKEEPER_BACKEND_CHAIN`**: o primeiro é efetivamente o
   primeiro elo da cadeia quando a chain está vazia. Proposta: deprecar `GATEKEEPER_BACKEND`
   (alias de leitura por 2 versões, aviso no doctor) e canonizar a chain. Breaking: perfis e
   instalações antigas gravam `GATEKEEPER_BACKEND`.
2. **`GATEKEEPER_FALLBACK_ENABLED` + `GATEKEEPER_FALLBACK_BACKEND` vs chain**: com a cadeia
   explícita (P01), o par de fallback é um segundo mecanismo para o mesmo fim. Proposta:
   deprecar o par; migração automática = anexar o fallback ao fim da chain.
3. **TIMEOUTs sobrepostos** (`GATEKEEPER_TIMEOUT`, `PER_BACKEND_TIMEOUT`,
   `CONNECT_TIMEOUT`, `EDIT_TIMEOUT`, `SUSPICIOUS_TIMEOUT`, `CONTENT_TIMEOUT`,
   `REMOTE_TIMEOUT`, ladders do broker): não há redundância REAL — cada um limita uma fase
   distinta — mas há confusão de nomes. Proposta mínima: só documentação (tabela "qual
   timeout limita o quê" no P08); nenhuma fusão — fundir mudaria semântica medida.
4. **`GATEKEEPER_NOTIFY_*` (agora 8 chaves bool + 2 quiet)**: fundir em
   `GATEKEEPER_NOTIFICATIONS=pause,resume,...`? Contra: o notification-store já materializa
   os campos, o /config edita por botão (bool é 1 tap), e a lista viraria parsing novo.
   Proposta: **não fazer** — registrado para não reavaliar todo ciclo.
5. **Duplicação de default gatekeeper.py × registry** (ex.: `REMOTE_TIMEOUT` "200" nos dois):
   real e é a maior fonte de drift. Proposta estrutural (plano futuro): gerar as constantes
   do gatekeeper a partir do registry no `harden`/install — hoje o teste
   `test_no_undefined_globals`/paridade parcial segura parte do risco.
6. **`GATEKEEPER_SUITE_DISABLED` vs remoção real**: o toggle é o caminho rápido (a);
   remoção real de hooks continua sendo `uninstall.py` ou modo não-hardened (b) — documentado
   no help do CLI `disable`.

## Nota de conflito com o programa

- O P05 NÃO criou `GATEKEEPER_DEBUG` (decisão do dono 2026-08-18: gravação sempre-on,
  exibição gateada pelo `GATEKEEPER_TRACE` já existente) — a previsão de conflito do P07
  ficou sem objeto.
