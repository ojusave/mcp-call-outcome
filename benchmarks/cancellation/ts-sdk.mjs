/** Local HTTP batch. The MCP SDK itself handles cancellation when the signal fires. */
import { readFileSync } from 'node:fs';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';

const url = process.env.MCP_TEST_URL;
const mode = process.argv[2];
const version = JSON.parse(readFileSync(new URL('./node_modules/@modelcontextprotocol/sdk/package.json', import.meta.url))).version;
function ensure(value) { if (!value) throw new Error('Trial incomplete'); }

async function run() {
  ensure(/^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}\/[a-f0-9]{32}\/mcp$/.test(url));
  ensure(['close', 'drain', 'ping'].includes(mode));
  let attempted = 0, acknowledged = 0;
  const delivery = Promise.withResolvers();
  const observer = async (path, init) => {
    ensure(String(path) === url);
    const notice = init?.method === 'POST' && JSON.parse(init.body).method === 'notifications/cancelled';
    if (notice) attempted++;
    try {
      const response = await fetch(path, {...init, redirect: 'error'});
      if (notice && response.status === 202) {
        acknowledged++;
        delivery.resolve(true);
      }
      return response;
    } catch (error) {
      if (notice) delivery.resolve(false);
      throw error;
    }
  };
  const transport = new StreamableHTTPClientTransport(new URL(url), {fetch:observer});
  const client = new Client({name:'local-batch',version:'0.1.0'});
  let cancelled = false;
  const controller = new AbortController();
  try {
    await client.connect(transport);
    ensure(transport.protocolVersion === '2025-11-25');
    for (const name of ['first_item','write_marker','third_item']) {
      const call = client.callTool({name,arguments:{}}, undefined, {
        signal: name === 'write_marker' ? controller.signal : undefined, timeout:7500
      });
      if (name === 'write_marker') {
        const pending = call.then(() => false, e => controller.signal.aborted && e?.message?.includes('fixture-stop'));
        const ready = await fetch(url+'/ready',{redirect:'error',signal:AbortSignal.timeout(5500)});
        ensure(ready.ok && (await ready.json()).ready);
        controller.abort('fixture-stop');
        cancelled = await pending;
        ensure(cancelled);
        break;
      }
      ensure((await call).content?.[0]?.text === 'first done');
    }
    if (mode === 'drain') {
      const deadline = new Promise(resolve => setTimeout(resolve, 1500, false).unref());
      ensure(await Promise.race([delivery.promise,deadline]));
    }
    if (mode === 'ping') await client.ping({timeout:2500});
    await transport.terminateSession();
  } finally {
    await client.close();
  }
  // Give the fetch observer a chance to record closure after transport shutdown.
  await new Promise(resolve => setImmediate(resolve));
  console.log(JSON.stringify({driver:'ts-sdk',version,mode,local:'cancelled',ping:mode==='ping',attempted,acknowledged}));
}

run().catch(() => {console.error('Batch trial incomplete');process.exitCode=1;});
