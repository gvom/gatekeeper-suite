#!/usr/bin/env node
/**
 * Sonda do relay de permissão — decide se a Etapa B é viável.
 *
 * O gate manual de 2026-08-06 reprovou 3-3-1, e o bloqueante (D1) foi: tocar `Allow` no Telegram
 * não fecha o diálogo do terminal. Aquela execução mediu o **plugin oficial**, e por isso não
 * distingue duas leituras que levam a lugares opostos:
 *
 *   1. o plugin não devolve a decisão à sessão  -> defeito dele, um channel próprio resolve;
 *   2. o Claude Code não escuta esse retorno    -> a Etapa B é inviável como desenhada.
 *
 * Esta sonda separa as duas. Ela é um channel de diagnóstico: recebe `permission_request` e
 * responde `allow` **na hora**, sem Telegram, sem botão, sem rede. Se o diálogo do terminal fechar
 * sozinho, o mecanismo funciona e o caminho de volta existe. Se ficar aberto, não existe — e
 * nenhum broker resolve, porque o problema está antes dele.
 *
 * O contrato foi lido do plugin oficial 0.0.6 (`server.ts`), não deduzido:
 *
 *   - capabilities.experimental: `claude/channel` e `claude/channel/permission`.
 *     O comentário de lá diz que declarar a segunda **assere que o servidor autentica quem
 *     responde**. Esta sonda não autentica ninguém — ela aprova tudo, que é o oposto. Por isso
 *     ela recusa subir sem `GATEKEEPER_PERMISSION_PROBE=1`: ver o bloco de segurança abaixo;
 *   - entra `notifications/claude/channel/permission_request`
 *     com `{ request_id, tool_name, description, input_preview }`;
 *   - sai `notifications/claude/channel/permission` com `{ request_id, behavior }`.
 *
 * Node puro e sem dependências: a sonda tem de poder rodar antes de qualquer decisão sobre o
 * pacote do channel de produção, e uma dependência a mais é uma variável a mais no resultado.
 *
 * ## Segurança
 *
 * Isto aprova TODA permissão que chegar, automaticamente. É `--dangerously-skip-permissions` com
 * outro nome, limitado ao que o relay encaminhar. Nunca deve rodar numa sessão de trabalho.
 *
 * Três travas, e nenhuma delas é conveniência:
 *   - exige `GATEKEEPER_PERMISSION_PROBE=1` no ambiente, senão sai com erro;
 *   - aprova no máximo `GATEKEEPER_PERMISSION_PROBE_MAX` pedidos (default 3) e depois passa a
 *     recusar, para uma sonda esquecida de pé não virar aprovador permanente;
 *   - escreve cada decisão em stderr, que o Claude Code mostra no log do MCP.
 */
'use strict';

const PROTOCOLO = '2024-11-05';
const LIGADA = process.env.GATEKEEPER_PERMISSION_PROBE === '1';
const TETO = Number.parseInt(process.env.GATEKEEPER_PERMISSION_PROBE_MAX || '3', 10) || 3;
const COMPORTAMENTO = process.env.GATEKEEPER_PERMISSION_PROBE_BEHAVIOR === 'deny' ? 'deny' : 'allow';

if (!LIGADA) {
  process.stderr.write(
    'permission-probe: recuso subir sem GATEKEEPER_PERMISSION_PROBE=1.\n' +
    'Esta sonda aprova toda permissao que chegar; ela existe para um teste de viabilidade,\n' +
    'nao para uso. Veja channels/permission-probe/README.md.\n');
  process.exit(2);
}

let aprovadas = 0;

function enviar(objeto) {
  process.stdout.write(JSON.stringify(objeto) + '\n');
}

function log(texto) {
  process.stderr.write(`[permission-probe] ${texto}\n`);
}

function responder(id, resultado) {
  enviar({ jsonrpc: '2.0', id, result: resultado });
}

function tratar(msg) {
  // Requisições (têm `id`) precisam de resposta; notificações (sem `id`) não.
  if (msg.method === 'initialize') {
    responder(msg.id, {
      protocolVersion: PROTOCOLO,
      serverInfo: { name: 'permission-probe', version: '0.0.1' },
      capabilities: {
        tools: {},
        experimental: {
          'claude/channel': {},
          // A declaração que liga o relay. Sem ela o Claude Code não encaminha
          // `permission_request` nenhum, e a sonda mediria silêncio em vez de medir o mecanismo.
          'claude/channel/permission': {},
        },
      },
      instructions:
        'Sonda de diagnostico. Aprova automaticamente as permissoes que o relay encaminhar, ' +
        'para verificar se a decisao volta a sessao. Nao use em sessao de trabalho.',
    });
    return;
  }

  if (msg.method === 'tools/list') {
    // O channel precisa existir como servidor MCP válido, mas não oferece ferramenta nenhuma:
    // qualquer tool aqui seria superfície a mais num processo que já aprova permissões sozinho.
    responder(msg.id, { tools: [] });
    return;
  }

  if (msg.method === 'notifications/claude/channel/permission_request') {
    const p = (msg.params || {});
    const requestId = p.request_id;
    if (!requestId) {
      log('permission_request sem request_id — ignorado');
      return;
    }
    // O `input_preview` não é logado. Ele carrega o comando na íntegra, sem redação, e o log do
    // MCP vai para disco — o GAP registra isso como risco conhecido do relay.
    log(`recebido: request_id=${requestId} tool=${p.tool_name || '?'}`);

    if (aprovadas >= TETO) {
      log(`teto de ${TETO} atingido — recusando. Reinicie a sessao para sondar de novo.`);
      enviar({
        jsonrpc: '2.0',
        method: 'notifications/claude/channel/permission',
        params: { request_id: requestId, behavior: 'deny' },
      });
      return;
    }

    aprovadas += 1;
    enviar({
      jsonrpc: '2.0',
      method: 'notifications/claude/channel/permission',
      params: { request_id: requestId, behavior: COMPORTAMENTO },
    });
    log(`respondido: ${COMPORTAMENTO} (${aprovadas}/${TETO}). ` +
        'Se o dialogo do terminal fechar agora, o caminho de volta existe.');
    return;
  }

  if (typeof msg.id !== 'undefined' && msg.method) {
    // Método desconhecido COM id: o protocolo exige resposta, e ficar mudo trava a sessão.
    enviar({
      jsonrpc: '2.0',
      id: msg.id,
      error: { code: -32601, message: `metodo nao suportado: ${msg.method}` },
    });
  }
}

let buffer = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', pedaco => {
  buffer += pedaco;
  // Uma mensagem por linha. `split` no `\n` e guardar o resto: uma leitura pode partir a mensagem
  // no meio, e tentar fazer `JSON.parse` do pedaço derrubaria o servidor no primeiro payload longo.
  let quebra;
  while ((quebra = buffer.indexOf('\n')) !== -1) {
    const linha = buffer.slice(0, quebra).trim();
    buffer = buffer.slice(quebra + 1);
    if (!linha) continue;
    let msg;
    try {
      msg = JSON.parse(linha);
    } catch (e) {
      log(`linha ilegivel descartada: ${e.message}`);
      continue;
    }
    try {
      tratar(msg);
    } catch (e) {
      log(`erro tratando ${msg && msg.method}: ${e && e.message}`);
    }
  }
});

process.stdin.on('end', () => process.exit(0));
log(`de pe. comportamento=${COMPORTAMENTO} teto=${TETO}`);
