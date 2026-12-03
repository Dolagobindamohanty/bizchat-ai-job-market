import { cpSync, mkdirSync, rmSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { build } from 'esbuild';

const root = process.cwd();
const src = join(root, 'frontend');
const dist = join(root, 'frontend', 'dist');

rmSync(dist, { recursive: true, force: true });
mkdirSync(dist, { recursive: true });

// Copy static assets
for (const entry of readdirSync(src)) {
  if (entry === 'dist') continue;
  const from = join(src, entry);
  const to = join(dist, entry);
  cpSync(from, to, { recursive: true });
}

// Bundle/minify JS files in place in dist
for (const file of ['app.js', 'dashboard-views.js', 'jobmatch.js']) {
  await build({
    entryPoints: [join(src, file)],
    outfile: join(dist, file),
    bundle: false,
    minify: true,
    target: ['es2019'],
    format: 'iife',
    allowOverwrite: true,
  });
}

console.log('frontend build complete -> frontend/dist');
