// Static page rules: no inline scripts or handlers, no external URLs, no .mjs, CSP present,
// every id the script uses exists.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const files = [];
(function walk(d) {
  for (const f of readdirSync(d)) {
    if (f === 'node_modules') continue;
    const p = join(d, f);
    if (statSync(p).isDirectory()) walk(p); else files.push(p);
  }
})(ROOT);
const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
const app = readFileSync(join(ROOT, 'app.js'), 'utf8');

test('no .mjs files', () => {
  assert.deepEqual(files.filter((f) => f.endsWith('.mjs')), []);
});

test('no inline scripts, styles or handlers', () => {
  for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)) {
    assert.match(m[1], /\bsrc="[^"]+"/);
    assert.equal(m[2].trim(), '');
  }
  assert.doesNotMatch(html, /\son[a-z]+\s*=/i);
  assert.doesNotMatch(html, /<style\b/i);
  assert.doesNotMatch(html, /\sstyle\s*=/i);
});

test('CSP allows only self', () => {
  const m = html.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/);
  assert.ok(m);
  assert.match(m[1], /default-src 'self'/);
  assert.match(m[1], /script-src 'self'(;|$)/);
  assert.doesNotMatch(m[1], /unsafe-inline|unsafe-eval|https?:/);
});

test('no external URLs in page sources', () => {
  for (const f of files.filter((p) => /\.(html|js|css)$/.test(p) && !p.includes(`${join('web', 'test')}`))) {
    const s = readFileSync(f, 'utf8');
    assert.doesNotMatch(s, /\b(https?:)?\/\/[a-z0-9.-]+\.[a-z]{2,}/i, f);
  }
});

test('every element id used by app.js exists in index.html', () => {
  const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]));
  for (const m of app.matchAll(/\$\('([^']+)'\)/g)) assert.ok(ids.has(m[1]), m[1]);
});
