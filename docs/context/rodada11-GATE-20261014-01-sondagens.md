# GATE-20261014-01 — Sondagens da Rodada 11

**Plano:** `C:\Users\gvome\.claude\plans\clever-meandering-glade.md` (Rodada 11), Fase 0.

## 0.1 OmniRoute (`omniroute` 3.8.51, npm global)

- CLI: `omniroute serve --port <p> --no-open --daemon`, `omniroute stop`, `omniroute status`, `omniroute health`.
- `serve` recusa subir se a porta já tem um servidor saudável. Ele mesmo grava os pid files
  `server` e `supervisor` (`bin/cli/utils/pid.mjs`).
- `stop` lê esses pid files. Sem eles, procura quem escuta na porta (`netstat -ano`) e encerra.
  Ou seja, `stop` derruba **qualquer** OmniRoute na porta, inclusive o que a tarefa agendada
  `OmniRouteServer` subiu.
- Saúde: `GET /api/health` → 200 `{"status":"ok"}` sem chave.
- API OpenAI-compatível em `http://localhost:20128/v1`. `/v1/models` exige
  `Authorization: Bearer <OMNIROUTE_API_KEY>`, porque `REQUIRE_API_KEY` está ativo em
  `~/.omniroute/.env`.

**Decisão de desenho:**
- A suíte só chama `omniroute stop` quando foi ela que subiu o serviço: a sonda de saúde falhou
  antes do `serve`, e o marcador `local_services/omniroute.json` foi gravado.
- Serviço que já estava de pé fica intocado.

## 0.2 Ollama

- `ollama.exe` está em `%LOCALAPPDATA%\Programs\Ollama`. `ollama serve` sobe a API em `:11434`.
  O app de bandeja (`ollama app.exe`) também sobe o `serve`, mas não é necessário.
- A suíte inicia `ollama serve` destacado e guarda o pid e o procStart. Para parar, usa
  `taskkill /T /F` nesse pid. Uma instância iniciada pelo app de bandeja ou por outro processo
  não tem marcador e não é parada.
- Sonda: `GET /api/tags`, a mesma de `_ollama_is_reachable`.

## 0.3 Headless `claude -p` (2.1.299)

- `--bare` pula hooks de settings e de plugins, LSP, sync de plugins, auto-memória e prefetch.
  **Mas** a autenticação passa a ser estritamente `ANTHROPIC_API_KEY` ou `apiKeyHelper`: OAuth e
  keychain nunca são lidos.
- Por isso o `--bare` só vale quando há `ANTHROPIC_API_KEY`. Com assinatura (OAuth), o ganho vem de:
  - teto de tempo menor;
  - os hooks da própria suíte saírem cedo dentro do filho headless: a variável
    `GATEKEEPER_HEADLESS_CHILD=1` vira atalho no lançador.

## 0.4 AskUserQuestion

- `tool_input`: `questions[]` com `question`, `header`, `options[]` (`label`, `description`,
  `preview` opcional) e `multiSelect`.
- A resposta vai em `updatedInput` (junto com `permissionDecision: allow`):
  - `answers` é um mapa `pergunta → texto`. Multi-seleção vai com rótulos separados por `", "`.
    "Outro" é o texto livre digitado.
  - `annotations` é um mapa `pergunta → {notes?, preview?}`.
- `questions` deve ser devolvido sem alteração.

## 0.5 Hooks assíncronos

- `"async": true` existe em hooks `type: "command"`
  (<https://code.claude.com/docs/en/hooks>, seção "Run hooks in the background").
- O hook roda em segundo plano, e os campos de decisão não têm efeito.
- Serve para `governor_inflight_end` (PostToolUse, só registra).
