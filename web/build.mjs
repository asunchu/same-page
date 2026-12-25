import { build } from 'esbuild';
import { cpSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
rmSync('plugin/web/dist', { recursive: true, force: true });
// All fonts come from this computer. Xiaolai (12 MB, Chinese) is left out, so those characters use a system font.
// Liberation is left out too, because its licence is unclear.
let removed = 0;
const localFonts = { name: 'local-fonts', setup: (b) => b.onLoad({ filter: /@excalidraw\/excalidraw\/dist\/prod\/.*\.js$/ }, ({ path }) => {
  let js = readFileSync(path, 'utf8');
  const names = [...js.matchAll(/([\w$]+)="\.\/fonts\/(?:Xiaolai|Liberation)\//g)].map((m) => m[1]);
  if (names.length) {
    const entry = new RegExp(`\\{uri:(?:${names.map((n) => n.replace(/\$/g, '\\$')).join('|')})(?:,descriptors:\\{[^}]*\\})?\\},?`, 'g');
    js = js.replace(entry, () => { removed++; return ''; });
  }
  js = js.replace(/return ([\w$]+)\.push\(new URL\([\w$]+,\s*[\w$]+\.ASSETS_FALLBACK_URL\)\),\s*\1/g, (_, list) => { removed += 1000; return `return ${list}`; });
  // Excalidraw's settings for its own online service. This page never uses that service.
  js = js.replace(/VITE_APP_FIREBASE_CONFIG:'[^']*'/g, "VITE_APP_FIREBASE_CONFIG:'{}'");
  return { contents: js, loader: 'js' };
}) };
const { metafile } = await build({
  metafile: true,
  plugins: [localFonts],
  entryPoints: ['web/src/main.jsx'], outdir: 'plugin/web/dist', bundle: true, splitting: true, format: 'esm', minify: true,
  jsx: 'automatic', conditions: ['production'], define: { 'process.env.NODE_ENV': '"production"', 'process.env.IS_PREACT': '"false"' },
  loader: { '.woff2': 'file' }, legalComments: 'linked', logLevel: 'info',
});
if (removed < 1001) throw new Error('Excalidraw changed how it lists fonts. Check localFonts in web/build.mjs.');
cpSync('web/src/assets.js', 'plugin/web/dist/assets.js');
cpSync('node_modules/@excalidraw/excalidraw/dist/prod/fonts', 'plugin/web/dist/fonts', { recursive: true, filter: (f) => !/Xiaolai|Liberation/.test(f) });

// Everything in the bundle is someone's work. Keep each licence beside it.
const packages = new Set(Object.values(metafile.outputs).flatMap((o) => Object.keys(o.inputs)).map((f) => f.match(/^.*node_modules\/(?:@[^/]+\/)?[^/]+(?=\/)/)?.[0]).filter(Boolean));
const kept = (f) => readFileSync(`web/licenses/${f}`, 'utf8').trim();
const notices = [...packages].sort().map((dir) => {
  const { name, version, license, licenses, author, repository } = JSON.parse(readFileSync(`${dir}/package.json`, 'utf8'));
  const files = readdirSync(dir).filter((f) => /^(licen[sc]e|copying|notice)/i.test(f));
  const text = files.length ? files.map((f) => readFileSync(`${dir}/${f}`, 'utf8').trim()).join('\n\n')
    : name.startsWith('@radix-ui/') ? kept('radix-ui.txt') : name === '@excalidraw/excalidraw' ? kept('excalidraw.txt')
    : `Licence: ${license || JSON.stringify(licenses)}\nAuthor: ${author?.name || author || 'see the project'}\nProject: ${repository?.url || repository || name}`;
  return `${name} ${version}\n\n${text}`;
});
const fonts = readdirSync('web/licenses').filter((f) => f.startsWith('font-')).map((f) => `Font: ${f.slice(5, -4)}\n\n${kept(f)}`);
fonts.push('Font: Excalifont\n\nCopyright (c) 2024 by Excalidraw. It is part of the @excalidraw/excalidraw package.');
writeFileSync('plugin/web/dist/THIRD_PARTY_LICENSES.txt', ['The files in this folder include the work below.', ...notices, ...fonts].join(`\n\n${'-'.repeat(72)}\n\n`) + '\n');
