# GATE-20261014-09 — Hooks mais leves (Rodada 11, Fase 8)

**Pai:** investigação de lentidão da Rodada 11 (743 decisões em 3 dias, 144 min bloqueados). Esta
fase cuida do custo fixo por processo. A cadeia de LLM fica nas Fases 9 e 11.

## Causa

O custo era de ~1s por processo de hook, pago 2 a 3 vezes a cada Bash ou Edit e uma vez a cada
prompt:
- O `gatekeeper.py` roda como `__main__`, e script nunca reaproveita `.pyc`. Compilar os ~500KB
  custa 430–730ms a cada execução.
- `import bashlex` custava 200–500ms (reconstrói as tabelas LALR) e `import httpx` ~300ms, no topo
  do módulo, inclusive em PostToolUse, UserPromptSubmit e Read, que não usam nenhum dos dois.
- PostToolUse e UserPromptSubmit pagavam o carregamento completo para, na maioria das vezes, não
  fazer nada.
- `governor_inflight_end` (PostToolUse `*`) segurava ~0,8s a cada ferramenta só para registrar o
  fim da chamada.
- O aviso `[CONFIG]` era "uma vez por processo": 969 linhas iguais no log.

## Correção

**Lançador `run_gatekeeper.py`:**
- Importa `gatekeeper` como módulo e usa o `__pycache__`. O instalador pré-compila o `.pyc` depois
  de endurecer a cópia.
- O nome contém "gatekeeper.py" de propósito: health, uninstall e a detecção de hooks da suíte
  procuram esse trecho no comando.
- Atalhos antes do import pesado:
  - `GATEKEEPER_INSIDE=1`;
  - UserPromptSubmit que não é `gk …`, com a mesma regex de `_PROMPT_CMD_RE` (contrato em teste);
  - PostToolUse sem live na sessão e sem fechamento remoto.
- Na dúvida ou em erro, cai no gatekeeper completo.

**Import tardio:**
- `_LazyModule("bashlex")` e `_LazyModule("httpx")` importam no primeiro acesso.
- A disponibilidade vem de `importlib.util.find_spec`.
- O hardener (`scripts/harden_gatekeeper.py`) gera a mesma forma tardia e continua sem chamar pip.

**Outras mudanças:**
- `governor_inflight_end` agora roda com `"async": true` (sondagem 0.5).
- `[CONFIG]`: o mesmo conjunto de avisos sai uma vez por dia (`gatekeeper_config_warned.json`).
- Os 8 registros do gatekeeper em `install.py` passam a apontar para `GATEKEEPER_LAUNCHER`.
- O lançador entra em `MANAGED_SCRIPTS` (instalação e health) e na lista do uninstall.

## Medição (mediana de 7 processos, Python 3.14, Windows; máquina com carga variável)

| Evento | `gatekeeper.py` direto | `run_gatekeeper.py` |
|---|---|---|
| UserPromptSubmit (não é `gk`) | 1271 / 1696 ms | 359 / 808 ms |
| PostToolUse (sem live/remoto) | 1450 / 1726 ms | 1080 / 1110 ms |
| PreToolUse Bash na whitelist | 974 / 1844 ms | 623 / 1347 ms |

Os dois números de cada célula são as duas rodadas medidas, porque a carga da máquina mudou entre
elas.

No PostToolUse, o gatekeeper nem chega a ser importado (confirmado com `-X importtime`). O que sobra
é:
- a partida do interpretador nesta máquina;
- `suite_core.live_mirror` → `paths` → `tempfile`/`shutil`, ~150–300ms.

Com o `async` do `inflight_end`, cada ferramenta deixa de esperar mais ~0,8s.

## Testes (`tests/test_hook_startup_r11.py`, 11)

- Importar o módulo não carrega `bashlex` nem `httpx`. Os dois carregam no uso, e `HAS_HTTPX` sai
  sem import.
- A cópia endurecida também é tardia e não tem `pip install`.
- A regex do comando `gk` é idêntica no gatekeeper e no lançador.
- Atalhos: prompt comum sai cedo, `gk status` não sai, PreToolUse não sai, e PostToolUse com live
  ligado não sai.
- `gk help` pelo lançador dá o mesmo rc (2) e o mesmo stdout que o gatekeeper direto. PreToolUse
  dá a mesma decisão.
- O instalador aponta para o lançador e registra `"async": True`.
- O aviso `[CONFIG]` sai uma vez entre dois "processos".

**Suítes:**
- pytest completo: 2155 passed, fora os testes de loopback do ambiente.
- `gatekeeper/test_gatekeeper.py`: 867–868 OK. As 1–2 falhas variam de execução para execução,
  sempre em testes de polling remoto com prazo (`allow remoto`, `replay U`, `clique no card novo`).
  A base sem esta fase (`git stash`) falha do mesmo jeito sob a mesma carga, então é ruído de
  tempo da máquina, não regressão.

## Achado (registrado, sem mudança)

- O `plan_mutation_gate` (PreToolUse, timeout 30s) estourou o tempo durante um pico de carga da
  máquina, com Chrome headless e pytest rodando juntos.
- Com `onFailure: block` (hardened), um Edit foi bloqueado.
- Com a revisão desligada, o gate retorna logo depois de ler a config, em ~2,3s medidos. Não é
  lógica lenta.
- O `block` é intencional no hardened. Fica registrado para o dono decidir se o
  `plan_mutation_gate` entra em `ON_FAILURE_SKIP_SCRIPTS` quando a revisão está desligada.

**Para valer:** reinstalar. O comando registrado muda para `run_gatekeeper.py`.
