"""Dirige a sonda pelo stdio e confere que ela fala o protocolo antes de gastar uma sessao real."""
import json
import os
import subprocess
import sys

RAIZ = r"C:\Users\gvome\Documents\GitHub\gatekeeper-suite"
SERVER = RAIZ + r"\channels\permission-probe\server.js"


def rodar(entradas, env_extra=None, teto=None):
    env = dict(os.environ)
    env["GATEKEEPER_PERMISSION_PROBE"] = "1"
    if teto:
        env["GATEKEEPER_PERMISSION_PROBE_MAX"] = teto
    env.update(env_extra or {})
    p = subprocess.run(["node", SERVER],
                       input="".join(json.dumps(e) + "\n" for e in entradas),
                       capture_output=True, text=True, timeout=120, env=env, errors="replace")
    saidas = []
    for linha in (p.stdout or "").splitlines():
        if linha.strip():
            saidas.append(json.loads(linha))
    return saidas, (p.stderr or ""), p.returncode


INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {}}}


def pedido(n):
    return {"jsonrpc": "2.0",
            "method": "notifications/claude/channel/permission_request",
            "params": {"request_id": f"req-{n}", "tool_name": "Bash",
                       "description": "apagar arquivo", "input_preview": "rm -rf SEGREDO-NAO-LOGAR"}}


falhas = []

# 1. Handshake declara as duas capabilities — sem elas o Claude Code nao encaminha nada.
saidas, err, rc = rodar([INIT])
init = saidas[0]["result"]
exp = init["capabilities"]["experimental"]
for chave in ("claude/channel", "claude/channel/permission"):
    if chave not in exp:
        falhas.append(f"capability ausente: {chave}")
print("1. handshake            ", "ok" if not falhas else falhas)

# 2. Responde ao permission_request com a notificacao de volta, no formato do plugin oficial.
saidas, err, rc = rodar([INIT, pedido(1)])
resp = [s for s in saidas if s.get("method") == "notifications/claude/channel/permission"]
ok2 = (len(resp) == 1 and resp[0]["params"] == {"request_id": "req-1", "behavior": "allow"})
print("2. responde allow       ", "ok" if ok2 else f"FALHOU: {resp}")
if not ok2:
    falhas.append("nao respondeu allow")

# 3. O input_preview NAO vai para o log. Ele carrega o comando sem redacao.
ok3 = "SEGREDO-NAO-LOGAR" not in err
print("3. nao loga o preview   ", "ok" if ok3 else "FALHOU: preview vazou para stderr")
if not ok3:
    falhas.append("preview no log")

# 4. Teto: o quarto pedido vira deny, para uma sonda esquecida nao aprovar para sempre.
saidas, err, rc = rodar([INIT] + [pedido(i) for i in range(1, 5)], teto="3")
comportamentos = [s["params"]["behavior"] for s in saidas
                  if s.get("method") == "notifications/claude/channel/permission"]
ok4 = comportamentos == ["allow", "allow", "allow", "deny"]
print("4. teto vira deny       ", "ok" if ok4 else f"FALHOU: {comportamentos}")
if not ok4:
    falhas.append("teto nao aplicado")

# 5. Sem a variavel de ambiente, recusa subir. E a trava que impede uso acidental.
p = subprocess.run(["node", SERVER], input=json.dumps(INIT) + "\n", capture_output=True,
                   text=True, timeout=120, errors="replace",
                   env={k: v for k, v in os.environ.items() if k != "GATEKEEPER_PERMISSION_PROBE"})
ok5 = p.returncode == 2 and "recuso subir" in (p.stderr or "")
print("5. recusa sem a flag    ", "ok" if ok5 else f"FALHOU: rc={p.returncode}")
if not ok5:
    falhas.append("subiu sem a flag")

# 6. Lixo no stdio nao derruba o servidor — uma linha ilegivel nao pode matar a sonda no meio.
saidas, err, rc = rodar([INIT, "{quebrado", pedido(9)])
ok6 = any(s.get("method") == "notifications/claude/channel/permission" for s in saidas)
print("6. sobrevive a lixo     ", "ok" if ok6 else "FALHOU")
if not ok6:
    falhas.append("morreu com lixo")

# 7. Metodo desconhecido COM id recebe erro; ficar mudo travaria a sessao.
saidas, err, rc = rodar([INIT, {"jsonrpc": "2.0", "id": 7, "method": "resources/list"}])
ok7 = any(s.get("id") == 7 and "error" in s for s in saidas)
print("7. responde desconhecido", "ok" if ok7 else "FALHOU")
if not ok7:
    falhas.append("nao respondeu metodo desconhecido")

print()
print("RESULTADO:", "todas passam" if not falhas else f"FALHAS: {falhas}")
sys.exit(1 if falhas else 0)
