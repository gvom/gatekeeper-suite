# Pesquisa — Telegram Mini App: capacidades e limites documentados

**Gap:** ARCO-C-20260822-01
**Área:** Modernização híbrida Bot + Mini App no Telegram (fase de pesquisa/planejamento — nenhum código escrito)
**Estado:** pesquisa concluída, base para plano estruturado

Fontes primárias baixadas via `defuddle` e lidas integralmente:
- `https://core.telegram.org/bots/webapps` (Bot API 9.0, "webapps.md", 1438 linhas)
- `https://core.telegram.org/bots/api` (Bot API atual, "bot-api.md", grepado + trechos lidos)
- `https://turumburum.com/blog/telegram-mini-app-beyond-the-standard-ui-designing-a-truly-native-experience` ("turumburum.md", 209 linhas, guia de UX de terceiro — não é documentação oficial)

Cada afirmação abaixo é marcada **[CONFIRMADO: fonte]** ou **[HIPÓTESE A VALIDAR]**. Nenhuma capacidade é presumida só por ser tecnicamente desejável.

---

## 1. As 7 formas de lançamento de Mini App

Todas **[CONFIRMADO: webapps.md]**.

| # | Forma | Como se abre | Acesso a dados de chat | Canal de resposta | Uso recomendado |
|---|---|---|---|---|---|
| 1 | Keyboard Button Mini App | `KeyboardButton.web_app` (só chat privado) | Nenhum InitData de chat; `sendData()` devolve payload como service message ao bot | Bot lê a service message, sem servidor externo | Formulários curtos, inputs customizados |
| 2 | Inline Button Mini App | `InlineKeyboardButton.web_app` (só chat privado) | `user` + `query_id` | `answerWebAppQuery` envia mensagem em nome do usuário e fecha o app | Serviços web completos, resultado vira mensagem |
| 3 | Menu Button | `setChatMenuButton`/BotFather `/setmenubutton`, `MenuButtonWebApp` | Igual ao inline button | `answerWebAppQuery` | Atalho persistente ao lado do campo de texto |
| 4 | Main Mini App | `t.me/bot?startapp[=cmd[&mode=compact]]`, configurado no BotFather | `start_param`/`tgWebAppStartParam`; `chat_type`/`chat_instance` p/ uso concorrente | Sem canal fixo — o app decide (CloudStorage, chamadas a serviço próprio, etc.) | Ponto de entrada principal do produto Mini App |
| 5 | Inline Mode Mini App | `InlineQueryResultsButton.web_app` em `answerInlineQuery` | **Sem acesso ao chat** | `switchInlineQuery()` para voltar ao modo inline e enviar | Compor conteúdo para enviar em qualquer chat |
| 6 | Direct Link Mini App | `t.me/bot/appname[?startapp=cmd[&mode=compact]]` | Igual ao Main Mini App | Idem | Link direto a uma "página" do produto, fora do chat do bot |
| 7 | Attachment Menu | BotFather `/setattach` | `user`+`chat`+`query_id` completos | `answerWebAppQuery` | Em produção restrito a "major advertisers" do Ad Platform; **disponível para qualquer bot só no test server environment** |

Implicação para o Arco C: a forma 7 (Attachment Menu) **não é viável em produção** para este projeto — não somos "major advertiser" — só testável em ambiente de teste. Descartar do desenho de produção; mencionar como hipótese futura caso a política do Telegram mude.

---

## 2. `window.Telegram.WebApp` — API do cliente

**[CONFIRMADO: webapps.md, seção Initializing Mini Apps + Methods + Events]**

Propriedades relevantes: `initData`/`initDataUnsafe`, `version`, `platform`, `colorScheme`, `themeParams`, `isActive`, `isExpanded`, `viewportHeight`/`viewportStableHeight`, `headerColor`/`backgroundColor`/`bottomBarColor`, `isClosingConfirmationEnabled`, `isVerticalSwipesEnabled`, `isFullscreen`, `isOrientationLocked`, `safeAreaInset`/`contentSafeAreaInset`.

Objetos: `BackButton`, `MainButton`/`SecondaryButton` (`BottomButton`), `SettingsButton`, `HapticFeedback`, `CloudStorage` (limite 1024 itens/usuário, 4096 chars/valor), `BiometricManager`, `Accelerometer`/`DeviceOrientation`/`Gyroscope`, `LocationManager`, `DeviceStorage` (Bot API 9.0+), `SecureStorage` (Bot API 9.0+).

Métodos-chave: `ready()` (chamar cedo — evita flicker), `expand()`, `close()`, `sendData()` (só Keyboard Button Mini Apps), `switchInlineQuery()`, `openLink()`, `openTelegramLink()`, `openInvoice()`, `shareToStory()`, `shareMessage()`, `showPopup()`/`showAlert()`/`showConfirm()`, `enableClosingConfirmation()`/`disableClosingConfirmation()`, `requestFullscreen()`/`exitFullscreen()`, `addToHomeScreen()`.

Eventos (`Telegram.WebApp.onEvent`) — lista completa lida linhas 914-963 de webapps.md: `activated`, `deactivated`, `themeChanged`, `viewportChanged`, `safeAreaChanged`, `contentSafeAreaChanged`, `mainButtonClicked`, `secondaryButtonClicked`, `backButtonClicked`, `settingsButtonClicked`, `invoiceClosed`, `popupClosed`, `qrTextReceived`, `scanQrPopupClosed`, `clipboardTextReceived`, `writeAccessRequested`, `contactRequested`, `biometricManagerUpdated`, `biometricAuthRequested`, `biometricTokenUpdated`, `fullscreenChanged`, `fullscreenFailed`, `homeScreenAdded`, `homeScreenChecked`, `accelerometer*`, `deviceOrientation*`, `gyroscope*`, `locationManagerUpdated`, `locationRequested`, `shareMessageSent`/`Failed`, `emojiStatusSet`/`Failed`/`AccessRequested`, `fileDownloadRequested`.

**Nenhum evento da lista trata de "app aberto a partir de notificação" ou equivalente** — não existe um evento tipo `openedFromNotification`. Isso é dado relevante para a Seção 9 abaixo.

---

## 3. Segurança — validação de `initData`

**[CONFIRMADO: webapps.md, "Validating data received via the Mini App" e "Validating data for Third-Party Use", linhas 857-912]**

- `WebAppInitData` é vazio se o Mini App foi lançado via keyboard button ou inline mode (formas 1 e 5) — **não confiar em campos de usuário nesses casos**, eles simplesmente não vêm.
- Campo `hash`: HMAC-SHA-256 de todos os campos recebidos (exceto hash), com chave secreta = HMAC-SHA-256(bot_token, "WebAppData"). O backend do bot compara. **`initDataUnsafe` no cliente nunca deve ser a fonte de verdade — é só um parse conveniente e não verificado.**
- Campo `signature` (novo): assinatura Ed25519 para terceiros validarem **sem o token do bot** — usa chave pública fixa do Telegram (chaves de teste e produção documentadas). Não relevante aqui porque o próprio backend é o dono do bot; mencionado para descartar como não aplicável.
- `auth_date` deve ser validado adicionalmente contra replay de dados antigos — a doc recomenda explicitamente checar essa idade.
- Convém notar: campos complexos vêm serializados como JSON dentro da query string.

Isso confirma e detalha o requisito do usuário: "initData validado no backend via HMAC, nunca confiar em initDataUnsafe" — **[CONFIRMADO]** integralmente, inclusive o algoritmo exato a implementar.

---

## 4. `WebAppInitData` — campos e quando vêm preenchidos

**[CONFIRMADO: webapps.md linhas 810-826]**

`query_id` (só quando `answerWebAppQuery` é aplicável — formas 2/3/7), `user`, `receiver` (só attachment menu, chat privado), `chat` (só attachment menu, grupos/supergrupos/canais), `chat_type`/`chat_instance` (só links diretos — formas 4/6), `start_param` (só attachment menu via link), `can_send_after`, `auth_date`, `hash`, `signature`.

Implicação: a forma de lançamento determina quais campos existem. O backend não pode assumir `chat_instance` presente, por exemplo, se o app foi aberto via Keyboard Button.

---

## 5. Bot API — métodos e tipos relevantes

**[CONFIRMADO: bot-api.md, trechos lidos]**

- `WebAppInfo = {url: String}` — obrigatoriamente HTTPS.
- `KeyboardButton.web_app` — **"Available in private chats only"**.
- `InlineKeyboardButton.web_app` — **"Available only in private chats between a user and the bot. Not supported for messages sent on behalf of a business account."** Sem nenhuma outra restrição documentada (nem "só em resposta a uma ação do usuário").
- `MenuButton` (union): `MenuButtonCommands` (`type=commands`), `MenuButtonWebApp` (`type=web_app`, campos `text`+`web_app: WebAppInfo` — aceita também um link `t.me` em vez de uma URL crua), `MenuButtonDefault` (`type=default`).
- `setChatMenuButton(chat_id?, menu_button?) → True` — sem `chat_id`, define o botão padrão do bot (todos os chats sem botão individual).
- `getChatMenuButton(chat_id?) → MenuButton`.
- `answerWebAppQuery(web_app_query_id, result: InlineQueryResult) → SentWebAppMessage`.
- `savePreparedInlineMessage(user_id, result, allow_user_chats?, allow_bot_chats?, allow_group_chats?, allow_channel_chats?) → PreparedInlineMessage`.
- `InlineQueryResultsButton.web_app` — Mini App lançado em modo inline pode `switchInlineQuery` para voltar ao chat de origem.

---

## 6. Notificação push abrindo Mini App em tela específica — pergunta central do usuário

**Pergunta original:** o dono pediu investigação cautelosa, proibindo presumir uma arquitetura que dependa de "clique em notificação abrindo tela específica" sem confirmação documental clara.

**Achado, agora fechado:**

- **[CONFIRMADO: bot-api.md]** `InlineKeyboardButton.web_app` é utilizável em **qualquer** `sendMessage` para um chat privado com o bot — a doc não distingue mensagens enviadas em resposta a uma interação do usuário de mensagens enviadas de forma autônoma (push, por exemplo o `RemoteInteractionBridge.notify()` do próprio projeto). A única restrição documentada é "chat privado" e "não em nome de conta business".
- **[CONFIRMADO: webapps.md]** A URL de um Mini App (`WebAppInfo.url`) pode carregar query params arbitrários definidos por quem constrói o botão — o roteamento para uma tela específica dentro do Mini App é responsabilidade do próprio app (client-side, lendo `location.search` ou o hash da URL ao inicializar). Isso é o mesmo mecanismo do `start_param`/`tgWebAppStartParam`, só que fixado na URL do botão em vez de vir de um `startapp=`.
- **[CONFIRMADO: webapps.md, lista de eventos linhas 914-963]** Não existe evento do tipo "Mini App aberto a partir de uma notificação" nem qualquer sinal client-side que diferencie "abri por notificação" de "abri pelo menu". A única forma de o app saber "para onde ir" é o que veio codificado na própria URL do botão (query params) ou no `start_param` — **não há canal adicional, "mais rico", documentado para esse propósito**.
- **[CONFIRMADO: bot-api.md]** `editMessageReplyMarkup`/`editMessageText` permitem adicionar/trocar esse botão depois de a mensagem já ter sido enviada — útil se o estado mudar antes do clique.

**Classificação final:** a arquitetura "notificação push com botão que abre o Mini App numa tela específica, via query params na URL" está **[CONFIRMADO]** como tecnicamente suportada pela Bot API, sem depender de capacidade de clique em notificação não documentada — porque não é a notificação do sistema operacional que carrega a informação de destino, é o próprio botão inline do Telegram, que é uma primitiva de mensagem normal e documentada. Isso é diferente e mais fraco do que "deep link nativo disparado pelo SO" — é: o bot manda uma mensagem de texto comum com um botão; o botão tem uma URL; a URL leva a Mini App a abrir já sabendo (via query string) que tela mostrar. Não depende de nenhum evento ou callback especial do sistema de notificações do Telegram/celular.

**O que continua como hipótese a não presumir:** nada na documentação garante que o **SO** (iOS/Android) entrega uma notificação nativa "clicável" que, ao ser tocada fora do app, redireciona automaticamente para o Mini App — isso é comportamento do cliente Telegram (app nativo) ao processar mensagens novas, não documentado como parte da Bot API. Na prática, a experiência observável — mensagem chega, usuário toca na notificação do SO, abre o chat do Telegram naquela conversa, o botão inline está ali, ele toca no botão — é a cadeia real, e ela **não pula direto para o Mini App a partir da notificação do SO**: sempre passa pela mensagem no chat primeiro. **[HIPÓTESE A VALIDAR EM TESTE MANUAL]**: se o cliente Telegram (Android/iOS/Desktop) oferece algum atalho de "notificação → Mini App direto" sem passar pelo chat — não documentado, deve ser tratado como não disponível até confirmação empírica, e a arquitetura não deve depender disso.

**Recomendação de design (não depende da hipótese em aberto):** notificações push que precisam levar a uma tela específica do Mini App devem usar `sendMessage` com `reply_markup: {inline_keyboard: [[{text: ..., web_app: {url: "<mini-app-url>?screen=<id>"}}]]}`. O usuário abre a notificação do SO → cai no chat → vê o botão → toca → Mini App abre já na tela certa. Isso satisfaz o requisito sem inventar nenhuma capacidade não documentada.

---

## 7. OIDC / "Login with Telegram" — mecanismo separado, fora de escopo de auth do Mini App

**[CONFIRMADO: webapps.md, seção Telegram Login / OIDC, linhas ~1220-1303]**

- É um mecanismo para **sites externos** autenticarem usuários via identidade do Telegram — usa um widget JS (`telegram-login.js`) ou o protocolo padrão OpenID Connect (Authorization Code Flow + PKCE), compatível com Keycloak/Authentik/Auth0 etc.
- Requer registro de "Allowed URLs" no BotFather (Bot Settings → Web Login), que fornece Client ID e Client Secret.
- Devolve um `id_token` (JWT) que o backend do site deve validar (`Validating ID tokens` — Telegram assina o JWT).
- **Não tem relação com a validação de `initData` do Mini App.** São dois mecanismos de autenticação totalmente diferentes: `initData`+HMAC é para o Mini App (dentro do Telegram) confirmar ao próprio backend do bot quem está usando o app; OIDC é para permitir "Entrar com Telegram" em um site qualquer fora do ecossistema do bot.
- Conclusão para a arquitetura do Arco C: **irrelevante para a autenticação combinada bot+Mini App**, porque o Mini App já roda dentro do Telegram e usa `initData`. OIDC só entraria em cena se o projeto quisesse oferecer "login com Telegram" numa superfície *fora* do Telegram (ex.: um painel web separado) — não é isso que foi pedido. Registrar como descartado, não como gap.

---

## 8. UX — diretrizes do guia de terceiro (turumburum.md)

**Nota de proveniência:** este é conteúdo de um blog de terceiro, não documentação oficial — tratado como recomendação de design, não como fato de plataforma.

- Conceito "App-in-App": evitar "foreign interface"/"efeito phishing" — a UI deve parecer parte do Telegram, não um browser embutido genérico.
- `ready()` cedo evita flicker de carregamento.
- `MainButton` nativo tem mais confiança/conversão que botões customizados no rodapé.
- `HapticFeedback` contribui para sensação "premium".
- `enableClosingConfirmation()` recomendado em checkout/formulários longos/gameplay — não em toda tela (fricção desnecessária se usado sempre).
- Notificações com "Contextual Opt-in" — nunca pedir permissão de notificação no primeiro launch; a ideia é criar um "loop" chat↔app (mensagem chama de volta ao app, app pode levar de volta ao chat).
- iOS "Accidental Closure": swipe horizontal da borda fecha o app sem confirmação — mitigar com margens seguras nas bordas, indicadores visuais, ou travando gestos verticais/horizontais quando apropriado (`isVerticalSwipesEnabled`).
- Core Web Vitals como meta de performance: LCP ≤ 2.5s, INP ≤ 200ms.
- WCAG 2.2, contraste mínimo 4.5:1.
- Estratégia "Just-in-Time" para pedir dados sensíveis (localização, contatos, biometria) — nunca no primeiro launch, só no momento em que o recurso é de fato necessário.
- Usar `showPopup`/`showAlert`/`showConfirm` nativos para confirmações de segurança, não modais HTML customizados (mais confiável visualmente e reduz sensação de "site genérico").
- Nunca redirecionar para fora do "walled garden" do Telegram em pagamentos ou autenticação — usar `openInvoice()` para cobrança, nunca um link externo para um gateway de pagamento em iframe/redirect.

---

## Resumo do que muda de "hipótese" para "fechado" nesta pesquisa

| Pergunta em aberto no início do Arco C | Resolução |
|---|---|
| Notificação push pode abrir Mini App em tela específica? | **[CONFIRMADO]** via botão inline com URL parametrizada em qualquer `sendMessage` a chat privado — não depende de nenhuma capacidade de clique em notificação do SO |
| Existe evento client-side "abri via notificação"? | **[CONFIRMADO — não existe]**, lista completa de eventos não tem esse caso; roteamento é só via query string da URL do botão |
| OIDC é parte da arquitetura de auth do Mini App? | **[CONFIRMADO — não é]**, mecanismo separado para login em sites externos |
| Attachment Menu (forma 7) é viável em produção? | **[CONFIRMADO — não]**, restrito a "major advertisers"; só disponível a qualquer bot no test server |
| Algoritmo de validação de `initData` | **[CONFIRMADO]**, HMAC-SHA-256 com chave derivada do bot token + constante `"WebAppData"`, mais checagem de `auth_date` |
