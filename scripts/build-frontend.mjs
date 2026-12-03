import { cpSync, mkdirSync, rmSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

const root = process.cwd();
const src = join(root, 'frontend');
const dist = join(root, 'frontend', 'dist');

rmSync(dist, { recursive: true, force: true });
mkdirSync(dist, { recursive: true });

for (const entry of readdirSync(src)) {
  if (entry === 'dist') continue;
  cpSync(join(src, entry), join(dist, entry), { recursive: true });
}

try {
  const { build } = await import('esbuild');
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
  console.log('frontend build complete (minified) -> frontend/dist');
} catch (err) {
  console.warn('esbuild unavailable, copied unminified assets -> frontend/dist', err?.message || err);
}
