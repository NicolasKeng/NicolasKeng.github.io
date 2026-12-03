import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const BASIC_START = 0x4e00;
const BASIC_END = 0x9fff;
const EXT_A_START = 0x3400;
const EXT_A_END = 0x4dbf;
const EXT_B_START = 0x20000;
const EXT_B_END = 0x2a6df;

const options = new Map();
for (let index = 2; index < process.argv.length; index += 2) {
  options.set(process.argv[index], process.argv[index + 1]);
}

const input = options.get("--input");
const output = resolve(options.get("--output") || "assets/data/hanzi-basic");
const version = options.get("--version") || "18.0.0";
const rangeName = options.get("--range") || "basic";
const tghListsPath = resolve(options.get("--tgh-lists") || "assets/data/hanzi-basic/tgh-2013.json");

if (!input) {
  throw new Error("Usage: node tools/build-hanzi-basic-db.mjs --input <Unihan extracted folder> [--output <folder>] [--version <Unicode version>]");
}

const selectedRange = rangeName === "exta"
  ? [EXT_A_START, EXT_A_END, "CJK Ext A"]
  : [BASIC_START, BASIC_END, "CJK Basic"];
const [RANGE_START, RANGE_END, RANGE_CATEGORY] = selectedRange;

function isBasic(point) {
  return point >= BASIC_START && point <= BASIC_END;
}

function isSelected(point) {
  return point >= RANGE_START && point <= RANGE_END;
}

function isSupportedVariant(point) {
  return (point >= BASIC_START && point <= BASIC_END)
    || (point >= EXT_A_START && point <= EXT_A_END)
    || (point >= EXT_B_START && point <= EXT_B_END);
}

function codepoint(character) {
  return `U+${character.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}`;
}

function recordFor(records, character) {
  if (!records.has(character)) records.set(character, {});
  return records.get(character);
}

function parseFile(fileName, handler) {
  const lines = readFileSync(resolve(input, fileName), "utf8").split(/\r?\n/);
  for (const line of lines) {
    if (!line || line.startsWith("#")) continue;
    const [rawCodepoint, field, value = ""] = line.split("\t");
    const match = rawCodepoint?.match(/^U\+([0-9A-F]+)$/);
    if (!match) continue;
    const point = Number.parseInt(match[1], 16);
    if (!isSelected(point)) continue;
    handler(String.fromCodePoint(point), field, value);
  }
}

function variantRelation(field) {
  if (field === "kSimplifiedVariant") return "简化字";
  if (field === "kTraditionalVariant") return "繁体字";
  if (field === "kCompatibilityVariant") return "兼容字形";
  return "异体";
}

const records = new Map();
const variantStubs = new Map();
for (let point = RANGE_START; point <= RANGE_END; point += 1) {
  records.set(String.fromCodePoint(point), {});
}

parseFile("Unihan_Readings.txt", (character, field, value) => {
  const record = recordFor(records, character);
  if (field === "kMandarin") record.mandarin = value;
  if (field === "kFanqie") record.fanqie = value;
  if (field === "kTang") record.ancient = value;
  if (field === "kDefinition") record.definition = value;
});

parseFile("Unihan_IRGSources.txt", (character, field, value) => {
  const record = recordFor(records, character);
  if (field === "kRSUnicode") record.radicalStroke = value;
  if (field === "kTotalStrokes") record.totalStrokes = Number(value);
});

parseFile("Unihan_OtherMappings.txt", (character, field, value) => {
  if (field !== "kTGH") return;
  const record = recordFor(records, character);
  const match = value.match(/2013:(\d+)/);
  if (match) record.tgh = Number(match[1]);
});

parseFile("Unihan_DictionaryIndices.txt", (character, field, value) => {
  if (field === "kKangXi") recordFor(records, character).kangxiIndex = value;
});

parseFile("Unihan_Variants.txt", (character, field, value) => {
  const record = recordFor(records, character);
  const related = new Map((record.variants || []).map(({ character: target, relation }) => [target, relation]));
  for (const match of value.matchAll(/U\+([0-9A-F]+)/g)) {
    const point = Number.parseInt(match[1], 16);
    if (!isSupportedVariant(point) || point === character.codePointAt(0)) continue;
    const target = String.fromCodePoint(point);
    if (!related.has(target)) related.set(target, variantRelation(field));
    if (!isBasic(point)) {
      variantStubs.set(target, {
        codepoint: codepoint(target),
        category: point <= EXT_A_END ? "CJK Ext A" : "CJK Ext B",
      });
    }
  }
  if (related.size) {
    record.variants = Array.from(related, ([target, relation]) => ({ character: target, relation }));
  }
});

function levelOf(tgh) {
  if (!tgh) return "纲外";
  if (tgh <= 3500) return "一级字";
  if (tgh <= 6500) return "二级字";
  return "三级字";
}

function compactRecord(record) {
  return Object.fromEntries(Object.entries(record).filter(([, value]) => value !== undefined && value !== "" && value !== null));
}

function loadStandardPools() {
  if (!existsSync(tghListsPath)) return null;

  const data = JSON.parse(readFileSync(tghListsPath, "utf8"));
  const expected = { level1: 3500, level2: 3000, level3: 1605 };
  const seen = new Set();

  for (const [level, count] of Object.entries(expected)) {
    const characters = Array.from(data.pools?.[level] || "");
    if (characters.length !== count) throw new Error(`${level} should contain ${count} characters.`);
    for (const character of characters) {
      if (seen.has(character)) throw new Error(`${character} appears more than once in the standard table.`);
      seen.add(character);
    }
  }

  if (seen.size !== 8105) throw new Error("The standard table should contain 8105 distinct characters.");
  return data.pools;
}

const standardPools = loadStandardPools();
if (standardPools) {
  let index = 1;
  for (const level of ["level1", "level2", "level3"]) {
    for (const character of Array.from(standardPools[level])) {
      if (records.has(character)) recordFor(records, character).tgh = index;
      index += 1;
    }
  }
}

const pools = {
  basic: "",
  exta: "",
  level1: "",
  level2: "",
  level3: "",
  "8105": "",
};

const chunks = new Map();
for (const [character, record] of records) {
  const point = character.codePointAt(0);
  const key = (point >> 8).toString(16).padStart(2, "0");
  if (!chunks.has(key)) chunks.set(key, {});
  chunks.get(key)[character] = compactRecord(record);

  pools[rangeName] += character;
  if (record.tgh) {
    pools["8105"] += character;
    if (record.tgh <= 3500) pools.level1 += character;
    else if (record.tgh <= 6500) pools.level2 += character;
    else pools.level3 += character;
  }
}

if (standardPools && rangeName === "basic") {
  pools.level1 = standardPools.level1;
  pools.level2 = standardPools.level2;
  pools.level3 = standardPools.level3;
  pools["8105"] = standardPools["8105"];
}

mkdirSync(output, { recursive: true });
const chunkFiles = [];
for (const [key, entries] of chunks) {
  const start = Number.parseInt(key, 16) << 8;
  const fileName = `${key}.json`;
  chunkFiles.push(fileName);
  writeFileSync(resolve(output, fileName), `${JSON.stringify({
    version,
    range: [codepoint(String.fromCodePoint(start)), codepoint(String.fromCodePoint(start + 0xff))],
    entries,
  })}\n`, "utf8");
}

writeFileSync(resolve(output, "manifest.json"), `${JSON.stringify({
  version,
  source: "Unicode Unihan",
  sourceUrl: `https://www.unicode.org/Public/${version}/ucd/Unihan.zip`,
  standardTable: standardPools ? {
    name: "通用规范汉字表（2013）",
    counts: { level1: 3500, level2: 3000, level3: 1605, total: 8105 },
    sourceUrl: "https://www.moe.gov.cn/jyb_xwfb/s5147/201308/t20130828_156388.html",
  } : null,
  coverage: {
    range: [codepoint(String.fromCodePoint(RANGE_START)), codepoint(String.fromCodePoint(RANGE_END))],
    count: RANGE_END - RANGE_START + 1,
    category: RANGE_CATEGORY,
  },
  pools,
  chunks: chunkFiles.sort(),
})}\n`, "utf8");

writeFileSync(resolve(output, "variant-stubs.json"), `${JSON.stringify({
  version,
  entries: Object.fromEntries(Array.from(variantStubs).sort(([left], [right]) => left.codePointAt(0) - right.codePointAt(0))),
})}\n`, "utf8");

console.log(JSON.stringify({
  output,
  count: records.size,
  poolSizes: Object.fromEntries(Object.entries(pools).map(([name, pool]) => [name, Array.from(pool).length])),
  chunks: chunkFiles.length,
  variantStubs: variantStubs.size,
}, null, 2));
