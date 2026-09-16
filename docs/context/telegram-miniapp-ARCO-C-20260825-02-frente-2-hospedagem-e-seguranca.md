# Design — Frente 2: Hospedagem e segurança da Telegram Mini App

**Gap:** ARCO-C-20260825-02 (anexo, frente 2 de 3)
**Área:** Telegram Mini App híbrida — hospedagem (página estática + túnel só para API), autenticação `initData`, revalidação de estado, deep linking, isolamento, modelo de ameaças
**Estado:** design entregue 2026-08-25 por subagente `Plan`; consolidado em `telegram-miniapp-ARCO-C-20260825-02-plano-hibrido-design-unificado.md` (que prevalece em caso de divergência — em particular, os endpoints `/v1/permission/*` e a tabela `miniapp-links.json` deste anexo **não** foram adotados no plano unificado; ver lá §2)

**Requisito inviolável (verbatim):** "IMPORTANTE: NÃO MIGRAR O BOT PARA A MINI APP." Tudo abaixo é aditivo. Com a Mini App desligada (default) nenhum processo novo sobe, nenhum arquivo novo é gravado, nenhum método novo é chamado na Bot API.

**Achado prévio relevante:** em `gatekeeper.py:8406-8411`, quando o laço de espera do hook vê a entrada do ask store sair de `pending` "por outro caminho", ele devolve `ask` (terminal) — e não a decisão. Seria o único ajuste cirúrgico no guardião para honrar decisão de permissão vinda da Mini App dentro da mesma espera. (Registrado; não adotado neste arco — ver plano unificado.)

## 0. Decisões em uma página

| # | Decisão | Alternativa descartada | Motivo |
|---|---|---|---|
| D1 | Página estática pública única (`miniapp/web/`, versionada) + túnel só para a API local | Túnel servindo também o HTML | Uma hospedagem atualiza o app para todas as instalações; túnel expõe só JSON autenticado |
| D2 | Processo novo, bind **exclusivo** `127.0.0.1`, sem Bearer do broker | Endpoints no `broker_server.py` | Broker tem contrato "todo endpoint exige Bearer" (`broker_server.py:9`) e o segredo dele não pode chegar perto da internet |
| D3 | Mini App fala com o Telegram **só via `BrokerClient.bot_api`** (híbrido) ou `telegram_api` (legado) — nunca `getUpdates` | Terceiro poller | Dois `getUpdates` = 409 |
| D4 | `initData` verificado por HMAC-SHA256 **em toda request**, header `X-Telegram-Init-Data`; sem sessão/cookie | JWT/sessão após 1ª validação | Zero estado de sessão, zero fixation; janela por `auth_date` |
| D5 | Binding: `str(initData.user.id) == GATEKEEPER_REMOTE_CHAT_ID` (chat privado ⇒ user id == chat id, mesma comparação de `config_trigger.py:369-371` e `gatekeeper.py:8264-8268`) | Lista de usuários | Um dono por instalação; outro id → recusa silenciosa |
| D6 | Endereço da API chega ao frontend pelo **fragmento** da URL do botão (`#api=<host>&...`), nunca hardcode, nunca query string | Query string; arquivo de config no estático | Fragmento não vai ao servidor estático nem a logs de CDN |
| D7 | Túnel recomendado: **cloudflared named tunnel** com hostname estável; quick tunnel/ngrok/tailscale funnel suportados | VPS | Zero servidor; hostname estável evita botões mortos |
| D8 | Deep link com id opaco (`token_urlsafe`) → mapeamento server-side com TTL | Nonce/tipo/sessão no parâmetro | `start_param` é visível e copiável; nonce não pode circular |
| D9 | Decisão pela Mini App entra pelo **mesmo CAS** das stores existentes | Store paralelo | Uma única autoridade por decisão |
| D10 | Túnel/servidor fora → botões `web_app` omitidos e chat segue íntegro; página mostra "responda no chat" | Página reconectar indefinidamente | Chat é fallback permanente |

## 1. Hospedagem

### 1.1 Opções reais

| Opção | Prós | Contras honestos |
|---|---|---|
| **A. Túnel servindo tudo** | Uma peça só | Atualizar app = atualizar cada instalação; quick tunnel muda URL; HTML de casa = superfície DoS |
| **B. Estático público + túnel só API** (escolhida) | App único para todas as instalações; túnel só JSON autenticado; CDN gratuito | Duas peças; frontend precisa descobrir host da API (D6); CORS obrigatório |
| **C. VPS relay** | URL estável | Terceiro vê `initData` e decisões; custa; contradiz "100% local"; ainda precisa túnel até a máquina |
| **D. Não fazer Mini App para fluxos com backend local** | Zero exposição | Sobra só `sendData()` (Keyboard Button); `/config`, plano e pergunta exigem backend |

### 1.2 Detalhamento da Opção B

**Estático.** GitHub Pages (natural), Cloudflare Pages ou Netlify. `miniapp/web/{index.html, app.js, app.css}` — **sem** build step (JS vanilla + `telegram-web-app.js` oficial). URL entra em `GATEKEEPER_MINIAPP_STATIC_URL` de cada instalação e no BotFather de cada bot.

**Túnel.** Servidor escuta em `127.0.0.1:<porta>`; cliente de túnel na mesma máquina aponta para ela:

| Túnel | Hostname | Como o servidor descobre a URL pública | Observação |
|---|---|---|---|
| cloudflared **named tunnel** (recomendado) | Estável | `GATEKEEPER_MINIAPP_API_URL` fixa | Conta Cloudflare + domínio; TLS na borda |
| cloudflared **quick tunnel** | `*.trycloudflare.com`, muda a cada subida | `tunnel.py` lê stdout (regex `https://[a-z0-9-]+\.trycloudflare\.com`) → `miniapp-tunnel.json` | Zero cadastro; botões antigos morrem no restart |
| ngrok | Estável com domínio reservado | API local `127.0.0.1:4040/api/tunnels` | Free tem interstitial que quebra webview |
| Tailscale Funnel | `*.ts.net` estável | `tailscale funnel status --json` | Bom se já usa Tailscale |

`tunnel.py` = wrapper de subprocesso no padrão `broker_process.start_broker` (`broker_process.py:115-145`: detached, stdout no log, `FileLease("miniapp-tunnel-start")`), expõe `public_url() -> Optional[str]`. `governor/monitor.py` chama `ensure_miniapp()` no ciclo, como `_ensure_broker_if_hybrid`.

**URL do túnel → frontend sem hardcode (D6).** Backend monta o botão: `web_app.url = f"{STATIC_URL}/#api={urlquote(public_host)}&..."`. Frontend lê `location.hash`, exige `https://`, aceita host só se casar com allowlist embutida (`*.trycloudflare.com`, `*.ngrok-free.app`, `*.ngrok.app`, `*.ts.net`) **ou** confirmado pelo backend na primeira resposta (`GET whoami` devolve `api_host`; divergência → aborta).

Para Main App / Direct link (`t.me/bot/app?startapp=<id>`), a URL fixa no BotFather **já inclui o fragmento** `#api=<host estável>`; Telegram preserva o fragmento e acrescenta `tgWebAppStartParam`. Só confortável com hostname estável (D7). Com quick tunnel, Main App fica indisponível (só botões inline) — degradação documentada.

**Túnel cai (D10).** (1) `ensure_miniapp()` detecta e grava `miniapp-status.json`; (2) montagem de teclados consulta `miniapp_available()` e **omite** linha `web_app`; botões de chat permanecem; (3) botões já enviados: página carrega (CDN), fetch falha, exibe "Backend indisponível — responda pelo chat" + `openTelegramLink` + `close()`; (4) timeout do fluxo continua o do chat; (5) `doctor` ganha `miniapp_server`, `miniapp_tunnel`, `miniapp_public_probe`.

## 2. Autenticação via `initData` (HMAC-SHA256)

**Onde:** `suite_core/miniapp/initdata.py` — módulo puro (stdlib `hmac`, `hashlib`, `urllib.parse`, `json`, `time`), sem I/O.

```python
@dataclass(frozen=True)
class VerifiedInitData:
    user_id: int
    auth_date: int
    start_param: str          # "" se ausente
    query_id: str             # "" se ausente
    launch: str               # "inline_button" | "direct_link" | "unknown"

class InitDataInvalid(Exception): ...   # UMA classe; causa só no log local, classificada

def verify_init_data(raw: str, *, bot_token: str, now: float,
                     max_age_s: float, future_skew_s: float = 60.0) -> VerifiedInitData:
    # 1. raw > 8 KiB -> InitDataInvalid("too_large")
    # 2. pares = parse_qsl(raw, keep_blank_values=True, strict_parsing=True); chave duplicada -> "dup_key"
    # 3. hash = pares.pop("hash"); ausente ou não-hex de 64 -> "no_hash"
    # 4. data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pares))   # valores JÁ url-decodificados
    #    (inclui `signature` se vier — só o Ed25519 de terceiros o exclui)
    # 5. secret_key = hmac.new(b"WebAppData", bot_token.encode(), sha256).digest()
    # 6. esperado = hmac.new(secret_key, data_check_string.encode(), sha256).hexdigest()
    # 7. not compare_digest(esperado, hash) -> "bad_hash"
    # 8. now - auth_date > max_age_s -> "stale"; auth_date - now > future_skew_s -> "future"
    # 9. user = json.loads(pares["user"]); user["id"] int -> senão "no_user"
    #    (Keyboard Button / inline mode chegam SEM user: fail-closed)
```

**HMAC conferido antes de qualquer parse de `user`.** `[VERIFICAR EM TESTE MANUAL]`: campos exatos quando `signature` presente; teste usa `initData` real capturado uma vez e congelado como vetor em `tests/test_miniapp_initdata.py`.

**Janela.** `GATEKEEPER_MINIAPP_INITDATA_MAX_AGE` (duration_s, default 3600, min 60, max 86400, `critical`, não `remote_editable` — mesma classe que `GATEKEEPER_HYBRID_CONTEXT_TTL`, `config_registry.py:185-191`). 401 `stale` → frontend pede reabrir o app; sem refresh.

**Binding (D5).** `str(verified.user_id) != authorized_chat_id` → recusa silenciosa. `GATEKEEPER_REMOTE_CHAT_ID` vazio → servidor **recusa subir** (como `broker_server.main()`, `:529-531`).

**Token do bot.** Nunca chega ao frontend; `SecretStore().read()["GATEKEEPER_REMOTE_TOKEN"]` no `main()`, só em memória. `initDataUnsafe` no cliente **apenas** para tema/idioma — regra testada por grep.

## 3. Revalidação de estado — herdando nonce anti-replay e fail-closed

### 3.1 Invariantes atuais

| Invariante | Onde | Garante |
|---|---|---|
| Nonce de uso único | `gatekeeper.py:8143` (`token_hex(4)`), `:8269-8271` (`data.endswith(f":{nonce}")`) | Callback só vale para o pedido que o gerou |
| CAS única-decisão-vencedora | `:6500-6527` (`_remote_ask_cas`), sob lease em `_remote_ask_write` `:6377-6431` | Duplicado encontra estado ≠ `pending` |
| Registro antes do envio | `:6530-6536` | Nunca teclado vivo sem registro |
| Dedup de ação de estado | `:6998`, `:8273-8295` | Toggle não consome nonce |
| Timeout ⇒ `ask` | `:8413-8414`; `_remote_ask_hybrid` `:8519` | Fail-closed |
| Autorização por `from.id` antes de tudo | `:8264-8268`; `config_ui.py:292-296`; `governor/remote.py:174`; `settings_writer.set_key` `:239-242` | Não autorizado não sonda |
| Broker: Bearer por start, allowlist, `sendMessage` só chat configurado | `broker_server.py:129-130, :373-379, :423-427`; `broker_protocol.py:37-44` | Porta local não vira Bot API genérica |
| Nonce da tela `/config` | `config_ui.py:276, :300-301` | Tela antiga expira |
| Plan review: `{value}:{nonce8}`, silêncio ⇒ `DEFER` | superfície §2.7 | Nunca aprovação por timeout |

### 3.2 Como o caminho Mini App herda

**Princípio: a Mini App não tem estado próprio de decisão.** É um segundo *cliente* das mesmas stores; cada endpoint mutante exige o mesmo nonce/id que o chat exige. Handlers chamam as mesmas funções com `chat_id=<user_id verificado>`, `authorized_chat_id=<configurado>`.

| Endpoint | GET | POST — o que reusa |
|---|---|---|
| `whoami` | `{ok, api_host, lang, features}` | — |
| `config` | `config_registry.snapshot()` filtrado por `remote_editable` (já `mask`) | `settings_writer.set_key(key, value, chat_id=uid, authorized_chat_id=cfg, require_editable=True)` — allowlist, lease, backup, releitura, auditoria de graça |
| `plan/...` | plano integral | **mesma** função que o callback invoca; sem resposta continua `DEFER` |
| `permission/{nonce}` *(não adotado no plano unificado)* | entrada do ask store se `pending` | `_remote_ask_cas(nonce, (ASK_PENDING,), ASK_ANSWERED, outcome=code, via="miniapp")`; falso → 409 |

**Ajuste no guardião que seria necessário para permissão** (não adotado): bloco `gatekeeper.py:8406-8411` passar a honrar `ASK_ANSWERED` de outra superfície, mapeando `outcome` → decisão, desconhecido → `ask`. Latência de ~25s por ciclo de `getUpdates`.

**Mensagem do chat também é fechada.** Após CAS, `editMessageReplyMarkup` best-effort via broker/`telegram_api`; varredura (`_remote_ask_sweep`, `:6850`) limpa depois.

**Fail-closed do servidor.** Toda exceção → 500 `{"ok": false}` sem detalhe, log classificado (`_classifica_excecao`, `broker_server.py:66-78`). Nenhum handler devolve `allow` implícito.

**Broker allowlist.** `BOT_API_METHODS` += `setChatMenuButton`. `PROTOCOL_VERSION` inalterado; `tests/test_broker_server.py` precisa da nova entrada.

## 4. Deep linking via `startapp=<id_opaco>`

- `link_id = secrets.token_urlsafe(12)` (16 chars, alfabeto do `startapp`). Link **não** contém nada além do id.
- **TTL** = prazo natural do fluxo: permissão → `REMOTE_TIMEOUT`; plano → `decision_timeout_s`; config/status → `SESSION_TTL` da tela. Cap 200, GC no `ensure_miniapp()` (padrão `ASK_STORE_CAP`/`ASK_TOMB_TTL`, `gatekeeper.py:6232-6233`).
- **Resolução** só após `initData` válido **e** `owner == str(user_id)`. Expirado/inexistente/alheio → 404 idêntico.
- **Não é uso único**: quem impede ação dupla é o nonce/CAS, não o link.
- **Duas formas de transporte**, ambas opacas: `start_param` (Main App / Direct link) e fragmento na URL do botão inline. `start_param` em `initData` é autenticado pelo HMAC; o do fragmento não — por isso `owner` conferido no servidor em ambos.

## 5. Isolamento multiusuário na hospedagem única

**Modelo.** "Hospedagem única" = uma página estática servindo **N instalações independentes**, cada uma com seu bot, token, túnel e dono. Isolamento é estrutural: backend de A só conhece token de A e só aceita `user.id == chat_id de A`; `initData` assinado pelo bot de B nem passa no HMAC de A. Ainda assim, **toda operação escopada pelo `user_id` verificado**.

**Autorização por request:** (1) `Origin` == `GATEKEEPER_MINIAPP_STATIC_URL` exato → senão 403 antes de ler corpo; (2) rate limit não autenticado → 429; (3) `X-Telegram-Init-Data` → `verify_init_data` → falha genérica; (4) `user_id == authorized_chat_id`; (5) rate limit autenticado; (6) handler recebe `VerifiedInitData` + payload validado, nunca request bruto.

**CORS.** `Access-Control-Allow-Origin: <STATIC_URL>` (nunca `*`), `Allow-Methods: GET, POST, OPTIONS`, `Allow-Headers: Content-Type, X-Telegram-Init-Data`, `Max-Age: 600`, `Vary: Origin`, **sem** `Allow-Credentials`.

**Headers da API.** `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Content-Type: application/json; charset=utf-8`. Sem `Server`.

**CSP da página** (`<meta http-equiv>` pois GitHub Pages não permite headers; Cloudflare Pages `_headers` — usar os dois): `default-src 'self'; script-src 'self' https://telegram.org; connect-src https:; img-src 'self' data:; style-src 'self'; base-uri 'none'; form-action 'none'`.

**Rate limit** (token bucket em memória): não autenticado 30 req/min global, excedente → 429 + `sleep(0.5)`; autenticado 120/min leitura, 20/min mutação; corpo máx 64 KiB; `initData` máx 8 KiB. Não confiar em `X-Forwarded-For` para segurança.

**Loga / nunca loga:**

| Loga | Nunca loga |
|---|---|
| ts, método, path **sem query/fragmento**, status, latência | `X-Telegram-Init-Data`, `hash`, `auth_date` |
| classe do erro de auth (`no_hash/bad_hash/stale/future/no_user/uid_mismatch/origin`) | `user.id`, `first_name`, `username` |
| id opaco de card/link, `kind` | corpo de request/response, valores de config, texto de plano/comando |
| `cause` classificada de transporte | token do bot, Bearer do broker, URL do túnel com path |
| contagem de 429 | IPs |

Toda string ao log passa por `suite_core.redaction.redact_value` (`redaction.py:9-13`).

**Arquivos em disco** (`suite_dir()`, `0o600`, `atomic_write_json`): `miniapp-port.json`/`miniapp-api.json`, `miniapp-tunnel.json`, `miniapp-status.json`, `miniapp.log`. Nenhum segredo novo — `initData` **é** a credencial.

## 6. Modelo de ameaças

| Ameaça | Vetor | Mitigação | Residual |
|---|---|---|---|
| Forjar identidade do dono | POST com `initData` inventado | HMAC com chave derivada do token; nunca `initDataUnsafe` no servidor | Comprometimento do token — já é o pior caso hoje |
| Replay de `initData` | Interceptação/log de terceiro | Janela `auth_date`; TLS; `initData` nunca em URL/log; ações exigem card/nonce + CAS | Dentro da janela permite **ler**; **decidir** exige card aberto cujo id o atacante não conhece |
| Exfiltração por página adulterada | Botão apontando para outro `#api=` | Só o bot do dono cria botões no chat do dono; `initData` de outro bot é inútil; allowlist de hosts + `whoami` | Comprometimento do host estático — CSP, deploy protegido, inutilidade cruzada |
| Usuário não autorizado | Outro Telegram abre `t.me/bot/app` | `user.id != chat_id` → recusa silenciosa (D5) | Nenhum |
| Duplo clique / chat + Mini App | Dois POSTs | CAS sob lease; segundo recebe 409 | Nenhum |
| Decisão forjada sem pedido | id chutado | `token_urlsafe(16)` só existe se `open`; rate limit 20 mutações/min; 404/409 idênticos | — |
| Enumeração de chaves | GET em massa | Autenticado; `set_key` valida `remote_editable`; `snapshot()` mascara | Nenhum |
| Chave crítica pelo celular | POST em `GATEKEEPER_SUITE_DISABLED`, `_REMOTE_CHAT_ID`, `_AUTO_FLOOR`… | `require_editable=True`; registry já exclui (`:100-105, :153-160`) | Mesmo do `/config` |
| DoS no túnel | Flood público | Rate limit + tarpit; `timeout=10`; corpo 64 KiB; Cloudflare absorve L3/L4 | Túnel cai ⇒ **chat segue** (D10) |
| Escalada via broker | Alcançar `/v1/bot-api` pela internet | Túnel aponta **só** para porta da Mini App; broker loopback com Bearer nunca exposto | Nenhum novo |
| Vazamento em logs | `initData`/token em `miniapp.log` ou CDN | Tabela §5; fragmento nunca sai do browser; `redact_value` | Nenhum conhecido |
| Túnel muda URL | Quick tunnel reiniciado | Botões antigos → página de fallback → chat; D7 | UX degradada |
| XSS na página | Plano/comando renderizado | `textContent`, nunca `innerHTML`; CSP sem `unsafe-inline`; texto já redigido | Evitar libs de terceiro |

## 7. Riscos e pontos a validar

1. **[VERIFICAR]** data-check-string com `signature` presente. Confirmar com `initData` real no primeiro teste manual.
2. **Main App com quick tunnel não funciona** (URL fixa no BotFather). Empurrar para named tunnel.
3. **Governor daemon vira pai de mais processos** (broker + miniapp + túnel). Reusar `ensure_*`/hold/lease com nomes próprios.
4. **`GATEKEEPER_REMOTE_MODE=legacy`**: Mini App precisa `editMessageReplyMarkup` sem tomar `telegram-poll` — `telegram_api` direto, **nunca** `getUpdates`.
5. **npm package**: `scripts/verify-npm-package.js` lista `required`; cada arquivo novo entra lá.

## 8. Arquivos

**Novos:** `suite_core/miniapp/{__init__,initdata,server,links,process,tunnel}.py`; `miniapp/web/{index.html,app.js,app.css}`; `tests/test_miniapp_{initdata,server,links}.py`.

**Modificados:** `suite_core/remote/broker_protocol.py` (allowlist), `suite_core/config_registry.py` (chaves de hospedagem/segurança, todas `critical`), `governor/monitor.py`, `suite_core/health.py`, `scripts/verify-npm-package.js`, `docs/CONFIGURATION.md`, `.env.example`, `suite_core/config_groups.py`, `suite_core/config_help.py` (+ `_en`).

**Não tocados:** `governor/config_trigger.py`, `governor/config_ui.py`, `suite_core/settings_writer.py`, `suite_core/remote/broker_server.py`.
