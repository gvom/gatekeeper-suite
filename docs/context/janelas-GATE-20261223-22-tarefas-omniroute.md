# GATE-20261223-22 — Janelas de PowerShell que abrem sozinhas

**Estado:** aplicado; pendente de gate ao vivo (24 h sem janela). **Fase:** 12. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

## Pedido

Ver se o Gatekeeper abre `powershell.exe`; se abrir, executar em segundo plano.

## Causa

- **Provado:** nenhum serviço de fundo da suíte abre janela. O único PowerShell é `logs --follow`, manual.
- **Provável:** tarefa `OmniRouteComboSync`, a cada 6 h (05:29, 11:29, 17:29, 23:29), sem ocultar a janela; 27 execuções em 14 dias. `OmniRouteServer` tem o mesmo defeito, no logon.
- **Provado:** a execução de 22/12 23:29 falhou com `ERR_MODULE_NOT_FOUND`.
- Ninguém viu a janela abrir nesse horário.

## Mudança

Fora do repositório, autorizado pelo dono:
- registrar o processo-pai das janelas por um ciclo;
- exportar o XML das duas tarefas; iniciar por `conhost.exe --headless`;
- investigar e relatar o módulo ausente.

## Testes

- Disparar a tarefa e conferir resultado igual ao anterior, sem janela.

## Risco

Tarefa deixar de rodar: o XML exportado desfaz.

## Aceite

- [ ] Nenhuma janela em 24 h, confirmado pelo dono.

## Execução

- Cópia das duas definições: `C:\Users\gvome\.omniroute\task-backup-20261223\` (`OmniRouteComboSync.xml`, `OmniRouteServer.xml`).
- **Aplicado em 23/12:** as duas tarefas iniciam ocultas. Para desfazer, importar os XML da cópia.
- Ação das duas tarefas: `C:\Windows\System32\conhost.exe`, com os argumentos `--headless powershell.exe` seguidos dos argumentos atuais.
- **Causa do módulo ausente (provado):** o OmniRoute instalado (3.8.51, de 02/10) não tem mais `src/lib/localDb.ts`, que `combo-sync/workers/reconcile.mjs` importa na linha 22. A última sincronização boa foi em 01/10; desde então a tarefa falha a cada 6 h.
- **Sincronização corrigida em 24/12, autorizado pelo dono:** `getDbInstance` vem de `src/lib/db/core.ts` e `getCombos` de `src/lib/db/combos.ts`. Ensaiado antes numa cópia do banco: 42 modelos fora do catálogo saem, 160 novos entram. Pela tarefa oculta, terminou com `OK state updated`.
- Para desfazer: `reconcile.original.mjs` e `storage-antes-da-sincronizacao.sqlite`, na mesma pasta de cópia.
- Limite conhecido: a classificação por modelo de linguagem falhou (`spawnSync omniroute ENOENT`) e os modelos novos foram distribuídos por regra de nome. Já era assim em 02/10.
- **Limpeza em 24/12, autorizada pelo dono:** saíram 46 modelos que não conversam, todos incluídos pela sincronização do mesmo dia, e o filtro do script passou a barrar transcrição, imagem, vídeo e busca. Cópias: `storage-antes-da-limpeza.sqlite` e `reconcile.antes-do-filtro.mjs`.
- A execução agendada das 05:29 de 24/12 terminou com `OK state updated`, sem incluir nem remover modelos.
- Processo-pai das janelas: não registrado.
- Gate ao vivo: pendente.
