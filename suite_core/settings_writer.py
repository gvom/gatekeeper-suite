"""Escrita de configuração com allowlist, backup, rollback e auditoria.

`settings.json` é o arquivo mais sensível da instalação: além do bloco `env` guarda `hooks`,
`permissions` e `mcpServers`, e `_is_guard_state_path` devolve True para ele justamente para
que nenhum piso autônomo deixe o agente mexer na configuração do próprio guardião. Escrever
esse arquivo por um canal remoto só é legítimo porque quem decide é o dono, autenticado — e a
escrita tem de ser cirúrgica: uma chave dentro de `env`, nada mais.

Duas decisões vêm de erros já pagos neste repositório:

  * a allowlist é consultada **aqui**, não só na interface. Esconder um botão não impede um
    `callback_data` forjado; recusar no servidor impede;
  * o sucesso é confirmado **relendo**. `_save_session_full` do guardião engolia a exceção e
    devolvia `None`, então uma gravação que falhou era anunciada como feita.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import config_registry as registry
from . import i18n as _i18n
from .hook_budget import affects_hook_budget, settings_env
from .locks import FileLease
from .paths import atomic_write_json, config_base_dir, load_json, suite_dir


def _cw(key: str, **fmt) -> str:
    """Texto do writer no idioma em vigor (revisão i18n 2026-08-20).

    Vai ao /config do Telegram, ao CLI `configure` E à auditoria — decisão
    registrada: o registro histórico acompanha o idioma vigente na alteração.
    """
    try:
        lang = _i18n.language()
    except Exception:
        lang = _i18n.DEFAULT  # padrão do produto, não a língua-fonte
    return _i18n.translate(_i18n.CONFIG_WRITER, key, lang=lang, **fmt)

AUDIT_NAME = "config-audit.jsonl"
AUDIT_CAP = 500
BACKUP_KEEP = 10


@dataclass(frozen=True)
class WriteResult:
    ok: bool
    key: str
    value: str
    previous: str
    detail: str
    needs_restart: bool = False
    shadowed: bool = False

    def to_dict(self) -> dict:
        return {
            "ok": self.ok, "key": self.key, "value": self.value,
            "previous": self.previous, "detail": self.detail,
            "needsRestart": self.needs_restart, "shadowed": self.shadowed,
        }


def settings_path() -> Path:
    return config_base_dir() / "settings.json"


def audit_path() -> Path:
    return suite_dir() / AUDIT_NAME


# ─── auditoria ───────────────────────────────────────────────────────────────

def _audit(key: str, anterior: str, novo: str, chat_id: str, ok: bool, detail: str) -> None:
    """Registra autor, data, valor anterior, novo e resultado.

    Passa pelo `mask` do registry: uma chave sensível nunca tem o valor gravado em disco,
    mesmo que tenha chegado aqui por um caminho anômalo.
    """
    entrada = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "key": key,
        "from": registry.mask(key, anterior),
        "to": registry.mask(key, novo),
        "chatId": str(chat_id or ""),
        "ok": bool(ok),
        "detail": detail,
    }
    try:
        caminho = audit_path()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        linhas = []
        if caminho.is_file():
            linhas = [l for l in caminho.read_text(encoding="utf-8").splitlines() if l.strip()]
        linhas.append(json.dumps(entrada, ensure_ascii=False))
        with open(caminho, "w", encoding="utf-8") as handle:
            handle.write("\n".join(linhas[-AUDIT_CAP:]) + "\n")
        try:
            os.chmod(caminho, 0o600)
        except OSError:
            pass
    except Exception:
        # Auditoria que falha não pode derrubar a alteração; o log do chamador ainda registra.
        pass


def recent(limit: int = 10) -> list:
    """Alterações mais recentes primeiro."""
    caminho = audit_path()
    if not caminho.is_file():
        return []
    try:
        linhas = [l for l in caminho.read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        return []
    saida = []
    for linha in reversed(linhas):
        try:
            saida.append(json.loads(linha))
        except ValueError:
            continue
        if len(saida) >= max(1, limit):
            break
    return saida


# ─── escrita ─────────────────────────────────────────────────────────────────

def _backup(caminho: Path) -> Optional[Path]:
    if not caminho.is_file():
        return None
    destino = caminho.with_name(f"{caminho.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    destino.write_bytes(caminho.read_bytes())
    try:
        os.chmod(destino, 0o600)
    except OSError:
        pass
    # Mantém uma janela curta de backups: o objetivo é rollback imediato, não histórico.
    antigos = sorted(caminho.parent.glob(f"{caminho.name}.bak-*"))
    for velho in antigos[:-BACKUP_KEEP]:
        try:
            velho.unlink()
        except OSError:
            pass
    return destino


def _resync_hook_budget(key: str, dados: dict) -> None:
    """Ressincroniza o timeout externo dos hooks quando `key` altera o orçamento.

    Muta `dados` in-place ANTES da escrita atômica — mesma gravação, mesmo lease,
    nenhum I/O extra. Best-effort deliberado: falha aqui não pode bloquear a
    escrita da chave (o pior caso é o timeout antigo permanecer até o próximo
    `install.py`, que também sincroniza).
    """
    try:
        from .hook_budget import (affects_hook_budget, compute_hook_timeout, permission_timeout,
                                  sync_hook_timeouts)
        if not affects_hook_budget(key):
            return
        env = dados.get("env")
        env = {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}
        limite = compute_hook_timeout(env)
        sync_hook_timeouts(dados, limite, permission_timeout(env, limite))
    except Exception:
        pass


def _load_settings_strict(caminho: Path) -> dict:
    """Conteúdo do settings.json. Arquivo ilegível levanta: gravar por cima apagaria o resto dele."""
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(dados, dict):
        raise ValueError(f"{caminho.name}: JSON object expected")
    return dados


def _write_settings_env(key: str, valor: str, writer: Callable) -> None:
    caminho = settings_path()
    dados = _load_settings_strict(caminho)
    bloco = dados.get("env")
    dados["env"] = dict(bloco) if isinstance(bloco, dict) else {}
    dados["env"][key] = valor
    _resync_hook_budget(key, dados)
    writer(caminho, dados, mode=0o600)


def _write_notification(key: str, valor: str, writer: Callable) -> None:
    """As chaves de notificação vivem no store, não no `env`.

    `NotificationPreferenceStore.load()` devolve `from_dict(payload)` sempre que
    `notifications.json` existe e não está vazio, e só cai em `from_env()` na ausência dele.
    Gravar a variável de ambiente com esse arquivo presente seria inerte.
    """
    from .notifications import NotificationPreferences, NotificationPreferenceStore, field_of
    store = NotificationPreferenceStore()
    texto = str(valor).strip()
    novo = texto.lower() in registry.BOOL_TRUE if registry.SETTINGS[key].kind == "bool" else texto
    atual = {**store.load().to_dict(), field_of(key): novo}
    writer(store.path, NotificationPreferences.from_dict(atual).to_dict(), mode=0o600)


def _read_target(setting: registry.Setting) -> str:
    """Valor gravado no destino, sem passar pela precedência.

    É o que responde "a gravação persistiu?". A pergunta "qual valor está em vigor?" é outra,
    e quem responde é `registry.effective`.
    """
    if setting.target == "notification-store":
        from .notifications import NotificationPreferenceStore, field_of, stored_text
        dados = load_json(NotificationPreferenceStore().path, {})
        return stored_text(dados.get(field_of(setting.key))) if isinstance(dados, dict) else ""
    dados = load_json(settings_path(), {})
    bloco = dados.get("env") if isinstance(dados, dict) else None
    return str(bloco.get(setting.key, "")) if isinstance(bloco, dict) else ""


def _target_path(setting: registry.Setting) -> Path:
    if setting.target == "notification-store":
        from .notifications import NotificationPreferenceStore
        return NotificationPreferenceStore().path
    return settings_path()


def set_key(key: str, valor: object, *, chat_id: str = "",
            authorized_chat_id: Optional[str] = None,
            lease_timeout: float = 5.0,
            require_editable: bool = True,
            _writer: Optional[Callable] = None) -> WriteResult:
    """Aplica uma alteração. Devolve o resultado; nunca levanta.

    `require_editable=False` (P07) é a porta do CLI LOCAL `configure --advanced`:
    `remote_editable` protege o canal do Telegram, não o dono na própria máquina.
    Callback remoto continua passando pelo default True.
    """
    texto = "" if valor is None else str(valor).strip()
    anterior, _origem = registry.effective(key) if key in registry.SETTINGS else ("", "default")

    def falha(detail: str) -> WriteResult:
        _audit(key, anterior, texto, chat_id, False, detail)
        return WriteResult(False, key, texto, anterior, detail)

    # A ordem importa: autorização antes de qualquer leitura de arquivo ou validação, para que
    # um remetente não autorizado não consiga nem sondar a existência de uma chave.
    if authorized_chat_id is not None and str(chat_id) != str(authorized_chat_id):
        return falha(_cw("cw_unauthorized"))

    ok, motivo = registry.validate(key, texto, require_editable=require_editable)
    if not ok:
        return falha(motivo)

    setting = registry.SETTINGS[key]
    alvo = _target_path(setting)
    lease = FileLease("settings-write", directory=alvo.parent, stale_after=30.0)
    if not lease.acquire(timeout=max(0.0, lease_timeout)):
        return falha(_cw("cw_busy"))
    writer = _writer or atomic_write_json
    backup = None
    try:
        alvo.parent.mkdir(parents=True, exist_ok=True)
        backup = _backup(alvo)
        if setting.target == "notification-store":
            _write_notification(key, texto, writer)
        else:
            _write_settings_env(key, texto, writer)
    except Exception as erro:
        detalhe = f"{type(erro).__name__}: {erro}"
        if backup is not None and backup.is_file():
            try:
                alvo.write_bytes(backup.read_bytes())
                detalhe += _cw("cw_rollback_ok")
            except OSError:
                detalhe += _cw("cw_rollback_fail")
        return falha(_cw("cw_write_fail", err=detalhe))
    finally:
        lease.release()

    # A única prova de persistência é reler — mas relendo o ALVO, não o valor em vigor.
    # `effective()` devolve o que vence a precedência, e com uma variável exportada no shell
    # isso nunca vai bater com o que acabou de ser gravado no arquivo. Confundir as duas
    # coisas faria uma gravação bem-sucedida ser reportada como perdida.
    confirmado = _read_target(setting)
    esperado = _canonical(setting, texto)
    if _canonical(setting, confirmado) != esperado:
        detalhe = _cw("cw_not_persisted", val=registry.mask(key, confirmado))
        if backup is not None and backup.is_file():
            try:
                alvo.write_bytes(backup.read_bytes())
                detalhe += " — rollback aplicado"
            except OSError:
                pass
        return falha(detalhe)

    sombreado = registry.shadowed_by_process_env(key)
    detalhe = _cw("cw_applied", de=registry.mask(key, anterior), para=registry.mask(key, texto))
    if sombreado:
        detalhe += _cw("cw_shadowed", chave=key)
    elif setting.needs_restart:
        detalhe += _cw("cw_needs_restart")
    else:
        detalhe += _cw("cw_takes_effect")
    if affects_hook_budget(key) and _dual_needs_reinstall():
        detalhe += _cw("cw_reinstall_dual")
    _audit(key, anterior, texto, chat_id, True, detalhe)
    return WriteResult(True, key, texto, anterior, detalhe,
                       needs_restart=setting.needs_restart, shadowed=sombreado)


def _dual_needs_reinstall() -> bool:
    from .dual_surface import needs_reinstall
    return needs_reinstall(settings_env())


def _canonical(setting: registry.Setting, valor: object) -> str:
    """Forma comparável do valor, para a confirmação por releitura.

    Um boolean gravado como `false` volta do store como `false`, mas `0` e `off` também são
    falsos para quem lê — comparar texto cru daria falso negativo.
    """
    texto = "" if valor is None else str(valor).strip()
    if setting.kind == "bool":
        return "true" if texto.lower() in registry.BOOL_TRUE else "false"
    if setting.kind in ("int", "duration_s", "duration_ms"):
        try:
            return str(int(float(texto)))
        except (TypeError, ValueError):
            return texto
    if setting.kind == "float":
        try:
            return str(float(texto))
        except (TypeError, ValueError):
            return texto
    return texto


def undo(entrada: dict, *, chat_id: str = "",
         authorized_chat_id: Optional[str] = None) -> WriteResult:
    """Reaplica o valor anterior de uma entrada da auditoria.

    Só desfaz o que foi efetivamente aplicado, e nunca uma chave sensível: o valor anterior
    gravado na auditoria está mascarado, então restaurá-lo escreveria a máscara como se fosse
    o segredo.
    """
    key = str((entrada or {}).get("key") or "")
    if not entrada or not key:
        return WriteResult(False, key, "", "", _cw("cw_undo_invalid"))
    if not entrada.get("ok"):
        return WriteResult(False, key, "", "", _cw("cw_undo_nothing"))
    setting = registry.SETTINGS.get(key)
    if setting is None:
        return WriteResult(False, key, "", "", _cw("cw_unknown_key", chave=key))
    if setting.sensitivity == "sensitive":
        return WriteResult(False, key, "", "",
                           _cw("cw_undo_masked"))
    return set_key(key, str(entrada.get("from") or ""), chat_id=chat_id,
                   authorized_chat_id=authorized_chat_id)


def unset_key(key: str, *, lease_timeout: float = 5.0,
              _writer: Optional[Callable] = None) -> WriteResult:
    """Remove a chave do bloco `env` do settings.json (P07, `configure --unset`).

    Diferente de `set_key(key, "")` — que grava STRING VAZIA e pode nem validar
    (int/enum) —, remover devolve a chave ao DEFAULT do registry. Cirúrgico como o
    resto do arquivo: lease, backup, auditoria; o resto do settings fica intacto.
    """
    setting = registry.SETTINGS.get(key)
    if setting is None:
        return WriteResult(False, key, "", "", f"chave desconhecida: {key}")
    if setting.target == "notification-store":
        # No store não existe "ausente": o campo é sempre materializado. Voltar ao
        # default é gravar o default — sem caminho separado de remoção.
        return set_key(key, setting.default, require_editable=False,
                       lease_timeout=lease_timeout, _writer=_writer)
    anterior, _origem = registry.effective(key)
    caminho = settings_path()
    lease = FileLease("settings-write", directory=caminho.parent, stale_after=30.0)
    if not lease.acquire(timeout=max(0.0, lease_timeout)):
        return WriteResult(False, key, "", anterior, _cw("cw_busy"))
    writer = _writer or atomic_write_json
    try:
        _backup(caminho)
        dados = _load_settings_strict(caminho)
        bloco = dados.get("env")
        dados["env"] = dict(bloco) if isinstance(bloco, dict) else {}
        existia = key in dados["env"]
        dados["env"].pop(key, None)
        _resync_hook_budget(key, dados)
        writer(caminho, dados, mode=0o600)
    except Exception as erro:
        detalhe = _cw("cw_remove_fail", err=f"{type(erro).__name__}: {erro}")
        _audit(key, anterior, "", "", False, detalhe)
        return WriteResult(False, key, "", anterior, detalhe)
    finally:
        lease.release()
    detalhe = _cw("cw_removed") if existia else _cw("cw_absent")
    _audit(key, anterior, "", "", True, detalhe)
    return WriteResult(True, key, "", anterior, detalhe)
