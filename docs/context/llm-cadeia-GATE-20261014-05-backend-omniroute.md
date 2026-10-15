# GATE-20261014-05 — OmniRoute como backend próprio (Rodada 11, Fase 4)

**Pai:** [GATE-20261014-01](rodada11-GATE-20261014-01-sondagens.md) (sondagem 0.1).

## Pedido

Adicionar o OmniRoute (pacote npm `omniroute`) como mais um backend da cadeia. O início e a parada
automáticos ficam na Fase 5.

## Correção

**Variáveis de ambiente** (em `gatekeeper.py`):

| Variável | Padrão | Observação |
|---|---|---|
| `GATEKEEPER_OMNIROUTE_URL` | `http://localhost:20128/v1` | — |
| `GATEKEEPER_OMNIROUTE_API_KEY` | — | cofre de segredos; é o `OMNIROUTE_API_KEY` de `~/.omniroute/.env` |
| `GATEKEEPER_OMNIROUTE_MODEL` | `auto` | roteamento do próprio OmniRoute |

**No `gatekeeper.py`:**
- `omniroute` entra em `_KNOWN_BACKENDS`. A credencial mínima é a URL, porque a chave nem sempre é
  exigida e um 401 vai para o circuito do backend.
- O despacho usa `_call_openai_compat` com `json_mode=False`, como o `custom`: o roteador repassa a
  vários provedores, e nem todos aceitam `response_format`.
- `omniroute` entra em `THIRD_PARTY_BACKENDS`. Ele roda local, mas repassa a terceiros, então o
  payload segue a redação mínima.
- A identidade do circuito usa chave e URL. Rotacionar a chave limpa o cooldown.
- Não há sonda de saúde na cadeia. Em localhost, uma conexão recusada falha na hora e cai na falha
  normal com circuito.

**Outros arquivos:**
- `config_registry`: as 3 chaves novas e `omniroute` nas escolhas de backend/fallback.
- `config_help` (pt e en) e `config_registry_en`.
- `config_groups`: rótulo do provedor.
- `secrets`.
- `providers` (`SPECS` e `/models` com Bearer).
- `hook_budget.KNOWN_BACKENDS`.
- `installer_wizard`: escolha, perguntas e diagnóstico.
- Mini App: lista da cadeia e mapa de modelos.

## Testes (`tests/test_omniroute_backend.py`)

| Caso | Antes | Depois |
|---|---|---|
| `omniroute` na cadeia | descartado (desconhecido) | primeiro da cadeia |
| Despacho | `ValueError`/ollama | URL sem barra final, Bearer, `auto`, sem `json_mode` |
| Redação | — | tratado como terceiro |
| Providers `/models` | sem spec | `http://localhost:20128/v1/models` com Bearer |
| Registro e segredo | ausentes | presentes |
| `hook_budget` espelha o gatekeeper | — | mesma tupla |

**Suítes:**
- `gatekeeper/test_gatekeeper.py`: 868 OK.
- pytest: verde sem regressão, fora os testes de loopback do ambiente.
- Expectativas atualizadas: roster de 8 → 9 backends e escolhas de fallback.
