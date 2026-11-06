#!/usr/bin/env node
// Local policy adapter. The upstream bundle in vendor/ is copied byte-for-byte.
import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { lstatSync, mkdirSync } from 'node:fs';
import { dirname, resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const options = {
  out: { type: 'string', short: 'o' }, output: { type: 'string' },
  'output-dir': { type: 'string' },
  'no-open': { type: 'boolean' }, open: { type: 'boolean' },
  theme: { type: 'string' }, template: { type: 'string' }, style: { type: 'string' },
  mode: { type: 'string' }, voice: { type: 'string' }, mp4: { type: 'boolean' },
  'audio-map': { type: 'string' }, webm: { type: 'boolean' },
  pdf: { type: 'string' }, png: { type: 'string' }, replace: { type: 'string' },
  panel: { type: 'string' }, from: { type: 'string' },
  days: { type: 'string' }, all: { type: 'boolean' }, 'dry-run': { type: 'boolean' },
  port: { type: 'string' }, lan: { type: 'boolean' }, tailscale: { type: 'boolean' },
  'public-url': { type: 'string' }, 'secret-file': { type: 'string' },
  use: { type: 'boolean' }, force: { type: 'boolean' }, remote: { type: 'boolean' },
  help: { type: 'boolean', short: 'h' }, version: { type: 'boolean', short: 'v' },
};

try {
  if (Number(process.versions.node.split('.')[0]) < 20) throw new Error('Node.js 20+ is required');
  const args = process.argv.slice(2);
  const { values, positionals, tokens } = parseArgs({ args, options, allowPositionals: true, tokens: true });
  const [command, target] = positionals;
  const informational = values.help || values.version;
  if (!values.help && !values.version && command &&
      !['render', 'video', 'patch', 'export', 'lint', 'config', 'list', 'help', 'theme', 'clean', 'serve'].includes(command)) {
    throw new Error('Supported commands: render, video, patch, export, lint, config, list, help, theme, clean, serve. Upgrade via update_answer_html_snapshot.py.');
  }
  if (!informational) {
    if (command === 'clean' && !values['dry-run']) {
      throw new Error('blocked: deletion needs an authorized host with trusted Policy context. This CLI exposes clean --dry-run only.');
    }
    if (command === 'theme' && (['add', 'update'].includes(target) || values.remote)) {
      throw new Error('blocked: remote theme access needs an authorized host with trusted Policy context. Local theme check/list remain available.');
    }
    if (command === 'theme' && target === 'remove') {
      throw new Error('blocked: theme deletion needs an authorized host with trusted Policy context.');
    }
    if (command === 'serve' && (values.lan || values.tailscale || values['public-url'] !== undefined || values['secret-file'] !== undefined)) {
      throw new Error('blocked: external serving needs an authorized host with trusted Policy context. This CLI serves loopback only.');
    }
    if (values.voice !== undefined && !['off', 'system'].includes(values.voice)) {
      throw new Error('blocked: external or paid voice needs an authorized host with trusted Policy context. Use off, system or a local audio map.');
    }
    if (values['audio-map'] !== undefined && values.voice !== undefined) throw new Error('Choose --audio-map or --voice, not both.');
    if ((values.pdf !== undefined || values.png !== undefined) && command !== 'export') throw new Error('--pdf/--png apply to export.');
    if ((values['audio-map'] !== undefined || values.mp4 || values.webm) && !['video', 'patch'].includes(command)) {
      throw new Error('--audio-map/--mp4/--webm apply to video or a video patch.');
    }
    for (const key of ['pdf', 'png', 'audio-map', 'from', 'replace', 'secret-file', 'public-url']) {
      if (values[key] !== undefined && !values[key].trim()) throw new Error(`--${key} must not be empty`);
      if (tokens.filter(token => token.kind === 'option' && token.name === key).length > 1) throw new Error(`Provide --${key} only once`);
    }
  }
  const outputValues = ['out', 'output', 'output-dir'].filter(key => values[key] !== undefined);
  if (outputValues.length > 1 || tokens.filter(token => token.kind === 'option' && outputValues.includes(token.name)).length > 1) {
    throw new Error('Choose one --out/-o/--output FILE or --output-dir DIRECTORY');
  }
  if (outputValues.some(key => !values[key].trim())) throw new Error('Output path must not be empty');
  const stateDirectoryCommand = ['theme', 'config', 'clean', 'serve', 'list', 'help'].includes(command);
  if (outputValues.length && !['render', 'video'].includes(command) && !(stateDirectoryCommand && outputValues[0] === 'output-dir')) {
    throw new Error('File output options apply to render/video; export uses --pdf/--png, patch updates its input. --output-dir can select task-local management state.');
  }
  const forwarded = [];
  // Rebuild from parsed tokens, so option-looking paths and -- terminators retain their meaning.
  for (const token of tokens) {
    if (token.kind === 'option' && ['out', 'output', 'output-dir'].includes(token.name)) continue;
    if (token.kind === 'option') {
      const value = ['pdf', 'png'].includes(token.name) ? resolve(token.value) : token.value;
      forwarded.push(`--${token.name}${value === undefined ? '' : `=${value}`}`);
    }
    else if (token.kind === 'positional') forwarded.push(token.value);
    else if (token.kind === 'option-terminator') forwarded.push('--');
  }
  const uniqueName = `answer-${new Date().toISOString().replace(/[:.]/g, '-')}-${randomUUID().slice(0, 8)}.html`;
  let output;
  if (['render', 'video'].includes(command) && !values.help && !values.version) {
    output = resolve(values.out ?? values.output ?? join(values['output-dir'] ?? 'output', uniqueName));
    forwarded.unshift(`--out=${output}`);
  }
  // A patched video can carry its original paid voice or inherit configured TTS.
  // Set an explicit local default for both new videos and existing video patches.
  if (['video', 'patch'].includes(command) && values.voice === undefined && values['audio-map'] === undefined) forwarded.unshift('--voice=off');
  const dataRoot = output ? dirname(output)
    : command === 'patch' && target ? dirname(resolve(target))
    : command === 'export' && values.pdf ? dirname(resolve(values.pdf))
    : command === 'export' && values.png ? resolve(values.png)
    : resolve(values['output-dir'] ?? 'output');
  const home = join(dataRoot, '.wuyong-answer-html');
  const temporary = join(home, 'tmp');
  const env = { ...process.env, AM_HOME: home, AM_NO_OPEN: '1', AM_NO_UPDATE_CHECK: '1',
    TMPDIR: temporary, TMP: temporary, TEMP: temporary };
  if (!informational && ['export', 'video', 'clean', 'serve'].includes(command)) {
    let current = resolve(temporary);
    while (true) {
      if (lstatSync(current, { throwIfNoEntry: false })?.isSymbolicLink()) throw new Error('Task-local runtime state must not use links or junctions.');
      const parent = dirname(current);
      if (parent === current) break;
      current = parent;
    }
    mkdirSync(temporary, { recursive: true });
  }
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
