import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const directory = resolve(import.meta.dirname, "data");
const references = JSON.parse(readFileSync(resolve(directory, "zdic-kangxi-references.json"), "utf8"));
const pool = new Set(Array.from(JSON.parse(readFileSync(resolve(import.meta.dirname, "../assets/data/hanzi-basic/manifest.json"), "utf8")).pools["8105"]));
const output = resolve(directory, "zdic-verified-variants.json");
const results = (() => { try { return JSON.parse(readFileSync(output, "utf8")); } catch { return {}; } })();
const pending = Object.entries(references).filter(([character, item]) => pool.has(character) && item.referent && !Object.hasOwn(results, character));

async function inspect([character, item]) {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const response = await fetch(item.url, { signal: AbortSignal.timeout(15000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const html = await response.text();
      const marker = '<h3 class="dict-sub-title">异体字</h3>';
      const start = html.indexOf(marker);
      const end = start < 0 ? -1 : html.indexOf('class="char-card__info-extra"', start);
      const gallery = start < 0 ? "" : html.slice(start, end > start ? end : start + 5000);
      results[character] = {
        referent: item.referent,
        listedAsVariant: gallery.includes(`title="${item.referent}"`),
        galleryFound: Boolean(gallery),
        url: item.url,
      };
      return;
    } catch (error) {
      if (attempt === 2) results[character] = { referent: item.referent, error: String(error), url: item.url };
    }
  }
}

let checked = 0;
for (let index = 0; index < pending.length; index += 4) {
  await Promise.all(pending.slice(index, index + 4).map(inspect));
  checked += Math.min(4, pending.length - index);
  if (checked % 20 === 0) {
    console.log(`Checked ${checked} of ${pending.length}`);
    writeFileSync(output, JSON.stringify(results, null, 2) + "\n", "utf8");
  }
}
writeFileSync(output, JSON.stringify(results, null, 2) + "\n", "utf8");
console.log(JSON.stringify({ candidates: pending.length, variants: Object.values(results).filter(item => item.listedAsVariant).length, errors: Object.values(results).filter(item => item.error).length }));
