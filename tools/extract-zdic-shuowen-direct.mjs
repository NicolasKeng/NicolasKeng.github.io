import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const data = resolve(import.meta.dirname, "../assets/data");
const manifest = JSON.parse(readFileSync(resolve(data, "hanzi-basic/manifest.json"), "utf8"));
const output = resolve(import.meta.dirname, "data/zdic-shuowen-direct.json");
const results = (() => { try { return JSON.parse(readFileSync(output, "utf8")); } catch { return {}; } })();
const extaStandard = process.argv.includes("--exta-standard");
const level = extaStandard ? "extaStandard" : process.argv.includes("--level2") ? "level2" : process.argv.includes("--level3") ? "level3" : "level1";
const recheckDirect = process.argv.includes("--recheck-direct");
const recheckReferences = process.argv.includes("--recheck-references");
const pool = Array.from(manifest.pools[extaStandard ? "8105" : level]);
const chars = pool.filter((character) => {
  const point = character.codePointAt(0);
  if (extaStandard ? point < 0x3400 || point > 0x4dbf : point < 0x4e00 || point > 0x9fff) return false;
  const key = (point >> 8).toString(16);
  const classical = JSON.parse(readFileSync(resolve(data, `hanzi-${extaStandard ? "exta" : "basic"}-classical/${key}.json`), "utf8")).entries[character];
  return !classical?.shuowen && (!Object.hasOwn(results, character) || (recheckDirect && results[character].direct) || (recheckReferences && !Object.hasOwn(results[character], "referent")));
});

function decodeHtml(value) {
  return value.replace(/&#(?:x([0-9a-f]+)|(\d+));|&(amp|lt|gt|quot|nbsp);/gi, (_, hex, decimal, named) => {
    if (hex || decimal) return String.fromCodePoint(Number.parseInt(hex || decimal, hex ? 16 : 10));
    return { amp: "&", lt: "<", gt: ">", quot: '"', nbsp: " " }[named.toLowerCase()];
  });
}

async function inspect(character) {
  const url = `https://zdic.net/hans/${encodeURIComponent(character)}`;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(15000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const html = await response.text();
      const section = html.match(/<section\b[^>]*id="swjz"[\s\S]*?<\/section>/i)?.[0] || "";
      const referent = decodeHtml(section.match(/说文解字未收录「[^」]+」字头，请参考「<a href="\/hans\/([^"/]+)"/i)?.[1] || "");
      const headword = decodeHtml(section.match(/<span class="dict-section__char">([^<]+)<\/span>/i)?.[1] || "");
      const original = section.match(/<div class="dict-ancient"><h3[^>]*>([\s\S]*?)<\/h3>([\s\S]*?)<p>([\s\S]*?)<\/p>/i);
      const heading = decodeHtml(original?.[1]?.replace(/<[^>]+>/g, "") || "");
      const glyph = decodeHtml(original?.[2]?.match(/<img\b[^>]*\balt="([^"]+)"/i)?.[1] || "");
      const raw = original?.[3] || "";
      const text = decodeHtml(raw.replace(/<[^>]+>/g, "")).replace(/\s+/g, " ").trim();
      const direct = headword === character && glyph === character && heading.startsWith("说文解字·") && !raw.includes("<img") && Boolean(text) && !/[?□\ufffd]/u.test(text) && !text.includes("<PUA>");
      results[character] = { direct, headword, referent: referent ? decodeURIComponent(referent) : "", glyph, heading, text: direct ? text : "", url };
      return;
    } catch (error) {
      if (attempt === 2) results[character] = { error: String(error), url };
    }
  }
}

let checked = 0;
for (let index = 0; index < chars.length; index += 4) {
  await Promise.all(chars.slice(index, index + 4).map(inspect));
  checked += Math.min(4, chars.length - index);
  if (checked % 20 === 0) {
    console.log(`Checked ${checked} of ${chars.length}`);
    writeFileSync(output, JSON.stringify(results, null, 2) + "\n", "utf8");
  }
}
writeFileSync(output, JSON.stringify(results, null, 2) + "\n", "utf8");
const inLevel = (character) => pool.includes(character) && (!extaStandard || (character.codePointAt(0) >= 0x3400 && character.codePointAt(0) <= 0x4dbf));
console.log(JSON.stringify({ level, candidates: chars.length, direct: Object.entries(results).filter(([character, item]) => inLevel(character) && item.direct).length, errors: Object.entries(results).filter(([character, item]) => inLevel(character) && item.error).length }));
