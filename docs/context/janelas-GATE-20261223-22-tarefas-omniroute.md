# GATE-20261223-22 — Janelas de PowerShell que abrem sozinhas

**Estado:** aberto. **Fase:** 12. **Pai:** [GATE-20261223-00](rodada12-GATE-20261223-00-plano-e-tickets.md).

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

- Baseline vermelha: pendente.
- Commit: pendente.
- Gate ao vivo: pendente.
