# Sondagem: formato real do payload de elicitação MCP com campos

**Fase:** Fase 1 da Rodada 4 ("dívidas registradas do Arco C") — plano
`C:\Users\gvome\.claude\plans\clever-meandering-glade.md`
**Objetivo:** confirmar, contra a especificação oficial do MCP (não por observação de um evento ao
vivo — nenhum ficou disponível durante a sondagem), qual subconjunto de JSON Schema a elicitação
com campos realmente permite, antes de decidir se/como construir uma UI remota pra ela.

## Estado atual do código

`_handle_elicitation_event_inner` (`gatekeeper/gatekeeper.py:7837-7865`) já distingue os dois
casos: sem campos vai pro Telegram (funciona); com campos (`_elicitation_has_fields()`, checando
`ELICITATION_FIELD_KEYS = ("requestedSchema", "requested_schema", "schema", "fields",
"properties")`) só loga e cai pro terminal — nenhum caminho remoto.

## O que a especificação do MCP diz (fonte: Context7,
`/modelcontextprotocol/modelcontextprotocol`, versão `2026-07-28`)

**A restrição documentada é literal e favorável.** Do arquivo
`docs/specification/2026-07-28/client/elicitation.mdx`:

> The `requestedSchema` parameter allows servers to define the structure of an expected response
> using a restricted subset of JSON Schema. To ensure a simplified user experience, these schemas
> are limited to **flat objects containing only primitive properties**.

Ou seja: sem aninhamento, sem `$ref`, sem `oneOf`/`allOf`/`anyOf`, sempre `type: "object"` no
topo com `properties` diretas. Confirma (e descarta) a preocupação original que motivou adiar este
item — "JSON Schema arbitrário é problema grande" não se aplica aqui, porque o protocolo já não
permite JSON Schema arbitrário.

### Os 4 tipos primitivos permitidos (`StringSchema`/`NumberSchema`/`BooleanSchema`/`EnumSchema`)

```typescript
interface StringSchema {
  type: "string";
  title?: string; description?: string;
  minLength?: number; maxLength?: number;
  format?: "email" | "uri" | "date" | "date-time";
  default?: string;
}
interface NumberSchema {
  type: "number" | "integer";
  title?: string; description?: string;
  minimum?: number; maximum?: number;
  default?: number;
}
interface BooleanSchema {
  type: "boolean";
  title?: string; description?: string;
  default?: boolean;
}
interface EnumSchema {
  type: "string";
  title?: string; description?: string;
  enum: string[]; enumNames?: string[];
  default?: string;  // precisa estar em enum[]
}
```

Uma proposta já mesclada (SEP-1330) estende `ElicitResult` pra aceitar `string[]` no `content`,
habilitando **multi-seleção de enum** (`content?: { [key: string]: string | number | boolean |
string[] }`).

## Achado principal: mapeamento direto contra os controles já construídos nas Rodadas 1-3

Cada tipo primitivo da elicitação bate, sem ajuste nenhum de conceito, com um controle nativo que
a Mini App já tem, construído por outro motivo:

| Tipo do schema MCP | Controle da Mini App já existente | Onde |
|---|---|---|
| `BooleanSchema` | Switch | Fase 9 (`attachEditor`, branch `bool`) |
| `EnumSchema` (`enum: string[]`) | `<select>` | Fase 9 (branch `enum`) |
| `NumberSchema` (com `minimum`/`maximum`) | Range + stepper `−`/`+` | Fase 9 + Fase 14 |
| `NumberSchema` (sem limite) | `<input type=number>` + stepper | Fase 9 + Fase 14 |
| `StringSchema` (livre, com `minLength`/`maxLength`) | Diálogo de texto (chip + `<dialog>`) | Fase 9 |
| `StringSchema` (`format: "date"`/`"date-time"`) | `<input type=date>`/`<input type=datetime-local>` nativo — não construído ainda, mas é HTML puro, sem framework | — |
| `EnumSchema` multi-seleção (SEP-1330) | Chips de multi-seleção | Fase 15 |

Nenhum tipo primitivo do protocolo fica sem controle equivalente já pronto ou trivial de adaptar
(inputs de data/e-mail nativos do HTML cobrem os `format` restantes sem código novo de UI).

## Conclusão e recomendação

O medo original ("formulário dinâmico de JSON Schema arbitrário é trabalho grande") não se
confirma — o protocolo já restringe o problema exatamente ao ponto que o vocabulário de controles
desta Mini App já cobre. Construir a feature completa (quando decidido) seria: uma rota nova que
recebe o evento de elicitação com campos, um mapeamento `type`(+`enum`+`format`) → controle (igual
ao já existente em `attachEditor()`, só que gerando os campos a partir do `requestedSchema` em vez
de a partir do `config_registry`), e enviar de volta `content` no formato de `ElicitResult`. Não é
mais um problema de "schema arbitrário", é reaproveitamento de componente.

**Isto não autoriza construir a feature agora** — Fase 1 termina aqui, como pesquisa. Decisão de
abrir uma fase própria pra ela fica para quando o dono revisar este achado.
