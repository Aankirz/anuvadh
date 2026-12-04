const fs = require('node:fs/promises');
const path = require('node:path');
const { createRequire } = require('node:module');
const packageFolder = process.argv[2];
if (!packageFolder) throw new Error('Pass the folder containing the cached preview packages.');
const dependencies = path.resolve(packageFolder, 'node_modules');
const { build } = createRequire(path.join(dependencies, 'preview.cjs'))('esbuild');

async function main() {
  const web = path.resolve(__dirname, '../web');
  const out = path.join(web, 'out');
  await fs.mkdir(out, {recursive:true});
  await build({
    stdin: {
      contents: "import React from 'react'; import { createRoot } from 'react-dom/client'; import Desk from './app/desk.js'; import './app/styles.css'; createRoot(document.querySelector('#root')).render(React.createElement(Desk, {role: location.pathname.startsWith('/customer') ? 'customer' : 'rep'}));",
      resolveDir: web,
    },
    loader: {'.js':'jsx'}, jsx: 'automatic', bundle: true, minify: true,
    define: {'process.env.NODE_ENV': '"production"'},
    nodePaths: [dependencies],
    outfile: path.join(out, 'preview.js'),
  });
  await fs.copyFile(path.join(web, 'public', 'pcm-worklet.js'), path.join(out, 'pcm-worklet.js'));
  const html = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Anuvadh | QuickBite Support</title><link rel="stylesheet" href="/preview.css"><div id="root"></div><script defer src="/preview.js"></script></html>';
  for (const route of ['support', 'customer']) {
    const directory = path.join(out, route);
    await fs.mkdir(directory, {recursive:true});
    await fs.writeFile(path.join(directory, 'index.html'), html);
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });