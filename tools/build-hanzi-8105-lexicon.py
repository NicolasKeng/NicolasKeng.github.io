"""Build lazy-loaded detailed entries for the 2013 General Standard Character Table."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tgh", required=True, type=Path)
    parser.add_argument("--hanzidict", required=True, type=Path)
    parser.add_argument("--dictionary-db", required=True, type=Path)
    parser.add_argument("--kangxi-mcp", type=Path)
    parser.add_argument("--shuowen-json", type=Path)
    parser.add_argument("--aliases", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--opencc-path", type=Path)
    return parser.parse_args()


def text(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def missing_source_text(value: str) -> bool:
    value = text(value)
    return (
        not value
        or bool(re.fullmatch(r"【(?:康熙字典|说文解字)】中没有查到汉字[（(].+[）)]", value))
        or (len(value) <= 12 and any(marker in value for marker in ("没有查到", "暂无", "未收录", "未查到")))
    )


def usable_source_text(value: str) -> bool:
    value = text(value)
    return not missing_source_text(value) and "?" not in value and "□" not in value and "\ufffd" not in value and "<PUA>" not in value


def simplified_text(converter, value: str) -> str:
    return converter.convert(value).replace("𠀤", "并").replace("𡘋", "并")


def kangxi_lines(value: str) -> list[str]:
    value = text(value)
    if not usable_source_text(value):
        return ["该字在当前本地来源中未见《康熙字典》正文。"]
    parts = [part.strip() for part in re.split(r"(?=【)|\s{2,}", value) if part.strip()]
    return parts or [value]


# 重庆市民政局记载㽏井沟在忠县：
# https://mzj.cq.gov.cn/sy_218/bmdt/mzyw/202409/t20240930_13676869.html
VERIFIED_DEFINITION_CORRECTIONS = {
    "㽏": ["地名用字。㽏井沟，在重庆市忠县。"],
    # Drop two damaged example sentences in the imported detailed layer.
    "弶": ["捕捉鸟雀、老鼠等的木制捕具。", "用弶捕捉。"],
}


def main() -> None:
    args = parse_args()
    if args.opencc_path:
        import sys
        sys.path.insert(0, str(args.opencc_path))
    from opencc import OpenCC

    converter = OpenCC("t2s")
    tgh = json.loads(args.tgh.read_text(encoding="utf-8"))
    characters = list(tgh["pools"]["8105"])
    hanzidict = json.loads(args.hanzidict.read_text(encoding="utf-8"))
    hanzi_entries = {entry["char"]: entry for entry in hanzidict["characters"]}

    connection = sqlite3.connect(args.dictionary_db)
    rows = {
        row[0]: {"pinyin": row[1], "kangxi": row[2], "shuowen": row[3]}
        for row in connection.execute("select zi, pinyin, kxzdjs, swjzxj from httpcn_zi")
    }
    connection.close()

    kangxi_mcp: dict[str, str] = {}
    if args.kangxi_mcp:
        with gzip.open(args.kangxi_mcp, "rt", encoding="utf-8") as handle:
            kangxi_mcp = json.load(handle)

    shuowen_supplement: dict[str, str] = {}
    if args.shuowen_json:
        for item in json.loads(args.shuowen_json.read_text(encoding="utf-8")):
            character = text(item.get("char"))
            content = text(item.get("content"))
            if not character or not content:
                continue
            shuowen_supplement.setdefault(character, content)
            converted_character = converter.convert(character)
            if len(converted_character) == 1:
                shuowen_supplement.setdefault(converted_character, content)

    aliases: dict[str, list[str]] = defaultdict(list)
    if args.aliases:
        with args.aliases.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("alias") and row.get("base_char"):
                    aliases[row["base_char"]].append(row["alias"])

    records: dict[str, dict] = {}
    coverage = {"hanzidict": 0, "kangxiPrimary": 0, "kangxiSupplement": 0, "kangxiAlias": 0, "kangxi": 0, "shuowenPrimary": 0, "shuowenSupplement": 0, "shuowenAlias": 0, "shuowen": 0}
    for character in characters:
        hanzidict_entry = hanzi_entries.get(character)
        readings = hanzidict_entry.get("readings", []) if hanzidict_entry else []
        pinyin = "，".join(dict.fromkeys(text(reading.get("pinyin")) for reading in readings if text(reading.get("pinyin"))))
        definitions = []
        for reading in readings:
            for sense in reading.get("senses", []):
                value = text(sense.get("content"))
                if value and value not in definitions:
                    definitions.append(value)

        if hanzidict_entry:
            coverage["hanzidict"] += 1
        source_row = rows.get(character, {})
        source_pinyin = text(source_row.get("pinyin"))
        if not pinyin and source_pinyin:
            pinyin = converter.convert(source_pinyin)

        # The MCP transcription retains extension characters that were lost as
        # question marks in the older SQLite export, so prefer it whenever it
        # is complete.
        raw_kangxi = text(kangxi_mcp.get(character))
        if not usable_source_text(raw_kangxi):
            raw_kangxi = text(source_row.get("kangxi"))
        raw_shuowen = text(source_row.get("shuowen"))
        has_kangxi = usable_source_text(raw_kangxi)
        kangxi_via_alias = False
        if has_kangxi:
            coverage["kangxiPrimary"] += 1
        elif character in kangxi_mcp and usable_source_text(text(kangxi_mcp[character])):
            raw_kangxi = text(kangxi_mcp[character])
            has_kangxi = True
            coverage["kangxiSupplement"] += 1
        else:
            for alias in aliases[character]:
                candidate = text(rows.get(alias, {}).get("kangxi"))
                if not usable_source_text(candidate):
                    candidate = text(kangxi_mcp.get(alias))
                if usable_source_text(candidate):
                    raw_kangxi = candidate
                    has_kangxi = True
                    kangxi_via_alias = True
                    coverage["kangxiAlias"] += 1
                    break
        has_shuowen = usable_source_text(raw_shuowen)
        shuowen_via_alias = False
        if has_shuowen:
            coverage["shuowenPrimary"] += 1
        elif usable_source_text(shuowen_supplement.get(character, "")):
            raw_shuowen = shuowen_supplement[character]
            has_shuowen = True
            coverage["shuowenSupplement"] += 1
        else:
            for alias in aliases[character]:
                candidate = text(rows.get(alias, {}).get("shuowen"))
                if not usable_source_text(candidate):
                    candidate = text(shuowen_supplement.get(alias))
                if usable_source_text(candidate):
                    raw_shuowen = candidate
                    has_shuowen = True
                    shuowen_via_alias = True
                    coverage["shuowenAlias"] += 1
                    break
        if has_kangxi:
            coverage["kangxi"] += 1
        if has_shuowen:
            coverage["shuowen"] += 1

        if character in VERIFIED_DEFINITION_CORRECTIONS:
            definitions = VERIFIED_DEFINITION_CORRECTIONS[character]

        records[character] = {
            "mandarin": pinyin or "—",
            "definitions": definitions or ["当前详细释义待补。"],
            "kangxiLines": (["本条借相关字形的《康熙》条文补入。"] if kangxi_via_alias else []) + [simplified_text(converter, line) for line in kangxi_lines(raw_kangxi)],
            "shuowen": ("本条借相关字形的《说文解字》条文补入。" if shuowen_via_alias else "") + (simplified_text(converter, raw_shuowen) if has_shuowen else "该字在当前本地来源中未见《说文解字》正文。"),
            "coverage": {"hanzidict": bool(hanzidict_entry), "kangxi": has_kangxi, "shuowen": has_shuowen},
        }

    chunks: dict[str, dict[str, dict]] = defaultdict(dict)
    for character, record in records.items():
        key = format(ord(character) >> 8, "x")
        chunks[key][character] = record

    args.output.mkdir(parents=True, exist_ok=True)
    files = []
    for key, entries in sorted(chunks.items()):
        name = f"{key}.json"
        files.append(name)
        (args.output / name).write_text(json.dumps({"entries": entries}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    manifest = {
        "version": "2026-11-11",
        "coverage": {"total": len(characters), **coverage},
        "sources": {
            "definitions": "HanziDict General Standard Chinese Character Dataset, MIT / CC0 data layers",
            "classical": "Sogrey/Chinese-dictionary, MIT; source text requires individual verification",
        },
        "chunks": files,
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps(manifest["coverage"], ensure_ascii=False))


if __name__ == "__main__":
    main()
