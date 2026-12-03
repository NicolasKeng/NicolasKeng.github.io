import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";

const repository = "https://raw.githubusercontent.com/lqfeng/ChineseCharacters/master/";
const files = {
  level1: "通用规范汉字表(2013)一级字表(3500字).txt",
  level2: "通用规范汉字表(2013)二级字表(3000字).txt",
  level3: "通用规范汉字表(2013)三级字表(1605字).txt",
};
const expected = { level1: 3500, level2: 3000, level3: 1605 };
const output = resolve(process.argv[2] || "assets/data/hanzi-basic/tgh-2013.json");

const pools = {};
const seen = new Set();
for (const [level, name] of Object.entries(files)) {
  const response = await fetch(`${repository}${encodeURIComponent(name)}`);
  if (!response.ok) throw new Error(`Unable to download ${name}: HTTP ${response.status}`);
  const characters = Array.from((await response.text()).matchAll(/\p{Script=Han}/gu), (match) => match[0]);
  if (characters.length !== expected[level]) throw new Error(`${name} should contain ${expected[level]} characters, received ${characters.length}.`);
  for (const character of characters) {
    if (seen.has(character)) throw new Error(`${character} appears in multiple standard levels.`);
    seen.add(character);
  }
  pools[level] = characters.join("");
}

const data = {
  version: "2013",
  name: "通用规范汉字表（2013）",
  source: "教育部、国家语言文字工作委员会公布的《通用规范汉字表》",
  sourceUrl: "https://www.moe.gov.cn/jyb_xwfb/s5147/201308/t20130828_156388.html",
  acquisition: "https://github.com/lqfeng/ChineseCharacters",
  pools: { ...pools, "8105": `${pools.level1}${pools.level2}${pools.level3}` },
};

mkdirSync(dirname(output), { recursive: true });
writeFileSync(output, `${JSON.stringify(data)}\n`, "utf8");
console.log(JSON.stringify({ output, counts: Object.fromEntries(Object.entries(data.pools).map(([name, pool]) => [name, Array.from(pool).length])) }, null, 2));
