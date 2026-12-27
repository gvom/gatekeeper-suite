# Gatekeeper Suite

O Gatekeeper decide o que uma sessão do Claude Code pode fazer sozinha e leva ao dono o que precisa dele, no terminal, no Telegram ou na Mini App.

## Linguagem

**Modo da sessão**:
Quanto a sessão decide sem o dono. Tem três valores: Manual, Autônomo e Autônomo total.
_Evitar_: autonomia, estado do autônomo, nível

**Modo fixado**:
Modo da sessão definido pela política do projeto; não muda pelas telas nem pelo chat.
_Evitar_: travado, forçado

**Política do projeto**:
O que um repositório declara sobre o modo das sessões abertas nele. Restringir vale sempre; afrouxar depende do aval do dono.
_Evitar_: configuração do projeto, override

**Aval**:
Aceite do dono, neste computador, para que uma política do projeto afrouxe o modo da sessão. Perde a validade quando a política muda.
_Evitar_: aprovação (reservada a pedidos e planos), confiança
