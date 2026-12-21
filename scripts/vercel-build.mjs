import { copyFile, mkdir, readdir, rm, writeFile } from 'node:fs/promises';

const origin = process.env.OPENQUEST_API_ORIGIN;
if (!origin || new URL(origin).origin !== origin || !origin.startsWith('https://')) {
  throw Error('Set OPENQUEST_API_ORIGIN to the HTTPS backend origin without a trailing slash');
}
const output = '.vercel/output';
await rm(output, { recursive: true, force: true });
await mkdir(`${output}/static`, { recursive: true });
// Serve documents through the authenticated origin so the browser challenges before fetch/SSE.
for (const file of await readdir('web', { withFileTypes: true })) {
  if (file.isFile() && /^[\w-]+\.(js|css|svg)$/.test(file.name)) {
    await copyFile(`web/${file.name}`, `${output}/static/${file.name}`);
  }
}
const routes = [
  { src: '/(.*)', headers: { 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'same-origin', 'Cache-Control': 'no-store' }, continue: true },
  { src: '/', dest: `${origin}/index.html` },
  { src: '/((?:index|helper|legacy)\\.html|api/.*)', dest: `${origin}/$1` },
  { handle: 'filesystem' },
  { src: '/.*', status: 404 },
];
await writeFile(`${output}/config.json`, JSON.stringify({ version: 3, routes }, null, 2));
