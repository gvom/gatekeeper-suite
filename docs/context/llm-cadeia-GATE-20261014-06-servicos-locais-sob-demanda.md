# GATE-20261014-06 — Ollama e OmniRoute sob demanda das sessões (Rodada 11, Fase 5)

**Pais:** [GATE-20261014-05](llm-cadeia-GATE-20261014-05-backend-omniroute.md) e as sondagens 0.1–0.2 de [GATE-20261014-01](rodada11-GATE-20261014-01-sondagens.md).

## Pedido

- Iniciar o Ollama e o OmniRoute quando estiverem configurados e houver sessões rodando.
- Pará-los quando não houver mais sessões rodando, ou quando todas estiverem pausadas ou esperando
  limite.

## Desenho (`suite_core/local_services.py`)

**Quando um serviço é gerenciado:**
- o backend está na cadeia (`providers.configured_chain`, que já descarta os desativados);
- `GATEKEEPER_<SVC>_MANAGE` não é `false` (padrão `true`).

**Demanda (`has_demand`):** existe ao menos uma sessão viva (`session_registry.live_sessions`) sem
pausa própria (`session_pause.is_paused`), e o governor não está pausado.

**Reconciliação (`reconcile`)** é uma função pura: sondas, partida, parada e relógio entram por
parâmetro.
- **Com demanda, se o serviço não responde:** inicia o serviço e grava o marcador
  `startedBySuite` + pid em `gatekeeper-suite/local_services.json`. Se a partida falhar, espera
  120 s antes de tentar de novo.
- **Sem demanda:** só age se o marcador for da suíte. Conta a carência
  (`GATEKEEPER_LOCAL_SERVICE_IDLE_S`, padrão 300 s) e então para.
- **Serviço que já estava de pé:** não ganha marcador e nunca é parado. É o caso da tarefa agendada
  `OmniRouteServer` e do app de bandeja do Ollama.

**Partida e parada reais:**

| Serviço | Partida | Parada | Sonda |
|---|---|---|---|
| Ollama | `ollama serve`, destacado e sem janela | `taskkill /T /F` no pid gravado | `/api/tags` |
| OmniRoute | `omniroute serve --port <p> --no-open --daemon` | `omniroute stop` | `/api/health` |

**Monitor:** `Monitor._ensure_local_services` roda a cada ciclo, ao lado da Mini App. Ele loga
`[LOCAL] <svc>: start|stop|spawn_failed`, e uma falha nunca derruba o ciclo.

**Configuração:** `GATEKEEPER_OLLAMA_MANAGE`, `GATEKEEPER_OMNIROUTE_MANAGE` e
`GATEKEEPER_LOCAL_SERVICE_IDLE_S`, com ajuda em pt e en.

**Isolamento de teste:** `governor/tests/base.py` força os dois `*_MANAGE=false`. O fallback
`claude agents --json` veria as sessões reais da máquina e subiria serviços de verdade.

## Testes (`tests/test_local_services.py`, 13)

| Caso | Esperado |
|---|---|
| Sessão viva e serviços parados | inicia os dois |
| Sem demanda | para só depois da carência |
| Demanda volta na carência | não para |
| OmniRoute de terceiros de pé | nunca é parado; o Ollama da suíte é |
| Fora da cadeia, `MANAGE=false` ou desativado | não inicia |
| Partida falhada | sem nova tentativa por 120 s |
| Demanda | nenhuma sessão, governor pausado e todas pausadas → sem demanda; uma rodando → há demanda |
| URLs das sondas | padrão e override |

**Suítes:**
- `governor/tests`: 359 passed, com as mesmas 4 falhas antigas.
- Config: verde. A exceção é `test_cli_backends::test_list_mostra_o_roster...`, que depende da
  ordem de execução e já falhava antes desta mudança (conferido com `git stash`).
