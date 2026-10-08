#!/usr/bin/env node
// Local policy adapter. The upstream bundle in vendor/ is copied byte-for-byte.
import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { dirname, resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const options = {
  out: { type: 'string', short: 'o' }, output: { type: 'string' },
  'output-dir': { type: 'string' },
  'no-open': { type: 'boolean' }, open: { type: 'boolean' },
  theme: { type: 'string' }, template: { type: 'string' }, style: { type: 'string' },
  mode: { type: 'string' }, voice: { type: 'string' }, mp4: { type: 'boolean' },
  panel: { type: 'string' }, from: { type: 'string' },
  help: { type: 'boolean', short: 'h' }, version: { type: 'boolean', short: 'v' },
};

try {
  if (Number(process.versions.node.split('.')[0]) < 20) throw new Error('Node.js 20+ is required');
  const args = process.argv.slice(2);
  const { values, positionals, tokens } = parseArgs({ args, options, allowPositionals: true, tokens: true });
  const [command, target] = positionals;
  if (!values.help && !values.version && command &&
      !['render', 'video', 'patch', 'lint', 'config', 'list', 'help'].includes(command)) {
    throw new Error('Supported commands: render, video, patch, lint, config, list, help. Upgrade via update_answer_html_snapshot.py.');
  }
  const outputValues = ['out', 'output', 'output-dir'].filter(key => values[key] !== undefined);
  if (outputValues.length > 1 || tokens.filter(token => token.kind === 'option' && outputValues.includes(token.name)).length > 1) {
    throw new Error('Choose one --out/-o/--output FILE or --output-dir DIRECTORY');
  }
  if (outputValues.some(key => !values[key].trim())) throw new Error('Output path must not be empty');
  if (outputValues.length && !['render', 'video'].includes(command)) throw new Error('Output options apply to render/video; patch updates its input file');
  const forwarded = [];
  // Rebuild from parsed tokens, so option-looking paths and -- terminators retain their meaning.
  for (const token of tokens) {
    if (token.kind === 'option' && ['out', 'output', 'output-dir'].includes(token.name)) continue;
    if (token.kind === 'option') forwarded.push(`--${token.name}${token.value === undefined ? '' : `=${token.value}`}`);
    else if (token.kind === 'positional') forwarded.push(token.value);
    else if (token.kind === 'option-terminator') forwarded.push('--');
  }
  const uniqueName = `answer-${new Date().toISOString().replace(/[:.]/g, '-')}-${randomUUID().slice(0, 8)}.html`;
  let output;
  if (['render', 'video'].includes(command) && !values.help && !values.version) {
    output = resolve(values.out ?? values.output ?? join(values['output-dir'] ?? 'output', uniqueName));
    forwarded.unshift(`--out=${output}`);
    if (command === 'video' && values.voice === undefined) forwarded.unshift('--voice=off');
  }
  const dataRoot = output ? dirname(output) : command === 'patch' && target ? dirname(resolve(target)) : resolve('output');
  const env = { ...process.env, AM_HOME: join(dataRoot, '.wuyong-answer-html'), AM_NO_OPEN: '1', AM_NO_UPDATE_CHECK: '1' };
  if (!command || values.help) {
    console.log('wuyong-answer-html: default output is <cwd>/output/. --out/-o/--output FILE or --output-dir DIR overrides it.');
    console.log('Relative paths resolve from cwd. patch updates its input; --open opens a browser. State stays beside outputs.');
  }
  const bundle = fileURLToPath(new URL('./vendor/am.mjs', import.meta.url));
  const child = spawn(process.execPath, [bundle, ...forwarded], { env, stdio: 'inherit' });
  child.on('error', error => { console.error(error.message); process.exitCode = 1; });
  child.on('exit', (code, signal) => { process.exitCode = code ?? (signal ? 1 : 0); });
} catch (error) {
  console.error(`wuyong-answer-html: ${error.message}`);
  process.exitCode = 2;
}
