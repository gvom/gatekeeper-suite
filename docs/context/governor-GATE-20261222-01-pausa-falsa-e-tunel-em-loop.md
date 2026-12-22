# GATE-20261222-01 — Pausa falsa com uso baixo e túnel reciclado sem parar

**Estado:** corrigido no código; vale depois de reinstalar como admin e reiniciar o governor.

**Origem:** conferência dos logs para os itens do [GATE-20261104-02](pendencias-GATE-20261104-02-confirmacao-pelo-dono.md).

## 1. Governor pausava com uso real de 42–93%

**Evidência** (`governor.log`, desde 05/11): 70 `RESUME reason=condition_cleared` com uso real abaixo
de 95%. Exemplos:

| PAUSE (UTC) | Efetivo | Uso real 30s depois | RESUME |
|---|---|---|---|
| 16/12 04:41:51 (5h) | 100 | 42 | 04:44:30 |
| 19/12 15:41:38 (semana) | 100 | 51 | 15:43:40 |
| 19/12 15:55:12 (semana) | 100 | 54 | 15:57:14 |

**Causa:**
- O uso efetivo soma `chamadas em andamento × 1%`, sem teto. Ir de 52 a 100 exige ~48 chamadas
  contadas; pelo ritmo, exigiria quase 100%/min.
- A contagem também vaza: só `PostToolUse` remove o marcador, e esse evento não dispara quando a
  ferramenta falha. O marcador fica até o TTL de 5 min.
- Não foi medido quanto de cada pausa veio de marcador órfão e quanto de chamadas paralelas reais.
  A correção cobre os dois casos.

**Correção:**
- `governor/decision.py`: o piso por chamada soma no máximo `MAX_INFLIGHT_FLOOR` (4 pontos, ou o
  valor configurado por chamada, se for maior). O
  consumo pelo ritmo observado continua sem teto.
- `install.py`: `governor_inflight_end.py` também em `PostToolUseFailure`.
- Chamada **negada** ainda deixa marcador até o TTL; com o teto, o efeito é de no máximo 4 pontos.

## 2. Túnel da Mini App recriado a cada ~2,5 min

**Evidência:** 79 recriações em 15/12, 37 em 18/12 e de novo em 22/12 desde o boot.

**Causa externa (22/12):**
- o `cloudflared` registra a conexão, e a API local responde 200;
- o DNS autoritativo de `trycloudflare.com` responde NXDOMAIN para o hostname novo (também por DoH em
  1.1.1.1 e 8.8.8.8), e a borda devolve 530;
- dois túneis de teste, sem ninguém reciclar, seguiram em NXDOMAIN por 7 min. Não é propagação lenta
  nem rede local.

**Defeito nosso:** reciclar não cura isso, e o daemon matava o túnel sem recuo.

**Correção:** `suite_core/miniapp/tunnel.py` dobra a espera a cada reciclagem sem uma sonda boa no
meio (4 min, 8 min… até 30 min). Uma sonda boa zera. A volta de suspensão continua reciclando na hora.
Toda partida também descarta a URL do túnel anterior: sem isso, um `cloudflared` que morresse sozinho
deixava a URL velha gravada e a nova nunca era lida.

**O que a correção não resolve:** enquanto a Cloudflare não publicar o hostname, a Mini App fica
fora do ar. A solução estável é hostname fixo (named tunnel) em `GATEKEEPER_MINIAPP_API_URL`.

## Testes

- 8 novos: teto do piso, custo configurado acima do teto, ritmo alto sem teto, recuo das reciclagens,
  recuo sem URL anunciada, recuo zerado, URL velha descartada, evento de falha.
- Suíte de 22/12: pytest 2674 passaram, 6 falharam; autoteste do gatekeeper 857 OK; npm sem falhas.
  Os ajustes da revisão de código vieram depois; neles rodaram só as suítes de túnel, governor e
  instalador.
- Das 6 falhas, 5 se repetem no commit anterior: `test_config_ui` (2), `test_monitor` watchdog (2) e
  `RealTranscriptTests` (1).
- A sexta, `test_pre_tool_use_produz_a_mesma_decisao`, é instável: 1 falha e 2 passes seguidos com o
  mesmo código.

## Para valer

1. Reinstalar como admin.
2. `gatekeeper-suite governor restart`.
3. Conferir: nenhum par PAUSE/RESUME `condition_cleared` com uso real abaixo de ~95%.
