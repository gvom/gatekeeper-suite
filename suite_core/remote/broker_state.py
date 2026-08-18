"""Estado do broker: ring buffer de updates, um cursor por consumidor, e os invariantes de corrida.

Thread-safe por um `RLock` único — o volume aqui é de dezenas de updates por minuto, não milhares
por segundo, e um lock só é o que se consegue auditar. Cada invariante abaixo veio de um modo de
falha medido ou apontado no painel do plano (ETAPA-B-20260814-01), e cada um tem guarda por
mutação em `tests/test_broker_state.py`:

1. **filtros na leitura, nunca na pesca.** O broker pesca a união dos tipos; o `allowed_updates`
   de cada consumidor filtra o buffer NA LEITURA. Confirmar offset no Telegram apaga inclusive o
   que um filtro escondeu — pescar com o filtro do primeiro consumidor apagaria as mensagens de
   texto do `/config` para sempre, e o sintoma seria "o /config parou de responder" sem log.
   **O filtro é estável por rótulo**: a leitura avança o cursor por cima do que o filtro pulou,
   então trocar o `allowed_updates` de um rótulo entre chamadas perde o que foi pulado — dois
   fluxos com filtros diferentes usam rótulos diferentes;
2. **`cursor = max(cursor_do_consumidor, offset_do_chamador)`.** Os call sites reais fazem
   "primeiro `getUpdates` sem offset, depois `offset=ultimo+1`". Honrar só o offset faria o cursor
   virar decoração; ignorá-lo entregaria backlog. Consumidor novo SEM posição afirmada nasce na
   CABEÇA do buffer; consumidor novo COM offset afirmado nasce NELE — é o renascido (cursor
   coletado por TTL) cujos updates ainda estão vivos no buffer, e jogá-lo para a cabeça devolveria
   lista vazia por cima de dados presentes. Offset nunca retrocede;
3. **durabilidade antes da confirmação.** `poll_offset()` só anda sobre o que JÁ FOI persistido
   (`_durable_high_water`): um `_persist()` que falhe reverte o lote da memória e propaga — sem a
   reversão, a re-pesca do mesmo lote seria toda deduplicada, `aceitos == 0`, e a falha viraria
   sucesso silencioso permanente. A escrita retenta o `os.replace` (o `[WinError 5]` de D9/D10 é
   deste sistema de arquivos). Broker novo recarrega o arquivo: nem perde a decisão do dono que o
   Telegram já descartou, nem reentrega lote antigo (dedup por `update_id`);
4. **consumidor lento não perde nada em silêncio.** Entrada não lida por consumidor vivo não é
   despejada dentro do TTL (até um teto duro de `10 × capacidade` — acima disso o broker prefere
   sinalizar lacuna a derreter); ler posição já despejada levanta `CursorGap` com `resume_from`,
   e o cursor é REPOSICIONADO no mais antigo sobrevivente — sem isso o consumidor ficaria
   morto-vivo, levantando a mesma lacuna para sempre. Leitura em andamento renova o heartbeat;
5. **isolamento.** Só se lê o PRÓPRIO cursor: o rótulo do consumidor é obrigatório, validado na
   forma e recusado quando anônimo (`broker_protocol.validate_consumer_label`);
6. **partida a frio não entrega backlog — e não engole a primeira decisão real.** Antes de
   primado, `poll_offset()` devolve -1 (o idioma da Bot API para "só o último update", que
   descarta no servidor o backlog de 24h) e `read()` devolve vazio SEM registrar cursor: os ids
   do Telegram são ~10⁹, e um cursor nascido em `high_water(0)+1 = 1` receberia o backlog
   inteiro. Quem sabe distinguir backlog de decisão fresca é o POLLER, e só ele: quem emitiu o
   `getUpdates(offset=-1)` sabe se a fila estava vazia. **Contrato com a Fase 3**: o poller chama
   `mark_primed()` UMA vez, imediatamente após a pesca de primagem retornar — vazia ou não — e o
   `/v1/health` só responde OK depois disso. Fila verificada vazia ⇒ não existe backlog ⇒
   consumidor pode nascer em 1 com segurança; fila com resto ⇒ o próprio lote prima e a cabeça é
   real. Sem o sinal, um broker primado apenas pelo primeiro `ingest` nasceria o consumidor
   DEPOIS do clique do dono — a primeira permissão pós-partida expiraria sempre. Chamar
   `mark_primed()` mesmo com o `ingest` da primagem falhando é PERMITIDO: `poll_offset()` não
   confia na flag sozinha — sem chão durável ele segue em -1, e o caminho "primado sem chão pede
   a fila desde o início" não existe. Perda inerente da janela de primagem, aceita por desenho:
   `offset=-1` traz só o ÚLTIMO update, então dois cliques no mesmo intervalo de poll antes do
   primeiro chão durável perdem o mais antigo — um update de 50ms atrás é indistinguível de um de
   20h, e a janela dura milissegundos (o long-poll retorna assim que algo chega). Não é bug de
   gate.

O que NÃO se persiste: `input_preview`, comando não redigido, token. O arquivo guarda updates crus
do Telegram (texto do dono, callbacks com nonce) com `mode=0o600` — o mesmo nível do ask store.
"""
from __future__ import annotations

import copy
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from ..paths import atomic_write_json, load_json
from .broker_protocol import (
    READ_LIMIT_MAX,
    CursorGap,
    validate_allowed_updates,
    validate_consumer_label,
)
from .consumer import is_valid_consumer

# Capacidade alvo do ring buffer, e o teto duro acima do qual até consumidor vivo perde (com
# lacuna tipada, nunca em silêncio). Updates do Telegram são pequenos e raros nesta suite.
BUFFER_CAP = 1000
HARD_CAP_FACTOR = 10
# TTL de uma entrada: espelha o teto do Telegram menos folga — depois disso um callback é
# rejeitado pelo nonce de qualquer forma.
UPDATE_TTL_S = 24 * 3600.0
# Um consumidor sem heartbeat há mais que isto, e sem leitura aberta, expira e solta o buffer.
# Maior que o maior long-poll da suite (200s de permissão) com folga.
CONSUMER_TTL_S = 900.0
# Graça pós-restart de um cursor carregado do disco: o suficiente para o dono do cursor voltar a
# ler, mas NÃO o TTL inteiro — reiniciar em ciclo renovaria a vida de cursores mortos para sempre
# e o piso deles suspenderia o corte de capacidade indefinidamente.
LOAD_GRACE_S = 120.0
# Retentativa do os.replace da persistência: o mesmo [WinError 5] de D9/D10, no mesmo filesystem.
# ATENÇÃO ao custo: o retry dorme SOB o lock global (ingest/commit/gc seguram todo read/touch por
# até 3×backoff + 4 fsync). Nos volumes desta suite é aceitável; aumentar _PERSIST_TRIES não é
# gratuito.
_PERSIST_TRIES = 4
_PERSIST_BACKOFF_S = 0.05

_SCHEMA = 1


def _kind_of(update: dict) -> str:
    """Tipo do update, para o filtro de leitura. `_ts` é interno e não classifica."""
    for chave in ("message", "callback_query"):
        if chave in update:
            return chave
    extras = [k for k in update.keys() if k not in ("update_id", "_ts")]
    return extras[0] if extras else ""


class BrokerState:
    """Estado em memória + persistência mínima. Uma instância por processo de broker."""

    def __init__(self, persist_path=None, *,
                 clock: Callable[[], float] = time.time,
                 buffer_cap: int = BUFFER_CAP,
                 update_ttl_s: float = UPDATE_TTL_S,
                 consumer_ttl_s: float = CONSUMER_TTL_S,
                 persist_report_every_n: int = 500,
                 persist_report_every_s: float = 900.0,
                 log: Callable[[str], None] = lambda _m: None) -> None:
        self._lock = threading.RLock()
        self._clock = clock
        # Medição do `_persist` (plano pós-triagem, Fase 4): o achado do SUB-07 apontou este
        # como a única serialização real do broker (arquivo inteiro sob o RLock a cada commit,
        # ~80KB medidos) — MEDIR antes de otimizar, para não trocar durabilidade por latência
        # às cegas. Uma linha agregada a cada N persists OU a cada S segundos, o que vier
        # primeiro (só por contagem, uma janela de baixo tráfego atrasaria o 1º sinal por horas).
        self._log = log
        self._persist_report_every_n = max(1, int(persist_report_every_n))
        self._persist_report_every_s = float(persist_report_every_s)
        self._persist_amostras_ms: List[float] = []
        self._persist_report_ts = clock()
        self._persist_path = persist_path
        self._cap = int(buffer_cap)
        self._update_ttl = float(update_ttl_s)
        self._consumer_ttl = float(consumer_ttl_s)
        # Ring buffer ordenado por update_id. Entradas: {"update_id": int, ...payload cru...}.
        self._updates: List[dict] = []
        self._ids: set = set()
        # update_id mais alto já visto (cabeça) e o mais alto já PERSISTIDO. `poll_offset()` usa
        # o segundo: confirmar à Bot API algo que só existe em memória perderia a decisão do dono
        # se este processo morresse antes de gravar (invariante 3).
        self._high_water = 0
        self._durable_high_water = 0
        # update_id mais alto já DESPEJADO. É contra ele que se detecta lacuna: os ids do
        # Telegram nascem grandes e arbitrários, então "cursor menor que o mais antigo do buffer"
        # não é perda — ids abaixo do primeiro ingest nunca existiram. Perda é posição que JÁ
        # ESTEVE aqui e saiu.
        self._evicted_high = 0
        # cursor: próximo update_id que o consumidor ainda NÃO leu.
        self._cursors: Dict[str, int] = {}
        self._heartbeats: Dict[str, float] = {}
        # Leituras abertas (long-poll do servidor esperando update novo). Consumidor com leitura
        # aberta nunca expira, esteja a espera onde estiver do relógio.
        self._open_reads: Dict[str, int] = {}
        # Sinal do poller: "a pesca de primagem já rodou". Ver o invariante 6 no docstring.
        self._primed_flag = False
        if persist_path is not None:
            # Sem lock de propósito: o objeto ainda não foi publicado a nenhuma thread.
            self._load()

    # ── primagem ─────────────────────────────────────────────────────────────

    def _primed(self) -> bool:
        """Se já existe 'cabeça' confiável: o poller sinalizou a pesca de primagem, ou um update
        entrou (nesta vida ou do disco). Antes disso, cursor nascido em `0+1` receberia o backlog
        de 24h (inv. 6)."""
        return self._primed_flag or self._high_water > 0 or self._evicted_high > 0

    def mark_primed(self, *, empty: bool = True) -> bool:
        """O poller confirma que a pesca de primagem (`offset=-1`) retornou. Devolve se primou.

        `empty` diz se a fila veio vazia. Com a fila verificada vazia não existe backlog: nascer
        na cabeça (`0+1`) é seguro, e o PRIMEIRO update real é entregue em vez de virar "cabeça
        nova" por cima de quem esperava. Com a fila NÃO-vazia e nenhum chão durável (o `ingest`
        da primagem falhou e foi revertido), primar é RECUSADO: um consumidor nasceria em 1 e o
        último update da fila — backlog — cairia nele. Broker que não persiste não serve, e a
        degradação correta é não primar; o poller re-prima no ciclo seguinte. Persistido: um
        restart entre a primagem e o primeiro update não pode desprimar o broker. Falha de
        escrita reverte o sinal e propaga. **Fase 3**: falha de persistência recorrente tem de
        aparecer no log e no `doctor` — com o disco recusando escrita, o broker fica em -1/erro
        para sempre e o sintoma é permissão caindo no terminal por timeout, sem pista.
        """
        with self._lock:
            if self._primed_flag:
                return True
            if not empty and self._high_water <= 0:
                return False
            self._primed_flag = True
            try:
                self._persist()
            except Exception:
                self._primed_flag = False
                raise
            return True

    # ── persistência ─────────────────────────────────────────────────────────

    def _load(self) -> None:
        dados = load_json(self._persist_path, {})
        if not isinstance(dados, dict) or dados.get("schema") != _SCHEMA:
            return
        updates = dados.get("updates")
        cursors = dados.get("cursors")
        if isinstance(updates, list):
            for u in updates:
                if isinstance(u, dict) and isinstance(u.get("update_id"), int):
                    self._updates.append(u)
                    self._ids.add(u["update_id"])
        self._updates.sort(key=lambda u: u["update_id"])
        if isinstance(cursors, dict):
            agora = self._clock()
            for nome, valor in cursors.items():
                rotulo = str(nome)
                # Rótulo fora da forma não entra: um cursor corrompido/injetado com valor baixo
                # viraria piso e imobilizaria o corte de capacidade para sempre.
                if not is_valid_consumer(rotulo):
                    continue
                try:
                    self._cursors[rotulo] = int(valor)
                except (TypeError, ValueError):
                    continue
                # Janela de graça pós-restart, CURTA: sem nenhuma, o primeiro GC coletaria todo
                # cursor carregado (heartbeat zerado = "morto") e a decisão do dono persistida
                # antes do restart seria pulada em silêncio. Com o TTL inteiro, reiniciar em
                # ciclo manteria cursores mortos vivos indefinidamente. O dono do cursor tem
                # LOAD_GRACE_S para voltar a ler.
                self._heartbeats[rotulo] = agora - self._consumer_ttl + LOAD_GRACE_S
        for campo, alvo in (("high_water", "_high_water"), ("evicted_high", "_evicted_high")):
            try:
                setattr(self, alvo, int(dados.get(campo) or 0))
            except (TypeError, ValueError):
                setattr(self, alvo, 0)
        self._primed_flag = bool(dados.get("primed"))
        if self._updates:
            self._high_water = max(self._high_water, self._updates[-1]["update_id"])
        self._durable_high_water = self._high_water
        # Terceira porta da propriedade cursor <= high_water + 1: um cursor absurdo vindo do
        # arquivo (edicao fora de banda) emudeceria o consumidor sem volta, porque read so faz
        # max. E o simetrico da validacao de rotulo acima (la o valor baixo imobiliza o piso).
        self._cursors = {n: min(v, self._high_water + 1) for n, v in self._cursors.items()}

    def _persist(self) -> None:
        """Grava o estado, cronometrado. O `finally` mede também o caminho de ERRO — falha real
        de disco (retries + backoff) é justamente o pior caso que a medição existe para pegar."""
        if self._persist_path is None:
            return
        inicio = time.perf_counter()
        try:
            self._persist_para_disco()
        finally:
            self._registra_persist_ms((time.perf_counter() - inicio) * 1000.0)

    def _registra_persist_ms(self, ms: float) -> None:
        """Acumula em memória (já sob o RLock de quem chamou `_persist`); loga só o agregado."""
        self._persist_amostras_ms.append(ms)
        agora = self._clock()
        n = len(self._persist_amostras_ms)
        if (n < self._persist_report_every_n
                and (agora - self._persist_report_ts) < self._persist_report_every_s):
            return
        amostras = sorted(self._persist_amostras_ms)
        p50 = amostras[n // 2] if n % 2 else amostras[n // 2 - 1]
        p95 = amostras[min(n - 1, int(n * 0.95))]
        self._log(f"[BROKER] persist: n={n} p50={p50:.1f}ms p95={p95:.1f}ms "
                  f"max={amostras[-1]:.1f}ms")
        self._persist_amostras_ms = []
        self._persist_report_ts = agora

    def _persist_para_disco(self) -> None:
        """Grava o estado. Retenta o `os.replace` — o `[WinError 5]` sob leitor concorrente é
        deste sistema de arquivos (D9/D10, medidos). Falha persistente propaga: quem chama decide
        se reverte a memória (ingest) ou se o disco ficar atrás é aceitável (gc)."""
        ultimo: Optional[Exception] = None
        for tentativa in range(_PERSIST_TRIES):
            try:
                atomic_write_json(self._persist_path, {
                    "schema": _SCHEMA,
                    "updates": self._updates,
                    "cursors": dict(self._cursors),
                    "high_water": self._high_water,
                    "evicted_high": self._evicted_high,
                    "primed": self._primed(),
                }, mode=0o600)
                return
            except OSError as erro:
                ultimo = erro
                if tentativa < _PERSIST_TRIES - 1:
                    time.sleep(_PERSIST_BACKOFF_S)
        raise ultimo if ultimo is not None else OSError("persistencia falhou")

    # ── pesca (lado do poller) ───────────────────────────────────────────────

    def poll_offset(self) -> int:
        """Offset para o PRÓXIMO `getUpdates` do broker contra a Bot API.

        Anda sobre `_durable_high_water`, nunca sobre a memória: a confirmação implícita deste
        offset apaga do servidor tudo abaixo dele, e só o que está no arquivo sobrevive a uma
        queda. A frio (nunca primado) devolve -1 — só o último update; o backlog de 24h é de
        sessões que já morreram e um `Allow` velho entregue agora destravaria o pedido errado.
        """
        with self._lock:
            # Sem chao DURAVEL o -1 continua: primado com durable==0 devolveria offset=1, que
            # pede a fila de 24h desde o inicio — o backlog que o invariante 6 existe para
            # descartar. offset=-1 e seguro por construcao (so o ultimo update, nada confirmado)
            # e, com fila vazia, indistinguivel de offset=1. A defesa fica no estado, nao na
            # disciplina do chamador.
            if not self._primed() or self._durable_high_water <= 0:
                return -1
            return self._durable_high_water + 1

    def ingest(self, updates: object) -> int:
        """Absorve um lote da Bot API. Dedup por `update_id`; persiste; devolve quantos entraram.

        Chamado SEM `allowed_updates` na pesca (invariante 1) — o filtro é da leitura. Se a
        persistência falhar depois de retentar, o lote é REVERTIDO da memória e o erro propaga:
        manter a memória à frente faria a re-pesca ser toda deduplicada (`aceitos == 0`), nada
        seria persistido, e a falha viraria sucesso silencioso permanente (bloqueante 1 do
        painel).
        """
        inseridos: List[int] = []
        with self._lock:
            for u in updates or []:  # type: ignore[union-attr]
                if not isinstance(u, dict):
                    continue
                uid = u.get("update_id")
                if not isinstance(uid, int) or uid in self._ids:
                    continue
                u = dict(u)
                u["_ts"] = self._clock()
                self._updates.append(u)
                self._ids.add(uid)
                self._high_water = max(self._high_water, uid)
                inseridos.append(uid)
            if not inseridos:
                return 0
            self._updates.sort(key=lambda x: x["update_id"])
            try:
                self._persist()
            except Exception:
                novos = set(inseridos)
                self._updates = [u for u in self._updates if u["update_id"] not in novos]
                self._ids -= novos
                self._high_water = max(
                    [self._durable_high_water] + [u["update_id"] for u in self._updates])
                raise
            self._durable_high_water = self._high_water
            # GC depois do persist do lote. Se o persist pós-GC falhar, o disco fica com MAIS
            # entradas que a memória — superset é seguro (dedup no reload); o inverso não.
            self._gc_locked()
            try:
                self._persist()
            except Exception:
                pass
            return len(inseridos)

    # ── leitura (lado dos consumidores) ──────────────────────────────────────

    def read(self, consumer: str, *, offset: int = 0,
             allowed_updates: object = None, limit: int = READ_LIMIT_MAX) -> Tuple[List[dict], int]:
        """Updates para este consumidor, do cursor efetivo em diante, já filtrados.

        Devolve `(updates, next_offset)` — cópias profundas, para mutação do chamador não
        corromper o buffer que o `_persist` serializa. O consumidor confirma avanço passando
        `offset=next_offset` na chamada seguinte — a mesma semântica do `getUpdates` real.
        """
        rotulo = validate_consumer_label(consumer)
        filtro = set(validate_allowed_updates(allowed_updates))
        with self._lock:
            agora = self._clock()
            self._heartbeats[rotulo] = agora
            if not self._primed():
                # Invariante 6: antes do primeiro update não há cabeça onde nascer. Vazio, sem
                # registrar cursor — o nascimento acontece na primeira leitura já primada.
                return [], 0
            # Clamp na cabeça: um offset absurdo (arquivo de offset de OUTRO bot, ou corrompido)
            # levaria o cursor a uma posição que nada alcança — sem lacuna, sem erro, e "nunca
            # retrocede" tornaria o consumidor surdo sem volta. Consumidor legítimo nunca afirma
            # além do que recebeu, então o clamp não toca o nascimento-na-posição-afirmada.
            afirmado = min(max(0, int(offset or 0)), self._high_water + 1)
            if rotulo not in self._cursors:
                # Com posição afirmada, nasce NELA (renascido pós-TTL com dados ainda no buffer:
                # jogá-lo para a cabeça devolveria [] por cima de updates vivos — bloqueante 3).
                # Sem posição, nasce na cabeça: backlog é dos donos de cursor de antes.
                self._cursors[rotulo] = afirmado or (self._high_water + 1)
            # Invariante 2: o maior entre o que o broker lembra e o que o chamador afirma já ter
            # visto. Nunca retrocede.
            cursor = max(self._cursors[rotulo], afirmado)
            # Invariante 4: lacuna é erro tipado ANTES de gravar o cursor, com reposicionamento —
            # gravar a posição perdida deixaria o consumidor levantando a mesma lacuna para
            # sempre. `resume_from` diz de onde dá para continuar.
            if self._evicted_high and (cursor <= self._evicted_high
                                       or (afirmado and afirmado <= self._evicted_high)):
                retomada = (self._updates[0]["update_id"] if self._updates
                            else self._evicted_high + 1)
                self._cursors[rotulo] = retomada
                raise CursorGap(
                    f"posicao {min(cursor, afirmado or cursor)} ja saiu do buffer "
                    f"(despejado ate {self._evicted_high}; retome de {retomada})",
                    resume_from=retomada)
            self._cursors[rotulo] = cursor
            teto = min(max(1, int(limit)), READ_LIMIT_MAX)
            selecionados: List[dict] = []
            for u in self._updates:
                if u["update_id"] < cursor:
                    continue
                if _kind_of(u) not in filtro:
                    continue
                limpo = {k: copy.deepcopy(v) for k, v in u.items() if k != "_ts"}
                selecionados.append(limpo)
                if len(selecionados) >= teto:
                    break
            if selecionados:
                next_offset = selecionados[-1]["update_id"] + 1
            else:
                next_offset = max(cursor, self._high_water + 1)
            return selecionados, next_offset

    def commit(self, consumer: str, offset: int) -> None:
        """Avança (nunca recua) o cursor persistido do consumidor, renovando o heartbeat —
        confirmar É atividade, e um cursor criado aqui sem heartbeat seria coletado pelo primeiro
        GC. Se a persistência falhar mesmo retentando, o avanço é revertido: memória e disco
        ficam iguais e a próxima leitura reentrega (at-least-once, o contrato do getUpdates).
        A falha NÃO propaga daqui — mas o servidor (Fase 3) deve LOGAR o commit não persistido,
        senão a degradação é invisível."""
        rotulo = validate_consumer_label(consumer)
        with self._lock:
            if not self._primed():
                # Simetrico ao read: nao-primado nao registra cursor. Sem isto, um commit com
                # offset guardado durante a janela de primagem fabricaria cursor clampado em 1
                # (high_water 0) e o primeiro lote — backlog, na partida com fila cheia — cairia
                # nele (invariante 6 pela porta vizinha).
                return
            self._heartbeats[rotulo] = self._clock()
            atual = self._cursors.get(rotulo, 0)
            # O mesmo clamp do read: sem ele, um offset absurdo confirmado entraria pela porta
            # vizinha e seria PERSISTIDO — consumidor surdo sem volta, sobrevivendo ao restart.
            # Com as duas portas clampadas vale a propriedade global cursor <= high_water + 1.
            novo = max(atual, min(int(offset or 0), self._high_water + 1))
            if novo == atual:
                return
            self._cursors[rotulo] = novo
            try:
                self._persist()
            except Exception:
                if atual:
                    self._cursors[rotulo] = atual
                else:
                    self._cursors.pop(rotulo, None)

    def touch(self, consumer: str) -> None:
        """Renova o heartbeat sem ler — o laço de long-poll do servidor chama isto enquanto espera
        (invariante 4: leitura em andamento não deixa o consumidor expirar)."""
        rotulo = validate_consumer_label(consumer)
        with self._lock:
            self._heartbeats[rotulo] = self._clock()

    def open_read(self, consumer: str) -> "_OpenRead":
        """Marca uma leitura em andamento. Uso: ``with state.open_read(c): ...espera...``."""
        return _OpenRead(self, validate_consumer_label(consumer))

    # ── GC ───────────────────────────────────────────────────────────────────

    def _alive_consumers(self, agora: float) -> Dict[str, int]:
        vivos: Dict[str, int] = {}
        for nome, cursor in self._cursors.items():
            aberto = self._open_reads.get(nome, 0) > 0
            recente = (agora - self._heartbeats.get(nome, 0)) <= self._consumer_ttl
            if aberto or recente:
                vivos[nome] = cursor
        return vivos

    def _gc_locked(self) -> None:
        agora = self._clock()
        # Consumidor morto solta o buffer; o cursor persiste no arquivo até aqui, e some junto.
        vivos = self._alive_consumers(agora)
        for nome in list(self._cursors):
            if nome not in vivos:
                self._cursors.pop(nome, None)
                self._heartbeats.pop(nome, None)
        # Heartbeat sem cursor também expira: read não-primado, touch avulso e a reversão do
        # commit deixam batimento órfão — e rótulo de permissão é único por nonce, então sem esta
        # purga o dicionário cresce um float por ask, para sempre, num daemon que vive dias.
        for nome in list(self._heartbeats):
            if (nome not in self._cursors and not self._open_reads.get(nome)
                    and (agora - self._heartbeats.get(nome, 0)) > self._consumer_ttl):
                self._heartbeats.pop(nome, None)
        # TTL primeiro: entrada com mais de 24h sai mesmo não lida — o callback dela já seria
        # rejeitado pelo nonce. A proteção do consumidor vivo (invariante 4) fica nos cortes de
        # capacidade abaixo.
        piso = min(vivos.values()) if vivos else None
        manter: List[dict] = []
        for u in self._updates:
            if (agora - float(u.get("_ts") or 0)) <= self._update_ttl:
                manter.append(u)
        # Capacidade alvo: corta do mais antigo, respeitando o piso vivo.
        if len(manter) > self._cap:
            excedente = len(manter) - self._cap
            corte = 0
            for u in manter:
                if piso is not None and u["update_id"] >= piso:
                    break
                corte += 1
                if corte >= excedente:
                    break
            manter = manter[corte:]
        # Teto DURO: acima de 10x a capacidade, corta mesmo por cima do piso vivo. Um consumidor
        # com leitura aberta eterna (ou contador vazado) não pode derreter o broker — a lacuna
        # tipada existe exatamente para ele descobrir que perdeu.
        teto_duro = self._cap * HARD_CAP_FACTOR
        if len(manter) > teto_duro:
            manter = manter[len(manter) - teto_duro:]
        removidos = {u["update_id"] for u in self._updates} - {u["update_id"] for u in manter}
        if removidos:
            self._evicted_high = max(self._evicted_high, max(removidos))
        self._updates = manter
        self._ids -= removidos

    def gc(self) -> None:
        """Passada de limpeza; o servidor chama em cadência própria. Se a persistência pós-GC
        falhar, o GC é DESFEITO: disco atrás da memória ressuscitaria updates já despejados no
        restart e regrediria `_evicted_high`, desligando a detecção de lacuna."""
        with self._lock:
            antes = (list(self._updates), set(self._ids), dict(self._cursors),
                     dict(self._heartbeats), self._evicted_high)
            self._gc_locked()
            try:
                self._persist()
            except Exception:
                (self._updates, self._ids, self._cursors,
                 self._heartbeats, self._evicted_high) = antes

    # ── introspecção (doctor / testes) ───────────────────────────────────────

    def snapshot(self) -> dict:
        with self._lock:
            agora = self._clock()
            batimentos = list(self._heartbeats.values())
            return {
                "updates": len(self._updates),
                "high_water": self._high_water,
                "durable_high_water": self._durable_high_water,
                "evicted_high": self._evicted_high,
                "cursors": dict(self._cursors),
                "open_reads": dict(self._open_reads),
                "heartbeats": len(self._heartbeats),
                # Idade do batimento mais RECENTE: e o que o dreno do shutdown olha — um
                # consumidor entre dois polls nao tem leitura aberta, mas acabou de bater.
                "newest_heartbeat_age_s": (
                    min(agora - b for b in batimentos) if batimentos else None),
                "primed": self._primed(),
            }


class _OpenRead:
    def __init__(self, state: BrokerState, rotulo: str) -> None:
        self._state = state
        self._rotulo = rotulo

    def __enter__(self) -> str:
        with self._state._lock:
            self._state._open_reads[self._rotulo] = (
                self._state._open_reads.get(self._rotulo, 0) + 1)
            self._state._heartbeats[self._rotulo] = self._state._clock()
        return self._rotulo

    def __exit__(self, *exc: object) -> Optional[bool]:
        with self._state._lock:
            atual = self._state._open_reads.get(self._rotulo, 0) - 1
            if atual > 0:
                self._state._open_reads[self._rotulo] = atual
            else:
                self._state._open_reads.pop(self._rotulo, None)
            self._state._heartbeats[self._rotulo] = self._state._clock()
        return None
