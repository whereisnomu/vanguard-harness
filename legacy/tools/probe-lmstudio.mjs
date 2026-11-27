import { randomBytes } from 'node:crypto';

const usage = 'Usage: node probe-lmstudio.mjs --list [--port 1234] OR --model ID [--mode chat|tool|all] [--port 1234] [--max-tokens 2048] [--timeout-ms 90000]';
const args = process.argv.slice(2);

function parseArgs() {
  const options = new Map();
  for (let i = 0; i < args.length; i++) {
    const key = args[i];
    if (!['--list', '--model', '--mode', '--port', '--max-tokens', '--timeout-ms'].includes(key) || options.has(key)) {
      throw new Error(usage);
    }
    if (key === '--list') options.set(key, true);
    else {
      const value = args[++i];
      if (!value || value.startsWith('--')) throw new Error(usage);
      options.set(key, value);
    }
  }
  const list = options.has('--list');
  if (list ? [...options.keys()].some(k => !['--list', '--port'].includes(k)) : !options.has('--model')) {
    throw new Error(usage);
  }
  function number(key, fallback, max) {
    const value = options.get(key) ?? String(fallback);
    const n = Number(value);
    if (!/^\d+$/.test(value) || !Number.isSafeInteger(n) || n < 1 || n > max) {
      throw new Error(key + ' must be an integer from 1 to ' + max);
    }
    return n;
  }
  const mode = options.get('--mode') ?? 'all';
  if (!['chat', 'tool', 'all'].includes(mode)) throw new Error(usage);
  return {
    list, mode, model: options.get('--model'),
    port: number('--port', 1234, 65535),
    maxTokens: number('--max-tokens', 2048, 65536),
    timeout: number('--timeout-ms', 90000, 600000),
  };
}

function check(condition, reason) {
  if (!condition) throw new Error(reason);
}

async function main() {
  if (args.length === 1 && args[0] === '--help') {
    console.log(usage);
    return;
  }
  const opts = parseArgs();
  const headers = { 'content-type': 'application/json' };
  if (process.env.LM_STUDIO_API_TOKEN) headers.authorization = 'Bearer ' + process.env.LM_STUDIO_API_TOKEN;

  async function request(path, body) {
    const url = 'http://127.0.0.1:' + opts.port + '/v1/' + path;
    const init = { headers, redirect: 'error', signal: AbortSignal.timeout(opts.timeout) };
    if (body) Object.assign(init, { method: 'POST', body: JSON.stringify(body) });
    let response;
    try {
      response = await fetch(url, init);
    } catch (error) {
      throw new Error('Request to ' + url + ' failed (' + (error.cause?.code ?? error.name) + '); check server, port, and timeout.');
    }
    check(response.ok, 'HTTP ' + response.status + ' at ' + path + '; check server logs, model ID, or authentication.');
    return response.json();
  }

  if (opts.list) {
    const data = (await request('models')).data;
    check(Array.isArray(data), 'Missing models list.');
    if (!data.length) console.log('No models returned.');
    for (const entry of data) console.log(entry.id);
    return;
  }

  async function complete(messages, tools) {
    const body = { model: opts.model, messages, max_tokens: opts.maxTokens, stream: false };
    if (tools) body.tools = tools;
    const choice = (await request('chat/completions', body)).choices?.[0];
    check(choice?.message, 'No message in response.');
    check(choice.finish_reason !== 'length', 'Generation reached max_tokens.');
    return choice.message;
  }

  const valueOf = message => {
    const content = String(message.content ?? '').trim();
    // Some backends put a complete reasoning block in content rather than a separate field.
    return content.replace(/^<think>[\s\S]*?<\/think>\s*/i, '').trim();
  };
  async function run(label, test) {
    const start = performance.now();
    try {
      await test();
      console.log('PASS ' + label + ' (' + Math.round(performance.now() - start) + ' ms)');
    } catch (error) {
      console.error('FAIL ' + label + ': ' + error.message);
      process.exitCode = 1;
    }
  }
  if (opts.mode !== 'tool') await run('chat', async () => {
    const msg = await complete([{ role: 'user', content: 'Reply with exactly HARNESS_OK and no other text.' }]);
    check(valueOf(msg) === 'HARNESS_OK', 'Final content did not match HARNESS_OK exactly.');
  });
  if (opts.mode !== 'chat') await run('tool', async () => {
    const toolName = 'lookup_fixture';
    const tools = [{ type: 'function', function: {
      name: toolName,
      description: 'Read a synthetic test value by key.',
      parameters: {
        type: 'object', properties: { key: { type: 'string' } },
        required: ['key'], additionalProperties: false,
      },
    } }];
    const messages = [{
      role: 'user',
      content: 'Call lookup_fixture with key "sample". Then reply with exactly the value returned, without quotes or formatting.',
    }];
    const msg = await complete(messages, tools);
    check(Array.isArray(msg.tool_calls) && msg.tool_calls.length === 1, 'Expected exactly one structured tool call.');
    const call = msg.tool_calls[0];
    check(call.id && call.type === 'function' && call.function?.name === toolName, 'Unexpected tool or missing tool call ID.');
    let toolArgs;
    try { toolArgs = JSON.parse(call.function.arguments); } catch { throw new Error('Tool arguments are not valid JSON.'); }
    check(toolArgs?.key === 'sample' && Object.keys(toolArgs).length === 1, 'Tool arguments did not match {key:"sample"}.');

    const answer = 'VALUE_' + randomBytes(5).toString('hex').toUpperCase();
    messages.push(
      { role: 'assistant', content: msg.content ?? null, tool_calls: msg.tool_calls },
      { role: 'tool', tool_call_id: call.id, content: answer },
    );
    const final = await complete(messages, tools);
    check(!final.tool_calls?.length && valueOf(final) === answer, 'The model did not return the tool value exactly.');
  });
}

main().catch(error => {
  console.error('probe: ' + error.message);
  process.exitCode = 1;
});
