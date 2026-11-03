// Insert font, companion-ui, and bridge imports into a kernel starter's
// src/main.tsx. Fails when the anchor is missing rather than guessing.
//   node patch-main.mjs <main.tsx> [--fonts-only]
import { readFileSync, writeFileSync } from 'node:fs';

const [file, flag] = process.argv.slice(2);
if (!file) throw new Error('usage: patch-main.mjs <main.tsx> [--fonts-only]');
const source = readFileSync(file, 'utf8');

// The kernel's font stacks name 'DM Sans' and 'Fira Code' but ship no
// @font-face. @fontsource (non-variable) registers exactly those family names;
// @fontsource-variable registers "DM Sans Variable", which the stack never matches.
const fonts = [
  "import '@fontsource/dm-sans/400.css';",
  "import '@fontsource/dm-sans/500.css';",
  "import '@fontsource/dm-sans/700.css';",
  "import '@fontsource/fira-code/400.css';",
];
const companion = [
  "import '@dark-roast/companion-ui/css';",
  "import './companion-bridge.css';     // companion-ui reads --oi-* roles instead of its own palette",
  "import './companion.css';",
];

const anchor = "import 'dark-roast-theme/system/mappings/dark-roast';";
if (source.split(anchor).length !== 2) throw new Error(`${file}: expected exactly one line "${anchor}"`);
if (source.includes('@fontsource/dm-sans')) throw new Error(`${file}: already patched`);

const lines = flag === '--fonts-only' ? fonts : [...fonts, ...companion];
writeFileSync(file, source.replace(anchor, `${anchor}\n${lines.join('\n')}`));
console.log(`patched ${file}`);
