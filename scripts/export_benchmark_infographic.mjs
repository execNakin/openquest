#!/usr/bin/env node
// Export the local infographic with its CSS poster size instead of the CLI's Letter default.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const directory = resolve(process.argv[2]);
const session = process.argv[3] ?? 'benchmark-e43493298270';
const html = resolve(directory, 'visuals/infographic.html');
const pdf = resolve(directory, 'visuals/infographic.pdf');
const pageURL = pathToFileURL(html).href;
execFileSync('agent-browser', ['--session', session, 'open', pageURL], { encoding: 'utf8' });
const endpoint = JSON.parse(execFileSync('agent-browser', [
  '--session', session, 'get', 'cdp-url', '--json',
], { encoding: 'utf8' }));
if (!endpoint.success) throw new Error('Could not inspect the named browser session');

const socket = new WebSocket(endpoint.data.cdpUrl);
const pending = new Map();
let nextID = 0;
socket.addEventListener('message', event => {
  const message = JSON.parse(event.data);
  const request = pending.get(message.id);
  if (!request) return;
  pending.delete(message.id);
  clearTimeout(request.timeout);
  if (message.error) request.reject(new Error(JSON.stringify(message.error)));
  else request.resolve(message.result);
});

function send(method, params = {}, sessionId) {
  return new Promise((resolveRequest, reject) => {
    const id = ++nextID;
    const timeout = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`Export timed out: ${method}`));
    }, 20000);
    pending.set(id, { resolve: resolveRequest, reject, timeout });
    socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  });
}

const settings = {
  printBackground: true,
  preferCSSPageSize: true,
  marginTop: 0,
  marginBottom: 0,
  marginLeft: 0,
  marginRight: 0,
};
try {
  await new Promise((resolveOpen, reject) => {
    socket.addEventListener('open', resolveOpen, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  const targets = await send('Target.getTargets');
  const target = targets.targetInfos.find(item => item.type === 'page' && item.url === pageURL);
  if (!target) throw new Error('Expected infographic tab was not found');
  const attached = await send('Target.attachToTarget', { targetId: target.targetId, flatten: true });
  const result = await send('Page.printToPDF', settings, attached.sessionId);
  const bytes = Buffer.from(result.data, 'base64');
  writeFileSync(pdf, bytes);
  writeFileSync(resolve(directory, 'visuals/pdf-export.json'), JSON.stringify({
    at: new Date().toISOString(),
    method: 'Chromium Page.printToPDF through the named agent-browser session',
    settings,
    html_sha256: createHash('sha256').update(readFileSync(html)).digest('hex'),
    pdf_sha256: createHash('sha256').update(bytes).digest('hex'),
    bytes: bytes.length,
  }, null, 2));
  console.log(JSON.stringify({ pdf, bytes: bytes.length, settings }));
} finally {
  socket.close();
  for (const request of pending.values()) clearTimeout(request.timeout);
}
