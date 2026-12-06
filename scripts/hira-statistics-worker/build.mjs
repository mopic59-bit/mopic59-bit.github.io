import { mkdir, readFile, writeFile } from 'node:fs/promises';

const directory = new URL('./', import.meta.url);
const frontend = new URL('../../clinical-tools/hira-statistics/', directory);
const read = (base, file) => readFile(new URL(file, base), 'utf8');
const index = (await read(frontend, 'index.html')).replace('<html lang="ko">', '<html lang="ko" data-backend="shared">');
const assets = {
  '/': ['text/html; charset=utf-8', index],
  '/style.css': ['text/css; charset=utf-8', await read(frontend, 'style.css')],
  '/app.js': ['text/javascript; charset=utf-8', await read(frontend, 'app.js')],
  '/manage': ['text/html; charset=utf-8', await read(directory, 'manage.html')],
  '/manage.js': ['text/javascript; charset=utf-8', await read(directory, 'manage.js')]
};
const source = await read(directory, 'server.mjs');
const bundle = source.replace("import assets from './assets.generated.mjs';", () => 'const assets=' + JSON.stringify(assets) + ';');
await mkdir(new URL('dist/server/', directory), { recursive: true });
await writeFile(new URL('dist/server/index.js', directory), bundle);
