# P07 — Config: auditoria de redundâncias + CLI standalone + modo avançado + disable (tópicos 8-config, 9)

## 1. Contexto

**Dono (t8-config):** analisar as configurações atuais buscando redundâncias/simplificações
sem afetar o uso; adicionar ao CLI um comando SÓ de configuração (sem passar pela instalação),
capaz de mudar qualquer config da suite instalada, **inclusive desabilitar a suite**.
**Dono (t9):** configuração avançada no CLI que permite modificar TODAS as chaves
individualmente.

Fatos ancorados: `install.py --configure-only` JÁ existe (:764 — "update hooks/config without
copying code or installing deps") — mas ainda entra no fluxo do wizard. `/config` do Telegram
(config_ui.py) edita um subconjunto. config_registry.py (655 linhas) + config_groups.py
(grupos com rótulos, teste de soma grupos=total). ATENÇÃO ao aprendizado de 2026-08-18:
fluxos parciais JÁ NÃO apagam config não mencionada (contrato "não mencionado FICA; vazio
REMOVE" — suite_core/secrets.py + install.py merge_settings); o comando novo DEVE usar
`settings_writer._write_settings_env` (escrita cirúrgica) e `SecretStore.merge`.

## 2. Etapa 0 — Revalidação

1. Inventário: contar chaves do registry (`python -c` importando config_registry) e listar
   grupos; conferir paridade com .env.example e docs/CONFIGURATION.md.
2. Testar `install.py --configure-only` hoje: o que pergunta, o que preserva.
3. Existe caminho de DESABILITAR sem desinstalar? (rg "disable" install.py/suite_cli.py;
   hardened mantém hooks na política — desabilitar = remover fragmento da política? modo
   inerte por env?).

## 3. Investigação

- **Auditoria de redundância** (entregável em doc): para cada chave — quem lê, default,
  par/dependência; candidatas: `GATEKEEPER_BACKEND` vs primeiro item da `BACKEND_CHAIN`
  (redundante?); `FALLBACK_ENABLED`+`FALLBACK_BACKEND` vs chain (legado?); TIMEOUTs
  sobrepostos (GATEKEEPER_TIMEOUT vs PER_BACKEND_TIMEOUT_*); flags NOTIFY_* (5 chaves →
  1 lista?); duplicação de default entre gatekeeper.py e registry.
- **Desabilitar a suite**: opções — (a) env mestre `GATEKEEPER_SUITE_DISABLED=true` checado
  no topo de cada hook (retorno imediato passthrough); (b) remover hooks da política
  (precisa admin no hardened). Recomendação: (a) para toggle rápido + doc de (b) para
  remoção real.
- Como o wizard visual/plain lista chaves (reusar prompts) para o modo avançado.

## 4. Desenho proposto (mínimo)

- `suite_cli.py configure` (novo comando): menu por GRUPOS do config_groups → chave →
  mostra atual/default/descrição do registry → novo valor; grava via
  `_write_settings_env`/`SecretStore.merge` (vazio remove); `--set K=V` e `--unset K` para
  uso não-interativo; `--list [grupo]` imprime atual×default×descrição.
- `suite_cli.py configure --advanced`: TODAS as chaves do registry (incl. as fora dos grupos
  do /config), com aviso nas críticas.
- `suite_cli.py disable|enable`: grava `GATEKEEPER_SUITE_DISABLED` e os hooks checam no
  primeiríssimo passo (gatekeeper.py, stop_verifier.py, manifest_bootstrap, governor barrier
  — enumerar todos os entry points de hook); doctor mostra `suite: DISABLED by owner`.
- Simplificações da auditoria: NÃO aplicar automaticamente — gerar
  `docs/context/config-audit-20260818.md` com propostas para o dono aprovar (remoções de
  chave são breaking; ficam para plano futuro aprovado).

## 5. Guardas

- `configure --set GATEKEEPER_REMOTE_TIMEOUT=200` grava só essa chave (settings intacto no
  resto); `--unset` remove; segredo vai ao cofre, nunca ao settings.
- `disable` → hook devolve passthrough imediato (teste do gatekeeper com env);
  `enable` restaura; doctor reflete.
- `--advanced --list` cobre 100% das chaves do registry (teste de paridade).
- Registry×.env.example×CONFIGURATION.md: teste de paridade de chaves (novo).

## 6. Rito

ExitPlanMode; painel 3 (compat: nada de remoção de chave nesta fase); suíte+harness;
`install.py` (toca hooks p/ disable); commit.

## 7. Registro de Execução

- 2026-08-20: Etapa 0 — inventário: 128 chaves pré-P07 em 7 categorias, 82 editáveis;
  paridade medida (.env.example 58, docs ~69; 1 fantasma dinâmico legítimo
  `PER_BACKEND_TIMEOUT_<B>`; 2 fantasmas reais `NOTIFY_QUIET_START/END` lidas pelo
  código e fora do registry — corrigidas); `--configure-only` existe mas entra no
  wizard; NENHUM caminho de disable existia.
- 2026-08-20: **Implementado.** (a) Interruptor mestre `GATEKEEPER_SUITE_DISABLED`
  (registry: bool, critical, NUNCA remote_editable — o canal protegido não desliga o
  protetor): `suite_core/kill_switch.py` + checagem no primeiríssimo passo dos 8 entry
  points (gatekeeper inline `_suite_disabled` — a cópia instalada roda sem suite_core —,
  governor_barrier, governor_monitor_start, governor_inflight_end, manifest_bootstrap,
  plan_gate, plan_mutation_gate, stop_verifier); leitura dupla env→settings.json AO
  VIVO (disable no meio da sessão vale já); falha de leitura = ligada (fail-safe).
  (b) `suite_cli configure`: `--set K=V`/`--unset K` (escrita cirúrgica via
  `settings_writer.set_key`/`unset_key` novo; segredo desvia ao cofre via
  `SecretStore.merge` — contrato 2026-08-18 preservado), `--list [--group]`,
  `--advanced` (todas as chaves, aviso nas críticas; `set_key` ganhou
  `require_editable=` com default True compat), menu interativo por grupos.
  (c) `suite_cli disable|enable` + item `suite: DISABLED by owner` no doctor.
  (d) Auditoria de redundâncias entregue em `docs/context/config-audit-20260818.md` —
  6 propostas, NENHUMA aplicada (remoções são breaking; aguardam aprovação do dono);
  nota: P05 não criou `GATEKEEPER_DEBUG` (reusou GATEKEEPER_TRACE) — conflito previsto
  ficou sem objeto.
- 2026-08-20: Painel 3 (compatibilidade): APROVADO-COM-RESSALVAS. Incorporada 3b
  (expanduser no override do CLAUDE_CONFIG_DIR do kill_switch, alinhando ao espelho
  inline). Aceita e registrada 3a: leitura extra de settings.json por invocação de
  hook (arquivo ~KB local; o inline do gatekeeper relê em vez de reusar a
  reconciliação — deliberado, o interruptor precisa do valor AO VIVO). Ajuste durante
  a suíte: `SUITE_DISABLED` marcada `critical` para satisfazer a regra derivada
  "bool normal ⟹ editável por botão" sem abrir edição remota.
- 2026-08-20: Verificação — suíte 1557 passed (+15 em
  tests/test_p07_configure_disable.py: escrita cirúrgica, cofre, advanced-list 100%,
  passthrough real do gatekeeper por subprocesso, paridade docs, espelho do kill
  switch), harness 793 OK, `install.py` aplicado; doctor vivo com
  `GATEKEEPER_SUITE_DISABLED=true` exibe `[WARN] suite: DISABLED by owner`.

## 8. Conflitos

- P05 adiciona `GATEKEEPER_DEBUG` — incluir no registry/paridade.
- P08 documenta tudo isto — rodar P07 antes de P08 (ou P08 re-abre).
