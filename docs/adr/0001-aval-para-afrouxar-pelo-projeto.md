# A política do projeto só afrouxa com aval do dono

A política do projeto viaja com o repositório, então quem a escreveu pode não ser o dono do computador. Decidi que ela pode restringir o modo da sessão sempre, mas só pode afrouxá-lo depois do aval do dono neste computador, válido para aquele arquivo e aquele conteúdo.

## Opções consideradas

- **Só restringir:** mais simples, mas tira de quem usa a política para ligar o autônomo.
- **Obedecer nos dois sentidos, como antes:** sem atrito, mas o repositório decidiria sozinho quanto o agente pode fazer.

## Consequências

- Mudar a política exige novo aval, inclusive depois de atualizar o repositório.
- O aval dado no chat vale só naquela sessão. Agente e dono usam a mesma conta do computador, então um comando digitado pode ser forjado. O permanente vem do Telegram ou da Mini App, que conferem a conta do dono.
- `policy set` não vale como aval, porque o agente também poderia executá-lo.
