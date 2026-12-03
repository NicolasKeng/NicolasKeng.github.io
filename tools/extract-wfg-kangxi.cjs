/*
 * Export CJK Basic entries from WFG's CC BY-SA 3.0 Kangxi MDX edition.
 *
 * Usage:
 *   node tools/extract-wfg-kangxi.cjs <input.mdx> <output.json>
 *
 * The checked-out MDX reader is a build-only dependency under reference-data.
 */

const { writeFileSync } = require("fs");
const Module = require("module");

const [,, sourcePath, outputPath, scope = "basic"] = process.argv;
if (!sourcePath || !outputPath) {
  throw new Error("Usage: node tools/extract-wfg-kangxi.cjs <input.mdx> <output.json>");
}

class Bluebird extends Promise {
  spread(callback) { return this.then((values) => callback(...values)); }
  delay(milliseconds) {
    return this.then((value) => new Bluebird((resolve) => setTimeout(() => resolve(value), milliseconds)));
  }
  static settle(values) {
    return Bluebird.all(values.map((value) => Bluebird.resolve(value).then(
      (result) => ({ isResolved: () => true, value: () => result, reason: () => undefined }),
      (error) => ({ isResolved: () => false, value: () => undefined, reason: () => error }),
    )));
  }
}

function BufferDataView(value) {
  if (Buffer.isBuffer(value)) return new DataView(value.buffer, value.byteOffset, value.byteLength);
  return new DataView(value);
}

class HeaderParser {
  parseFromString(xml) {
    const match = xml.match(/<(Dictionary|Library_Data)\b([\s\S]*?)(?:\/>|>)/i);
    const attributes = [];
    if (match) {
      const expression = /([\w.-]+)\s*=\s*(["'])([\s\S]*?)\2/g;
      let item;
      while ((item = expression.exec(match[2]))) attributes.push({ nodeName: item[1], nodeValue: item[3] });
    }
    const element = match ? { attributes } : null;
    return { getElementsByTagName: (name) => element && name.toLowerCase() === match[1].toLowerCase() ? [element] : [] };
  }
}

const originalLoad = Module._load;
Module._load = function loadMdictDependency(request, parent, isMain) {
  if (request === "bluebird") return Bluebird;
  if (request === "buffer-dataview") return BufferDataView;
  if (request === "text-encoding") return { TextDecoder: global.TextDecoder };
  if (request === "xmldom") return { DOMParser: HeaderParser };
  return originalLoad.apply(this, arguments);
};

const mdict = require("../../reference-data/mdict-node-source");
const isSupportedHan = (character) => {
  if (Array.from(character).length !== 1) return false;
  const point = character.codePointAt(0);
  return (point >= 0x3400 && point <= 0x4dbf)
    || (point >= 0x4e00 && point <= 0x9fff)
    || (point >= 0x20000 && point <= 0x2a6df);
};

const isBasic = (character) => character.codePointAt(0) >= 0x4e00 && character.codePointAt(0) <= 0x9fff;

function extractPlainText(raw) {
  const paragraphs = [];
  // 13/14 are text styles, but the same numbers also occur in metadata.  A
  // text block always starts after the content divider (42) or the previous
  // paragraph terminator (2).
  for (const match of raw.matchAll(/`(?:42|2)``(?:13|14)`([\s\S]*?)`2`/g)) {
    const paragraph = match[1]
      .replace(/`30`[^`]*`31`([^`]*)`1`/g, "$1")
      .replace(/`\d+`/g, "")
      .replace(/^\uFEFF/, "")
      .trim();
    if (paragraph) paragraphs.push(paragraph);
  }
  return paragraphs;
}

async function main() {
  const dictionary = await mdict.dictionary(sourcePath);
  const headwords = await dictionary.search({ phrase: "*", max: 50000 });
  const predicate = scope === "all" ? isSupportedHan : (character) => isSupportedHan(character) && isBasic(character);
  const characters = [...new Set(headwords.map(String).filter(predicate))];
  const entries = {};
  const locations = {};
  let cursor = 0;
  const workers = Array.from({ length: 24 }, async () => {
    while (cursor < characters.length) {
      const character = characters[cursor++];
      const raw = String(await dictionary.lookup(character));
      const paragraphs = extractPlainText(raw);
      if (paragraphs.length) entries[character] = paragraphs;
      const location = raw.match(/`64`(\d+)`65`(\d+)/);
      if (location) locations[character] = { page: Number(location[1]), position: Number(location[2]) };
    }
  });
  await Promise.all(workers);
  writeFileSync(outputPath, `${JSON.stringify({ source: "WFG Kangxi Dictionary", license: "CC BY-SA 3.0", entries, locations }, null, 0)}\n`, "utf8");
  console.log(JSON.stringify({ headwords: headwords.length, scope, headwordsInScope: characters.length, extracted: Object.keys(entries).length }));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
