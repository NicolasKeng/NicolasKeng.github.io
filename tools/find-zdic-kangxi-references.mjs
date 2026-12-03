import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "../assets/data");
const output = resolve(import.meta.dirname, "data/zdic-kangxi-references.json");
const standardOnly = process.argv.includes("--standard-only");
const standardPool = standardOnly
  ? new Set(Array.from(JSON.parse(readFileSync(resolve(root, "hanzi-basic/manifest.json"), "utf8")).pools["8105"]))
  : null;
const missing = [];
for (const [name, start, end] of [["basic", 0x4e00, 0x9fff], ["exta", 0x3400, 0x4dbf]]) {
  const folder = resolve(root, `hanzi-${name}-classical`);
  const manifest = JSON.parse(readFileSync(resolve(folder, "manifest.json"), "utf8"));
  for (const file of manifest.chunks) {
    const entries = JSON.parse(readFileSync(resolve(folder, file), "utf8")).entries;
    for (const [character, record] of Object.entries(entries)) {
      const point = character.codePointAt(0);
      if (point >= start && point <= end && !record.kangxiLines?.length && (!standardPool || standardPool.has(character))) missing.push(character);
    }
  }
}

const previous = (() => {
  try { return JSON.parse(readFileSync(output, "utf8")); } catch { return {}; }
})();
const results = { ...previous };
const pending = missing.filter((character) => !Object.hasOwn(results, character) || results[character].error);
async function check(character) {
  const url = `https://www.zdic.net/hans/${encodeURIComponent(character)}`;
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(15000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const html = await response.text();
    const section = html.match(/<section\b[^>]*id="kxzd"[\s\S]*?<\/section>/i)?.[0] || "";
    const match = section.match(/康熙字典未收录「[^」]+」字头，请参考「<a href="\/hans\/([^"/]+)"/);
    let referent = match ? decodeURIComponent(match[1]) : "";
    if (referent === character || Array.from(referent).length !== 1) referent = "";
    results[character] = { referent, url, direct: Boolean(section) && !match };
  } catch (error) {
    results[character] = { error: String(error), url };
  }
}
let checked = 0;
for (let index = 0; index < pending.length; index += 4) {
  await Promise.all(pending.slice(index, index + 4).map(check));
  checked += Math.min(4, pending.length - index);
  if (checked % 20 === 0) {
    console.log(`Checked ${checked} of ${pending.length}`);
    mkdirSync(resolve(import.meta.dirname, "data"), { recursive: true });
    writeFileSync(output, JSON.stringify(results, null, 2) + "\n", "utf8");
  }
}
mkdirSync(resolve(import.meta.dirname, "data"), { recursive: true });
writeFileSync(output, JSON.stringify(results, null, 2) + "\n", "utf8");
console.log(JSON.stringify({ missing: missing.length, references: Object.values(results).filter(x => x.referent).length, direct: Object.values(results).filter(x => x.direct).length, errors: Object.values(results).filter(x => x.error).length }));
