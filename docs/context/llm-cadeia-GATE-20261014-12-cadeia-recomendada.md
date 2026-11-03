# GATE-20261014-12 — Cadeia de LLM recomendada (Rodada 11, Fase 11)

**Pais:**
- [GATE-20261014-05](llm-cadeia-GATE-20261014-05-backend-omniroute.md) (OmniRoute);
- [GATE-20261014-06](llm-cadeia-GATE-20261014-06-servicos-locais-sob-demanda.md) (início e parada sob demanda);
- [GATE-20261014-10](desempenho-GATE-20261014-10-menos-chamadas-ao-llm.md) (headless).

Decisão do dono: eu mostro a cadeia e você aplica. O agente não edita o `settings.json`.

## Hoje (`~/.claude/settings.json`) e o que o log de 3 dias mostra

| Item | Valor | Efeito medido |
|---|---|---|
| `GATEKEEPER_BACKEND_CHAIN` | `gemini,cerebras,openrouter,ollama` | — |
| gemini | — | falha de cota 20× |
| cerebras | — | `402 Payment required` 29×, falha permanente |
| openrouter | modelos `:free` (nemotron 550B) | mediana de **18,1s**, p90 38s, 85–90 retries de JSON |
| ollama | `GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA=240` | `ReadTimeout` de 130–240s (~30×); o serviço nem estava de pé |
| headless | timeout 180s | 28 de 29 estouraram (corrigido na Fase 9: 60s e 18s por chamada) |

## Recomendação

1. **OmniRoute primeiro**, com o modelo `auto`. Ele roteia e troca de provedor sozinho quando um
   falha, e a suíte o sobe e o desce com as sessões (Fase 5).
2. **Gemini** em seguida, ainda útil quando há cota.
3. **Ollama por último**, com teto curto. O `qwen2.5:1.5b` responde em segundos, e esperar 240s só
   segurava o hook.
4. **Fora da cadeia:**
   - **cerebras**: o 402 é de conta, não de tráfego;
   - **openrouter `:free`**: o OmniRoute já cobre o roteamento entre gratuitos, sem pagar 18s de
     mediana na cadeia.

## Comandos (rode você; a chave do OmniRoute vai para o cofre de segredos)

```
gatekeeper-suite configure --set GATEKEEPER_OMNIROUTE_API_KEY=<valor de OMNIROUTE_API_KEY em ~/.omniroute/.env>
gatekeeper-suite configure --set GATEKEEPER_BACKEND_CHAIN=omniroute,gemini,ollama
gatekeeper-suite configure --set GATEKEEPER_PER_BACKEND_TIMEOUT_OLLAMA=30
gatekeeper-suite configure --set GATEKEEPER_BACKEND_DISABLED=cerebras,openrouter
gatekeeper-suite providers check
```

**Opcionais:**
- `GATEKEEPER_OMNIROUTE_MODEL=<combo>`, para fixar um combo do OmniRoute em vez de `auto`.
- `GATEKEEPER_LOCAL_SERVICE_IDLE_S`, a carência antes de parar Ollama e OmniRoute (padrão 300s).
- `GATEKEEPER_OLLAMA_MANAGE=false` / `GATEKEEPER_OMNIROUTE_MANAGE=false`, para não gerenciar o
  serviço.

**Expectativa:**
- Decisão de LLM: mediana de ~18s para poucos segundos.
- Cauda: de 240s para 30s.
- O tempo até o card chegar ao Telegram cai junto, porque hoje ele espera a cadeia.
