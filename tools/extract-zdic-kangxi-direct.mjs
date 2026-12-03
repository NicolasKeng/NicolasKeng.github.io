import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const references = JSON.parse(readFileSync(resolve(import.meta.dirname, "data/zdic-kangxi-references.json"), "utf8"));
const output = resolve(import.meta.dirname, "data/zdic-kangxi-direct.json");
const entries = (() => {
  try { return JSON.parse(readFileSync(output, "utf8")); } catch { return {}; }
})();

function decodeHtml(text) {
  return text.replace(/&#(?:x([0-9a-f]+)|(\d+));|&(amp|lt|gt|quot|nbsp);/gi, (_, hex, dec, named) => {
    if (hex || dec) return String.fromCodePoint(Number.parseInt(hex || dec, hex ? 16 : 10));
    return { amp: "&", lt: "<", gt: ">", quot: '"', nbsp: " " }[named.toLowerCase()];
  });
}

for (const [character, item] of Object.entries(references)) {
  if (!item.direct || Object.hasOwn(entries, character)) continue;
  let html = "";
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const response = await fetch(item.url, { signal: AbortSignal.timeout(15000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      html = await response.text();
      break;
    } catch (error) {
      if (attempt === 2) console.error(`${character}: ${error}`);
    }
  }
  if (!html) continue;
  const section = html.match(/<section\b[^>]*id="kxzd"[\s\S]*?<\/section>/i)?.[0] || "";
  const ancient = section.match(/<div class="dict-ancient"[\s\S]*?<div class="dict-section__footer"/i)?.[0] || "";
  const lines = [...ancient.matchAll(/<p(?:\s[^>]*)?>([\s\S]*?)<\/p>/gi)].map((match) =>
    decodeHtml(match[1].replace(/<[^>]+>/g, "")).replace(/\s+/g, " ").trim()
  ).filter(Boolean);
  const corrupt = lines.some((line) => /[?□\ufffd①②③④⑤]/u.test(line) || line.includes("<PUA>"));
  entries[character] = { lines, url: item.url, corrupt };
  console.log(`${character}: ${lines.length} lines; ${corrupt ? "needs review" : "clean"}`);
  writeFileSync(output, JSON.stringify(entries, null, 2) + "\n", "utf8");
}
writeFileSync(output, JSON.stringify(entries, null, 2) + "\n", "utf8");
