import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "../assets/data");
const ranges = [
  ["basic", 0x4e00, 0x9fff],
  ["exta", 0x3400, 0x4dbf],
];

function readChunks(folder) {
  const manifest = JSON.parse(readFileSync(resolve(root, folder, "manifest.json"), "utf8"));
  const entries = {};
  for (const chunk of manifest.chunks) {
    const contents = JSON.parse(readFileSync(resolve(root, folder, chunk), "utf8"));
    Object.assign(entries, contents.entries);
  }
  return { manifest, entries };
}

let errors = 0;
for (const [range, start, end] of ranges) {
  const base = readChunks(`hanzi-${range}`);
  const classical = readChunks(`hanzi-${range}-classical`);
  const expected = end - start + 1;
  const report = { range, expected, entries: 0, kangxi: 0, shuowen: 0, definitions: 0, corrupt: 0 };
  const pool = Array.from(base.manifest.pools?.[range] || "");
  if (pool.length !== expected || new Set(pool).size !== expected) {
    console.error(`${range} random pool is incomplete or contains duplicates`);
    errors += 1;
  }
  for (let point = start; point <= end; point += 1) {
    const char = String.fromCodePoint(point);
    const record = base.entries[char];
    const text = classical.entries[char];
    if (!record || !text) {
      console.error(`Missing ${range} record: U+${point.toString(16).toUpperCase()}`);
      errors += 1;
      continue;
    }
    report.entries += 1;
    if (record.definition) report.definitions += 1;
    if (text.kangxiLines?.length) report.kangxi += 1;
    if (text.shuowen) report.shuowen += 1;
    if (pool[point - start] !== char) errors += 1;
    if (!text.kangxiLines?.length && !text.kangxiStatus) errors += 1;
    if (!text.shuowen && !text.shuowenStatus) errors += 1;
    if (text.kangxiLines?.[0]?.includes("页码与位置定位")) {
      console.error(`Unverified page/position match: U+${point.toString(16).toUpperCase()}`);
      errors += 1;
    }
    const classicalText = [text.shuowen || "", ...(text.kangxiLines || [])].join(" ");
    if (/[?□\ufffd]/u.test(classicalText) || classicalText.includes("<PUA>")) {
      report.corrupt += 1;
      errors += 1;
      console.error(`Corrupt classical text: U+${point.toString(16).toUpperCase()}`);
    }
  }
  if (Object.keys(base.entries).length !== expected || Object.keys(classical.entries).length !== expected) errors += 1;
  if (classical.manifest.coverage.kangxi !== report.kangxi || classical.manifest.coverage.shuowen !== report.shuowen) errors += 1;
  if (range === "basic") {
    const sizes = { level1: 3500, level2: 3000, level3: 1605, "8105": 8105 };
    for (const [set, size] of Object.entries(sizes)) {
      const items = Array.from(base.manifest.pools?.[set] || "");
      if (items.length !== size || new Set(items).size !== size) {
        console.error(`Invalid ${set} random pool`);
        errors += 1;
      }
    }
  }
  console.log(JSON.stringify(report));
}
if (errors) {
  console.error(`${errors} coverage errors`);
  process.exitCode = 1;
}
