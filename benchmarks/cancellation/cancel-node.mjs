// Local Streamable HTTP exercise. Node 20 or later. No third-party dependencies.
const mode = process.argv[2];
const url = process.env.MCP_TEST_URL;
const protocol = '2025-11-25';
let session;

function check(value, reason) {
  if (!value) throw new Error(reason);
}

function headers(initial = false) {
  const h = {
    Accept: 'application/json, text/event-stream',
    'Content-Type': 'application/json',
  };
  if (!initial) h['MCP-Protocol-Version'] = protocol;
  if (session !== undefined) h['Mcp-Session-Id'] = session;
  return h;
}

function post(body, signal = AbortSignal.timeout(8000)) {
  return fetch(url, {
    method: 'POST',
    headers: headers(body.method === 'initialize'),
    body: JSON.stringify({ jsonrpc: '2.0', ...body }),
    redirect: 'error',
    signal,
  });
}

// Accept both JSON and SSE replies, including a leading SSE heartbeat.
async function receive(response, id) {
  check(response.ok, 'RPC request failed');
  const type = (response.headers.get('content-type') || '').split(';')[0].trim();
  const valid = obj => obj?.jsonrpc === '2.0' && obj.id === id && !obj.error
    && obj.result !== null && typeof obj.result === 'object';
  if (type === 'application/json') {
    const obj = await response.json();
    check(valid(obj), 'Unexpected JSON response');
    return obj.result;
  }
  check(type === 'text/event-stream' && response.body, 'Unexpected response type');
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';
  try {
    for (;;) {
      const { value, done } = await reader.read();
      pending += done ? '\n\n' : value;
      check(pending.length <= 1024 * 1024, 'SSE response too large');
      const events = pending.split(/\r?\n\r?\n/);
      pending = events.pop();
      for (const event of events) {
        const data = event.split(/\r?\n/).filter(line => line.startsWith('data:'))
          .map(line => line.slice(5).trimStart()).join('\n');
        if (!data) continue;
        const obj = JSON.parse(data);
        if (obj?.id !== id) continue;
        check(valid(obj), 'Unexpected SSE response');
        return obj.result;
      }
      if (done) throw new Error('SSE stream ended before reply');
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}

async function notify(method, params = {}) {
  const response = await post({ method, params });
  await response.body?.cancel();
  check(response.status === 202, 'Notification was not accepted');
}

async function main() {
  check(['explicit', 'abort', 'bad-id'].includes(mode) && process.argv.length === 3,
    'Use explicit, abort or bad-id');
  check(typeof url === 'string' && /^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}\/[a-zA-Z0-9_-]+\/mcp$/.test(url)
    && new URL(url).href === url, 'Expected local lab URL');
  const init = await post({
    id: 1, method: 'initialize',
    params: { protocolVersion: protocol, capabilities: {}, clientInfo: { name: 'node-fetch', version: process.version } },
  });
  const result = await receive(init, 1);
  check(result.protocolVersion === protocol, 'Unexpected MCP revision');
  if (init.headers.has('Mcp-Session-Id')) session = init.headers.get('Mcp-Session-Id');
  await notify('notifications/initialized');

  const controller = new AbortController();
  const pending = post({
    id: 0, method: 'tools/call', params: { name: 'write_marker', arguments: {} },
  }, controller.signal).then(r => receive(r, 0)).then(
    () => 'returned',
    error => controller.signal.aborted && error?.name === 'AbortError' ? 'cancelled' : 'failed',
  );
  try {
    const ready = await fetch(url + '/ready', {
      redirect: 'error', signal: AbortSignal.timeout(5500),
    });
    check(ready.status === 200 && (await ready.json()).ready === true, 'Tool did not reach the barrier');
    controller.abort();
    const local = await pending;
    check(local === 'cancelled', 'Call did not abort locally');
    if (mode !== 'abort') {
      await notify('notifications/cancelled', { requestId: mode === 'bad-id' ? '0' : 0 });
    }
    await receive(await post({ id: 2, method: 'ping' }), 2);
    console.log(JSON.stringify({ driver: 'node-fetch', version: process.version, mode, local, ping: true }));
  } finally {
    controller.abort();
  }
}

main().catch(() => {
  console.error('Local MCP probe failed. Check the mode, lab URL, server and negotiated revision.');
  process.exitCode = 1;
});
