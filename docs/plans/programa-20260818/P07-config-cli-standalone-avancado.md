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

(vazio)

## 8. Conflitos

- P05 adiciona `GATEKEEPER_DEBUG` — incluir no registry/paridade.
- P08 documenta tudo isto — rodar P07 antes de P08 (ou P08 re-abre).
