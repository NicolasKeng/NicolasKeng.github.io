import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "../assets/data");
function readSet(name) {
  const folder = resolve(root, name);
  const manifest = JSON.parse(readFileSync(resolve(folder, "manifest.json"), "utf8"));
  const entries = {};
  for (const file of manifest.chunks) {
    const chunk = JSON.parse(readFileSync(resolve(folder, file), "utf8"));
    for (const [character, record] of Object.entries(chunk.entries)) {
      const expectedFile = `${(character.codePointAt(0) >> 8).toString(16)}.json`;
      if (file !== expectedFile || Object.hasOwn(entries, character)) throw new Error(`${name}: misplaced or repeated ${character}`);
      entries[character] = record;
    }
  }
  return { manifest, entries };
}
const basic = readSet("hanzi-basic");
const exta = readSet("hanzi-exta");
const basicClassical = readSet("hanzi-basic-classical");
const extaClassical = readSet("hanzi-exta-classical");
const lexicon = readSet("hanzi-8105");
const sample = JSON.parse(readFileSync(resolve(root, "hanzi-random-sample.json"), "utf8")).entries;
const allPool = Array.from(basic.manifest.pools["8105"]);
if (allPool.length !== 8105 || new Set(allPool).size !== 8105) throw new Error("8105 pool has missing or repeated characters");
const report = { total: 0, basic: 0, exta: 0, outside: 0, missingLexicon: 0, missingMandarin: 0, missingDefinition: 0, missingKangxi: 0, missingShuowen: 0, corruptVisible: 0, samples: 0, missingDefinitionChars: [], corruptVisibleChars: [], missingKangxiByRange: { basic: 0, exta: 0, outside: 0 }, missingShuowenByRange: { basic: 0, exta: 0, outside: 0 }, missingKangxiSamples: [], missingShuowenSamples: [], byLevel: {} };
const checked = new Set();
for (const [level, size] of [["level1", 3500], ["level2", 3000], ["level3", 1605]]) {
  const chars = Array.from(basic.manifest.pools[level]);
  if (chars.length !== size) throw new Error(`${level}: wrong pool size`);
  const levelReport = { size, missingDefinition: 0, missingKangxi: 0, missingShuowen: 0 };
  for (const [position, char] of chars.entries()) {
    if (checked.has(char)) throw new Error(`${char}: repeated across levels`);
    checked.add(char);
    report.total += 1;
    const expectedTgh = level === "level1" ? position + 1 : level === "level2" ? 3500 + position + 1 : 6500 + position + 1;
    const code = char.codePointAt(0);
    const range = code >= 0x4e00 && code <= 0x9fff ? "basic" : code >= 0x3400 && code <= 0x4dbf ? "exta" : "outside";
    const base = code >= 0x4e00 && code <= 0x9fff ? basic.entries[char] : code >= 0x3400 && code <= 0x4dbf ? exta.entries[char] : null;
    const classical = code >= 0x4e00 && code <= 0x9fff ? basicClassical.entries[char] : code >= 0x3400 && code <= 0x4dbf ? extaClassical.entries[char] : null;
    if (base) {
      report[code >= 0x4e00 ? "basic" : "exta"] += 1;
      if (base.tgh !== expectedTgh) throw new Error(`${char}: TGH index ${base.tgh} != ${expectedTgh}`);
    } else report.outside += 1;
    const shownSample = ["障", "嗽", "嗍"].includes(char) ? null : sample[char];
    if (shownSample) report.samples += 1;
    const detail = lexicon.entries[char];
    if (!detail) { report.missingLexicon += 1; continue; }
    if (!(detail.mandarin && detail.mandarin !== "—") && !base?.mandarin) report.missingMandarin += 1;
    const definitions = detail.definitions?.length ? detail.definitions : base?.definition ? [base.definition] : [];
    if (!definitions.length || definitions.every(value => /待补|未提供/.test(value))) {
      report.missingDefinition += 1; levelReport.missingDefinition += 1;
      report.missingDefinitionChars.push(char);
    }
    const hasKangxi = shownSample ? Boolean(shownSample.kangxi?.lines?.length)
      : classical ? Boolean(classical.kangxiLines?.length) : Boolean(detail.coverage?.kangxi);
    const hasShuowen = shownSample ? !/未收|未单收|待|暂不/.test(shownSample.shuowen?.text || "")
      : classical ? Boolean(classical.shuowen) : Boolean(detail.coverage?.shuowen);
    if (!hasKangxi) {
      report.missingKangxi += 1; levelReport.missingKangxi += 1;
      report.missingKangxiByRange[range] += 1;
      if (report.missingKangxiSamples.length < 30) report.missingKangxiSamples.push(char);
    }
    if (!hasShuowen) {
      report.missingShuowen += 1; levelReport.missingShuowen += 1;
      report.missingShuowenByRange[range] += 1;
      if (report.missingShuowenSamples.length < 30) report.missingShuowenSamples.push(char);
    }
    const visibleText = shownSample ? JSON.stringify(shownSample) : [
      ...definitions,
      classical?.shuowen || (!classical ? detail.shuowen || "" : ""),
      ...(classical?.kangxiLines || (!classical ? detail.kangxiLines || [] : [])),
    ].join(" ");
    const visibleClassical = shownSample ? JSON.stringify(shownSample.shuowen || "") + JSON.stringify(shownSample.kangxi || "") : [
      classical?.shuowen || (!classical ? detail.shuowen || "" : ""),
      ...(classical?.kangxiLines || (!classical ? detail.kangxiLines || [] : [])),
    ].join(" ");
    if (/[□\ufffd]/u.test(visibleText) || visibleText.includes("<PUA>") || visibleClassical.includes("?")) {
      report.corruptVisible += 1;
      report.corruptVisibleChars.push(char);
    }
  }
  report.byLevel[level] = levelReport;
}
if (checked.size !== allPool.length || allPool.some(char => !checked.has(char))) throw new Error("8105 pool differs from its three levels");
console.log(JSON.stringify(report, null, 2));
if (report.total !== 8105 || report.missingLexicon || report.missingMandarin || report.missingDefinition || report.corruptVisible) process.exitCode = 1;
