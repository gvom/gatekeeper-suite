# GATE-20261222-02 — Broker fora do ar depois do reboot (PID reaproveitado)

**Estado:** corrigido no código; vale depois de reinstalar.

**Achado (22/12):** o `governor.log` repetia `broker anunciado (pid 5816) vivo mas sem health OK` desde
o boot das 11:30. O arquivo `broker-port.json` era de 20/12, e o PID 5816 agora é do
`UsageMonitorForClaude.exe`. A suíte só perguntava "o PID está vivo?", então nunca subia outro broker.

**Risco no mesmo defeito:** três pontos encerram pelo PID gravado e poderiam derrubar outro programa:
`miniapp stop`, a reciclagem do túnel e `governor restart`. Não há registro de que tenha acontecido.

**Correção:** `suite_core/locks.py::pid_reused`. Se o processo nasceu depois de o arquivo ser gravado,
o PID não é mais nosso. Usado no broker (cliente, partida, parada, status), na API da Mini App, no
túnel e na trava do monitor. Na dúvida, e fora do Windows, vale a regra antiga.

**Testes:** `tests/test_pid_reuse.py` (6).

**Conferir:** depois de reinstalar, `[REMOTE] broker: ok` no `governor.log`.

**Ainda aberto:** se o `cloudflared` morre logo ao subir (22/12: 429 da Cloudflare, erro 1015), o
daemon tenta de novo a cada ciclo, sem recuo. Deixa de importar com URL fixa e túnel `none`.
