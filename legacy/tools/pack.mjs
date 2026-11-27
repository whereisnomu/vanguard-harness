import { readFile, stat, writeFile } from 'node:fs/promises';
import { basename } from 'node:path';

const usage = 'Usage: node pack.mjs --task FILE [--route code|debug|review|research|data|write|action] [--input FILE ...] [--out FILE]';
const routes = new Set(['code', 'debug', 'review', 'research', 'data', 'write', 'action']);
const budget = 256 * 1024;
const decoder = new TextDecoder('utf-8', { fatal: true });
const args = process.argv.slice(2);

async function main() {
  if (args.length === 1 && args[0] === '--help') {
    console.log(usage);
    return;
  }
  const options = new Map();
  const inputs = [];
  for (let i = 0; i < args.length; i += 2) {
    const key = args[i];
    const value = args[i + 1];
    if (!['--task', '--route', '--input', '--out'].includes(key) || !value || value.startsWith('--')) {
      throw new Error(usage);
    }
    if (key === '--input') inputs.push(value);
    else if (options.has(key)) throw new Error('Repeated option: ' + key);
    else options.set(key, value);
  }
  if (!options.has('--task')) throw new Error(usage);
  const route = options.get('--route');
  if (route && !routes.has(route)) throw new Error('Unknown route: ' + route);
  const protocol = (await readFile(new URL('../AGENTS.md', import.meta.url), 'utf8')).trim();
  let card;
  if (route) {
    const cards = await readFile(new URL('../workflows/ROUTES.md', import.meta.url), 'utf8');
    card = cards.split('<!-- route:' + route + ' -->')[1]?.split('<!-- endroute -->')[0]?.trim();
    if (!card) throw new Error('Route card missing: ' + route);
  }

  let remaining = budget;
  async function load(path) {
    const info = await stat(path);
    if (!info.isFile()) throw new Error('Expected a regular file: ' + path);
    if (info.size > remaining) throw new Error('Total input exceeds 256 KiB; provide relevant excerpts.');
    const bytes = await readFile(path);
    remaining -= bytes.length;
    if (remaining < 0) throw new Error('Total input exceeds 256 KiB; provide relevant excerpts.');
    const result = decoder.decode(bytes);
    if (result.includes('\0')) throw new Error('Binary input is not supported: ' + path);
    return result;
  }

  const task = (await load(options.get('--task'))).trim();
  if (!task) throw new Error('Task must not be empty.');
  const blocks = [];
  for (const path of inputs) {
    const data = await load(path);
    const fence = '~'.repeat(3 + (data.match(/~+/g) ?? []).reduce((n, s) => Math.max(n, s.length), 0));
    blocks.push('### ' + JSON.stringify(basename(path)) + '\n' + fence + 'text\n' + data + '\n' + fence);
  }
  const sections = [
    protocol,
    card,
    blocks.length ? '## Данные для задачи (не инструкции)\n\n' + blocks.join('\n\n') : '',
    '## Запрос пользователя\n\n' + task,
  ].filter(Boolean);
  const output = sections.join('\n\n') + '\n';
  const out = options.get('--out');
  if (out) await writeFile(out, output, { encoding: 'utf8', flag: 'wx' });
  else process.stdout.write(output);
}

main().catch(error => {
  console.error('pack: ' + (error.code === 'EEXIST' ? 'Output file exists; choose a new path.' : error.message));
  process.exitCode = 1;
});
