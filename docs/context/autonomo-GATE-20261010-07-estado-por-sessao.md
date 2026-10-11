# GATE-20261010-07 — Modo autônomo e piso por sessão (Rodada 10, Fase 4)

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md`, Fase 4. Depende da
[GATE-20261010-06](telegram-miniapp-GATE-20261010-06-sessoes-vivas.md), que fornece o cwd da sessão
pelo registro.

## Pedido do dono

Mostrar, em cada sessão aberta na Mini App, se o modo automático está ligado e em qual piso, e
permitir ligar, desligar e trocar o piso por sessão.

## Causa de base

O estado ficava em `gatekeeper_session.json`, um arquivo **único** com um só `session_id` e sem lock:
- O último escritor vencia.
- O `HMAC(sid)` da sessão anterior deixava de casar.
- Ligar o autônomo na sessão B desligava o da sessão A sem aviso.

Também não havia rota REST para o estado: ele só mudava pelos botões A/U/B/C de um card de permissão.

## O que mudou

**`suite_core/session_auto.py` (novo)**
- Estado em `gatekeeper_session_auto.json`: um mapa `sid -> {enabled, sig, ts, floor, updatedAt}`.
- O nome continua na família `gatekeeper_session*`, que o `guard_state` já cobre.
- A assinatura é o mesmo `HMAC(chave, sid)` de antes. Assinatura adulterada, copiada de outra sessão
  ou com TTL vencido conta como **desligado**, nunca como "sem registro". Assim um registro
  adulterado não cai no formato antigo e não herda o estado dele.
- Escrita sob `FileLease` e atômica. A lista é limitada a 200 sessões.
- Chave ausente: a leitura nega. A escrita cria a chave com `O_EXCL` e nunca usa o fallback fixo.

**`gatekeeper/gatekeeper.py`**
- `_is_autonomous`: depois da âncora `if not session_id: return False`, consulta o estado por sessão.
  Sem registro, cai no formato antigo, então a migração não desliga quem já estava ligado.
- `_auto_floor`: mescla o piso da sessão antes da âncora `val = data.get("auto_floor")…`. O hardener
  injeta a política de projeto **depois** dela, e a política continua vencendo. Isso foi conferido no
  arquivo endurecido.
- `_apply_autonomous`, `_apply_floor` e `_shift_floor` gravam por sessão. Sem `suite_core`, gravam no
  formato antigo.
- `SESSION_FILE` passou a ser gravado de forma atômica (tmp + `os.replace`).

**`suite_core/miniapp/routes_sessions.py` (novo), registrado no `api_server`**
- `GET /v1/miniapp/sessions-auto/<sid>` e `POST /v1/miniapp/sessions-auto/<sid>` com corpo
  `{enabled?, floor?}`.
- O `sid` é validado contra o registro de sessões vivas, o que recusa `.` e `..`.
- Piso ou autônomo fixado pelo `.gatekeeper-suite.json` do cwd da sessão devolve `409` e não grava.
- Cada mudança gera o evento de telemetria `miniapp_session_auto`.

## Verificação

`tests/test_session_auto.py` tem 14 testes:
- **Store:**
  - duas sessões não se sobrescrevem;
  - sem registro devolve `None`;
  - assinatura adulterada ou copiada vale `False`;
  - TTL vencido;
  - `sid` com caminho é recusado.
- **Hook:**
  - lê o estado por sessão. Era RED no código antigo: a sessão B desligava a A;
  - o formato antigo continua valendo;
  - `_shift_floor` atua por sessão. Era RED no código antigo;
  - no arquivo **endurecido**, a política de projeto vence a sessão.
- **Rotas:**
  - GET e POST;
  - sessão fechada devolve 404;
  - piso fixado devolve 409 e não grava;
  - corpo inválido devolve 400.

Regressão:
- `gatekeeper/test_gatekeeper.py`: 852 OK / 0 FAIL.
- Suítes de hardening, instalador, política e resolvedor: 168 passed.

**Pendente:** o chip "Autônomo · piso X", o switch e o select no card entram na passada de UI das
Fases 4–8.
