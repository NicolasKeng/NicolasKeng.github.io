"""Build a clean, lazy-loaded classical-text layer for CJK Basic characters.

Only emits source text that survives a conservative integrity check.  In
particular, legacy replacement marks such as ``?`` and U+FFFD are never
published as dictionary text.  The Kangxi MCP transcription is preferred
because it preserves extension characters that were lost in the legacy SQLite
export; the latter remains a clean-text fallback.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from pathlib import Path


BASIC_START = 0x4E00
BASIC_END = 0x9FFF
EXT_A_START = 0x3400
EXT_A_END = 0x4DBF
EXT_B_START = 0x20000
EXT_B_END = 0x2A6DF
MISSING_MARKERS = ("没有查到", "暂无", "未收录", "未查到")

# Manually verified corrections whose legacy text lost an extension character or
# omitted the page header.  Keep these as lines so the page never has to infer
# a missing glyph from a question mark.
KANGXI_LINE_CORRECTIONS = {
    "祏": [
        "【午集下】",
        "【示字部】祏；康熙笔画：10；页码：页841第04（点击查看原图）",
        "【唐韵】",
        "【集韵】",
        "【正韵】常只切",
        "【韵会】常亦切，并音石。宗庙中藏主石室也。",
        "【左传·庄十四年】命我先人，典司宗祏。",
        "【疏】虑有非常火灾，于庙之北壁内为石室，以藏木主，有事则出而祭之，既祭纳于石室。祏字从示，神之也。",
        "【说文】周礼有郊宗石室。一曰大夫以石为主。",
        "考证：〔【左传·庄十四年】命我先人，典守宗祏。〕谨照原文守改司。",
    ],
}

# Verified cross-references where the historical dictionary records the cited
# form rather than the modern Unicode form.  These are intentionally tiny and
# hand-audited; general similarity is never used as a fallback.
CLASSICAL_CROSS_REFERENCES = {
    "孓": "孒",  # 《康熙》考证：字汇作孓，非，今改正。
    "槔": "槹",  # 槹字条：《说文》作槔。
    "槜": "檇",  # 字书以檇为字头，槜为异体。
}

# Han Dian's “please refer to” relation is only a search hint: it can connect
# different characters with related sounds or senses.  These pairs were
# checked as the same written character in another form before borrowing text.
VERIFIED_ZDIC_KANGXI_REFERENCES = {
    "厾": "𧰵",
    "尚": "尙",
    "喻": "喩",
    "咚": "鼕",
    "唧": "㘉",
    "埗": "埠",
    "嵊": "𡹴",
    "巅": "巓",
    "恹": "懕",
    "烤": "燺",
    "整": "愸",
    "榉": "𣟱",
    "珏": "玨",
    "玘": "𤣱",
    "畲": "畬",
    "瞢": "𥊃",
    "砸": "㩵",
    "礅": "䃦",
    "羑": "羐",
    "簰": "𥱼",
    "籀": "籒",
    "蔻": "𦸅",
    "褂": "袿",
    "飗": "飅",
    "锏": "鐗",
    "锨": "杴",
    "腼": "靦",
    "镢": "钁",
    "录": "𢑗",
    "舱": "𤾙",
    "圮": "䤏",
    "塬": "邍",
    "煲": "缹",
    "噘": "撅",
    "犟": "勥",
    "硔": "谼",
    "蒄": "𦵤",
}

# These two pages contain an actual same-character Kangxi entry.  Other
# apparently direct pages can quote a lookalike character under a modern head.
VERIFIED_ZDIC_KANGXI_DIRECT = {"岽", "嵛"}
VERIFIED_ZDIC_SHUOWEN_DIRECT = {"尤", "戎", "汽"}

# Only use the original Shuowen headword when it names this same character;
# a Kangxi cross-reference alone does not establish a Shuowen relation.
VERIFIED_SHUOWEN_REFERENCES = {
    "于": "亏",
    "乡": "𨞰",
    "卫": "衞",
    "勾": "句",
    "厾": "𧰵",
    "边": "𨘢",
    "寻": "𢒫",
    "拒": "歫",
    "汞": "澒",
    "杉": "檆",
    "别": "𠛰",
    "呕": "歐",
    "表": "𧘝",
    "拥": "𢹬",
    "陋": "𨹟",
    "玷": "㓠",
    "鸥": "䳼",
    "界": "畍",
    "蚁": "螘",
    "恹": "懕",
    "珏": "玨",
    "籀": "籒",
    "侯": "矦",
    "蚀": "𧐂",
    "窃": "𥩓",
    "烂": "爤",
    "耘": "𦔐",
    "栗": "㮚",
    "原": "𠫐",
    "雪": "䨮",
    "崩": "𡹔",
    "甜": "甛",
    "断": "𣃔",
    "嫂": "㛮",
    "裤": "絝",
    "椿": "杶",
    "粥": "鬻",
    "熟": "𦏧",
    "颠": "顚",
    "瞬": "瞚",
    "髓": "𩪦",
    "蟀": "𧍓",
    "瘦": "𤸃",
    "馁": "餧",
    "筛": "籭",
    "孵": "孚",
    "粪": "𨤝",
    "盟": "𥁰",
    "焦": "𤓪",
    "豁": "𧯆",
    "碾": "𨋚",
    "踪": "𨌰",
    "艘": "𣔱",
    "喉": "㗋",
    "智": "𥏼",
    "酗": "䣱",
    "捆": "稛",
    "棒": "棓",
    "椒": "茮",
    "羚": "麢",
    "砂": "沙",
    "帕": "帊",
    "炒": "𩱦",
    "恋": "孌",
    "疼": "痋",
    "窄": "笮",
    "捧": "奉",
    "琉": "𤥗",
    "秽": "薉",
    "徙": "𨑭",
    "尴": "尲",
    "截": "𢧵",
    "脐": "𪗇",
    "蜘": "䵹",
    "鹉": "䳇",
    "歪": "竵",
    "沃": "𣵽",
    "佐": "左",
    "邢": "郉",
    "圳": "𡿨",
    "饧": "𩛿",
    "呃": "呝",
    "饫": "𩜈",
    "抻": "伸",
    "苘": "檾",
    "昊": "昦",
    "殁": "歾",
    "轭": "軶",
    "咚": "𪔳",
    "阜": "𨸏",
    "哂": "弞",
    "咩": "羋",
    "峥": "崝",
    "罘": "𦊾",
    "垡": "坺",
    "浒": "汻",
    "洳": "𣹤",
    "恪": "愙",
    "耄": "𦽡",
    "捃": "攈",
    "莅": "䇐",
    "荽": "葰",
    "桕": "𣓌",
    "栲": "𣐊",
    "彧": "㦽",
    "秣": "䬴",
    "狺": "㹞",
    "悚": "愯",
    "畚": "𤲙",
    "琇": "璓",
    "棻": "梤",
    "菡": "䓿",
    "萏": "𧂄",
    "棂": "櫺",
    "厩": "廏",
    "蛎": "蠇",
    "赊": "賖",
    "牾": "啎",
    "笾": "𥸅",
    "烽": "㷭",
    "悻": "𢙼",
    "翌": "昱",
    "堞": "𡑢",
    "耋": "耊",
    "蛴": "𧓉",
    "畲": "畬",
    "飧": "𩚏",
    "缑": "𦂐",
    "鹌": "䨄",
    "龃": "䶥",
    "雎": "鴡",
    "跬": "䞨",
    "跸": "䟆",
    "嗤": "𣢑",
    "肄": "𢄥",
    "鹑": "𨿡",
    "旒": "㫍",
    "嫫": "𡠜",
    "暝": "冥",
    "蜴": "易",
    "鹗": "𪀝",
    "锷": "㓵",
    "鲟": "鱏",
    "漩": "㳬",
    "撙": "𠟃",
    "瘠": "膌",
    "糅": "粈",
    "谳": "𤅊",
    "耨": "槈",
    "髹": "䰍",
    "薏": "𦺳",
    "憩": "愒",
    "魉": "蜽",
    "螬": "𧕐",
    "鹪": "𪆄",
    "魍": "蛧",
    "繇": "䌛",
    "邈": "𨘷",
    "螽": "𧍸",
    "鞧": "緧",
    "餮": "飻",
    "藿": "𧆑",
    "霪": "淫",
    "巉": "磛",
    "蘩": "𦾴",
    "蘖": "𣡌",
    "麝": "𪋧",
    "饔": "𩟷",
    "闫": "閻",
    "钖": "鐊",
    "狝": "𤣔",
    "昺": "炳",
    "矧": "矤",
    "恝": "𢗊",
    "埆": "确",
    "垾": "岸",
    "赆": "賮",
    "倮": "𧝹",
    "翂": "𩿈",
    "铏": "𨦕",
    "猊": "麑",
    "堧": "𤲬",
    "牚": "樘",
    "猯": "貒",
    "鄜": "𨞻",
    "溵": "濦",
    "摏": "舂",
    "靽": "絆",
    "馝": "苾",
    "罶": "羀",
    "嶒": "崝",
    "皞": "暤",
    "鲦": "鯈",
    "曌": "照",
    "幪": "𢄐",
    "糒": "𥼓",
    "澭": "灉",
    "鹨": "𪅡",
    "鹲": "䴌",
    "蹯": "番",
    "蠋": "蜀",
    "鬘": "䰓",
    "㕮": "哺",
    "旺": "暀",
    "汰": "汏",
    "妖": "𡝩",
    "拷": "攷",
    "疤": "瘢",
    "巷": "𨞠",
    "屎": "𦳊",
    "韩": "𩏑",
    "焚": "燓",
    "粟": "𥻆",
    "蛤": "𧊧",
    "抹": "瀎",
    "趾": "止",
    "隆": "𨼇",
    "妍": "姸",
    "呸": "咅",
    "柈": "槃",
    "徇": "𢓈",
    "喏": "諾",
    "蓑": "衰",
    "粝": "䊪",
    "菽": "尗",
    "媭": "𡡓",
    "塬": "邍",
    "煊": "煖",
    "罡": "岡",
    "赅": "晐",
    "揶": "歋",
    "旿": "晤",
    "珋": "𤥗",
    "姱": "夸",
    "垺": "郛",
    "烺": "朗",
    "涴": "汙",
    "堽": "岡",
    "劐": "劃",
    "嶲": "巂",
    "鹠": "𪅳",
    "櫆": "魁",
    "砬": "㕇",
    "䣘": "𨟐",
}
SHUOWEN_REFERENCE_PREFIXES = {"勾": "《说文》以“句”为字头，此处对应“勾”的弯曲义。"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dictionary-db", required=True, type=Path)
    parser.add_argument("--kangxi-mcp", required=True, type=Path)
    parser.add_argument("--wfg-kangxi", type=Path)
    parser.add_argument("--shuowen-json", type=Path)
    parser.add_argument("--shuowen-source", type=Path)
    parser.add_argument("--aliases", type=Path)
    parser.add_argument("--zdic-references", type=Path)
    parser.add_argument("--zdic-direct", type=Path)
    parser.add_argument("--zdic-shuowen-direct", type=Path)
    parser.add_argument("--basic-data", type=Path)
    parser.add_argument("--range", choices=("basic", "exta"), default="basic")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--opencc-path", required=True, type=Path)
    return parser.parse_args()


def text(value: object) -> str:
    # Keep full-width Chinese punctuation intact.  NFKC would turn a genuine
    # quotation mark such as “？” into ASCII "?", which this builder must
    # otherwise reject as a legacy replacement glyph.
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(value or ""))).strip()


def is_basic(character: str) -> bool:
    return len(character) == 1 and BASIC_START <= ord(character) <= BASIC_END


def is_supported(character: str) -> bool:
    if len(character) != 1:
        return False
    point = ord(character)
    return is_basic(character) or EXT_A_START <= point <= EXT_A_END or EXT_B_START <= point <= EXT_B_END


def usable(value: str) -> bool:
    value = text(value)
    # Source annotations can contain ordinary phrases such as “暂无曰乏”.
    # Treat only a short standalone availability notice as missing; never drop
    # an otherwise complete historical quotation merely because it contains
    # one of these two common characters.
    is_short_missing_notice = len(value) <= 12 and any(marker in value for marker in MISSING_MARKERS)
    is_dictionary_placeholder = bool(re.fullmatch(r"【(?:康熙字典|说文解字)】中没有查到汉字[（(].+[）)]", value))
    return bool(value) and not is_short_missing_notice and not is_dictionary_placeholder and "?" not in value and "□" not in value and "\ufffd" not in value and "<PUA>" not in value


def split_kangxi(value: str) -> list[str]:
    value = text(value)
    return [part.strip() for part in re.split(r"(?=【)|(?=考證：)|(?=考证：)|\s{2,}", value) if part.strip()]


def main() -> None:
    args = parse_args()
    selected_start, selected_end = (BASIC_START, BASIC_END) if args.range == "basic" else (EXT_A_START, EXT_A_END)

    def is_selected(character: str) -> bool:
        return len(character) == 1 and selected_start <= ord(character) <= selected_end
    import sys
    sys.path.insert(0, str(args.opencc_path))
    from opencc import OpenCC

    converter = OpenCC("t2s")
    connection = sqlite3.connect(args.dictionary_db)
    database_rows = {
        row[0]: {"kangxi": text(row[1]), "shuowen": text(row[2])}
        for row in connection.execute("select zi, kxzdjs, swjzxj from httpcn_zi")
        if is_supported(row[0])
    }
    connection.close()

    with gzip.open(args.kangxi_mcp, "rt", encoding="utf-8") as handle:
        kangxi_mcp = {character: text(value) for character, value in json.load(handle).items() if is_supported(character)}

    wfg_kangxi: dict[str, list[str]] = {}
    if args.wfg_kangxi:
        wfg_payload = json.loads(args.wfg_kangxi.read_text(encoding="utf-8"))
        wfg_kangxi = {
            character: [text(line) for line in lines]
            for character, lines in wfg_payload.get("entries", {}).items()
            if is_supported(character) and isinstance(lines, list) and lines and all(usable(line) for line in lines)
        }

    shuowen_supplement: dict[str, str] = {}
    if args.shuowen_json:
        for item in json.loads(args.shuowen_json.read_text(encoding="utf-8")):
            character = text(item.get("char"))
            content = text(item.get("content"))
            if is_supported(character) and usable(content):
                shuowen_supplement.setdefault(character, content)
                simplified = converter.convert(character)
                if is_supported(simplified):
                    shuowen_supplement.setdefault(simplified, content)

    # Shuowen.org's structured data preserves many characters that appear as
    # square placeholders in older plain-text exports.  Indexes are explicit
    # search forms supplied by that source, not inferred lookalikes.
    shuowen_source: dict[str, tuple[str, str]] = {}
    if args.shuowen_source:
        for path in args.shuowen_source.glob("*.json"):
            item = json.loads(path.read_text(encoding="utf-8"))
            headword = text(item.get("wordhead"))
            explanation = text(item.get("explanation"))
            if not is_supported(headword) or not usable(explanation):
                continue
            volume = text(item.get("volume")).lstrip("0") or ""
            radical = text(item.get("radical"))
            pronunciation = text(item.get("pronunciation"))
            header = f"【卷{volume}】【{radical}部】" if volume and radical else ""
            metadata = f"{headword}；反切：{pronunciation}。" if pronunciation else f"{headword}。"
            variants = []
            for variant in item.get("variants", []):
                variant_headword = text(variant.get("wordhead"))
                variant_explanation = text(re.sub(r"<[^>]+>", "", str(variant.get("explanation") or "")))
                if is_supported(variant_headword) and usable(variant_explanation):
                    variants.append(f"重文“{variant_headword}”：{variant_explanation}")
            entry_text = "".join(part for part in (header, metadata, explanation, *variants) if part)
            index_forms = [headword, *[text(value) for value in item.get("indexes", [])]]
            for form in index_forms:
                if not is_supported(form):
                    continue
                shuowen_source.setdefault(form, (entry_text, headword))
                simplified = converter.convert(form)
                if is_supported(simplified):
                    shuowen_source.setdefault(simplified, (entry_text, headword))

    aliases: dict[str, list[str]] = defaultdict(list)
    if args.aliases:
        with args.aliases.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                alias, base = row.get("alias", ""), row.get("base_char", "")
                if is_supported(alias) and is_supported(base):
                    aliases[base].append(alias)

    standard_chars = set()
    if args.basic_data:
        data_pools = json.loads((args.basic_data / "manifest.json").read_text(encoding="utf-8"))["pools"]
        range_pool = data_pools.get(args.range, "")
        if len(range_pool) != selected_end - selected_start + 1 or range_pool[:1] != chr(selected_start) or range_pool[-1:] != chr(selected_end):
            raise ValueError(f"--basic-data must point to the hanzi-{args.range} source data")
        standard_chars = set(data_pools["8105"])

    zdic_references: dict[str, str] = {}
    if args.zdic_references:
        for character, item in json.loads(args.zdic_references.read_text(encoding="utf-8")).items():
            referent = text(item.get("referent"))
            allowed_reference = character not in standard_chars or referent == VERIFIED_ZDIC_KANGXI_REFERENCES.get(character)
            if is_selected(character) and is_supported(referent) and referent != character and allowed_reference:
                zdic_references[character] = referent
    zdic_direct: dict[str, list[str]] = {}
    if args.zdic_direct:
        for character, item in json.loads(args.zdic_direct.read_text(encoding="utf-8")).items():
            lines = item.get("lines")
            allowed_direct = character not in standard_chars or character in VERIFIED_ZDIC_KANGXI_DIRECT
            if allowed_direct and is_selected(character) and not item.get("corrupt") and isinstance(lines, list) and lines and all(usable(line) for line in lines):
                zdic_direct[character] = lines

    zdic_shuowen_direct: dict[str, str] = {}
    if args.zdic_shuowen_direct:
        zdic_shuowen_candidates = json.loads(args.zdic_shuowen_direct.read_text(encoding="utf-8"))
        for character, headword in VERIFIED_SHUOWEN_REFERENCES.items():
            listed_headword = text(zdic_shuowen_candidates.get(character, {}).get("referent"))
            if listed_headword and listed_headword != headword:
                raise ValueError(f"{character}: checked Shuowen headword {headword} differs from source {listed_headword}")
        for character, item in zdic_shuowen_candidates.items():
            if not (character in VERIFIED_ZDIC_SHUOWEN_DIRECT and is_selected(character) and item.get("direct") and item.get("headword") == character):
                continue
            original = text(item.get("text")).split("〖注〗", 1)[0].split("【注】", 1)[0].strip()
            heading = text(item.get("heading"))
            volume_and_radical = "".join(re.findall(r"【[^】]+】", heading))
            entry = volume_and_radical + original
            if usable(entry):
                zdic_shuowen_direct[character] = entry

    unicode_variants: dict[str, list[str]] = defaultdict(list)
    if args.basic_data:
        for path in args.basic_data.glob("[0-9a-f][0-9a-f].json"):
            for character, item in json.loads(path.read_text(encoding="utf-8")).get("entries", {}).items():
                for variant in item.get("variants", []):
                    related = text(variant.get("character"))
                    if is_selected(character) and is_supported(related) and related != character:
                        unicode_variants[character].append(related)
                        unicode_variants[related].append(character)
        for character, related in unicode_variants.items():
            unicode_variants[character] = list(dict.fromkeys(related))

    def kangxi_candidate(character: str) -> tuple[str, list[str], str]:
        candidate = kangxi_mcp.get(character, "")
        if usable(candidate):
            return candidate, [], "mcp"
        candidate_lines = wfg_kangxi.get(character, [])
        if candidate_lines:
            return "\n".join(candidate_lines), candidate_lines, "wfg"
        candidate = database_rows.get(character, {}).get("kangxi", "")
        if usable(candidate):
            return candidate, [], "sqlite"
        return "", [], ""

    def shuowen_candidate(character: str) -> tuple[str, str, str]:
        source_entry = shuowen_source.get(character)
        if source_entry:
            return source_entry[0], "source", source_entry[1]
        candidate = database_rows.get(character, {}).get("shuowen", "")
        if usable(candidate):
            return candidate, "sqlite", character
        candidate = shuowen_supplement.get(character, "")
        if usable(candidate):
            return candidate, "supplement", character
        candidate = zdic_shuowen_direct.get(character, "")
        if usable(candidate):
            return candidate, "zdic", character
        return "", "", ""

    records: dict[str, dict] = {}
    coverage = {args.range: selected_end - selected_start + 1, "kangxiMcp": 0, "kangxiWfg": 0, "kangxiFallback": 0, "kangxiAlias": 0, "kangxiUnicodeVariant": 0, "kangxiCrossReference": 0, "kangxiZdicReference": 0, "kangxiZdicDirect": 0, "kangxi": 0, "shuowenSource": 0, "shuowenPrimary": 0, "shuowenSupplement": 0, "shuowenZdicDirect": 0, "shuowenAlias": 0, "shuowenUnicodeVariant": 0, "shuowenCrossReference": 0, "shuowen": 0}
    for point in range(selected_start, selected_end + 1):
        character = chr(point)
        record: dict[str, object] = {
            "kangxiStatus": "当前接入的可靠底本未见本字或可直接对应的异体字头。",
            "shuowenStatus": "当前接入的《说文解字》底本未见本字或可直接对应的异体字头。",
        }

        raw_kangxi, wfg_lines, kangxi_kind = kangxi_candidate(character)
        kangxi_alias = False
        kangxi_unicode_variant = False
        kangxi_cross_reference = False
        kangxi_zdic_reference = False
        kangxi_zdic_direct = False
        kangxi_borrowed_from = ""
        if kangxi_kind == "mcp":
            coverage["kangxiMcp"] += 1
        elif kangxi_kind == "wfg":
            coverage["kangxiWfg"] += 1
        elif kangxi_kind == "sqlite":
            coverage["kangxiFallback"] += 1
        else:
            for alias in aliases[character]:
                raw_kangxi, wfg_lines, kangxi_kind = kangxi_candidate(alias)
                if raw_kangxi:
                    kangxi_alias = True
                    kangxi_borrowed_from = alias
                    coverage["kangxiAlias"] += 1
                    break
            if not raw_kangxi:
                for variant in unicode_variants[character]:
                    raw_kangxi, wfg_lines, kangxi_kind = kangxi_candidate(variant)
                    if raw_kangxi:
                        kangxi_unicode_variant = True
                        kangxi_borrowed_from = variant
                        coverage["kangxiUnicodeVariant"] += 1
                        break
            if not raw_kangxi and character in CLASSICAL_CROSS_REFERENCES:
                raw_kangxi, wfg_lines, kangxi_kind = kangxi_candidate(CLASSICAL_CROSS_REFERENCES[character])
                if raw_kangxi:
                    kangxi_cross_reference = True
                    kangxi_borrowed_from = CLASSICAL_CROSS_REFERENCES[character]
                    coverage["kangxiCrossReference"] += 1
            if not raw_kangxi and character in zdic_references:
                raw_kangxi, wfg_lines, kangxi_kind = kangxi_candidate(zdic_references[character])
                if raw_kangxi:
                    kangxi_zdic_reference = True
                    kangxi_borrowed_from = zdic_references[character]
                    coverage["kangxiZdicReference"] += 1
            if not raw_kangxi and character in zdic_direct:
                wfg_lines = zdic_direct[character]
                raw_kangxi = "\n".join(wfg_lines)
                kangxi_kind = "zdic"
                kangxi_zdic_direct = True
                coverage["kangxiZdicDirect"] += 1
        if raw_kangxi:
            simplified = converter.convert(raw_kangxi).replace("𠀤", "并").replace("𡘋", "并")
            if usable(simplified):
                prefix = ([f"汉典注明《康熙》未收本字，参看“{kangxi_borrowed_from}”字条；以下据该字条补入。"] if kangxi_zdic_reference else [f"《康熙》以“{kangxi_borrowed_from}”为字头，本条按明确异体关系补入。"] if kangxi_cross_reference else [f"本条借 Unicode 标注的“{kangxi_borrowed_from}”字形的《康熙》条文补入。"] if kangxi_unicode_variant else [f"本条借“{kangxi_borrowed_from}”字形的《康熙》条文补入。"] if kangxi_alias else [])
                normalized_wfg_lines = [converter.convert(line).replace("𠀤", "并").replace("𡘋", "并") for line in wfg_lines]
                record["kangxiLines"] = prefix + KANGXI_LINE_CORRECTIONS.get(character, normalized_wfg_lines or split_kangxi(simplified))
                record["kangxiSource"] = "zdic" if kangxi_zdic_direct else "wfg" if wfg_lines else "other"
                record.pop("kangxiStatus", None)
                coverage["kangxi"] += 1

        raw_shuowen, shuowen_kind, shuowen_headword = shuowen_candidate(character)
        shuowen_alias = False
        shuowen_unicode_variant = False
        shuowen_cross_reference = False
        shuowen_borrowed_from = ""
        shuowen_source_index = shuowen_kind == "source" and shuowen_headword != character
        if shuowen_kind == "source":
            coverage["shuowenSource"] += 1
        elif shuowen_kind == "sqlite":
            coverage["shuowenPrimary"] += 1
        elif shuowen_kind == "supplement":
            coverage["shuowenSupplement"] += 1
        elif shuowen_kind == "zdic":
            coverage["shuowenZdicDirect"] += 1
        else:
            for alias in aliases[character]:
                raw_shuowen, shuowen_kind, shuowen_headword = shuowen_candidate(alias)
                if raw_shuowen:
                    shuowen_alias = True
                    shuowen_borrowed_from = alias
                    coverage["shuowenAlias"] += 1
                    break
            if not raw_shuowen:
                for variant in unicode_variants[character]:
                    raw_shuowen, shuowen_kind, shuowen_headword = shuowen_candidate(variant)
                    if raw_shuowen:
                        shuowen_unicode_variant = True
                        shuowen_borrowed_from = variant
                        coverage["shuowenUnicodeVariant"] += 1
                        break
            if not raw_shuowen and character in CLASSICAL_CROSS_REFERENCES:
                raw_shuowen, shuowen_kind, shuowen_headword = shuowen_candidate(CLASSICAL_CROSS_REFERENCES[character])
                if raw_shuowen:
                    shuowen_cross_reference = True
                    shuowen_borrowed_from = CLASSICAL_CROSS_REFERENCES[character]
                    coverage["shuowenCrossReference"] += 1
            if not raw_shuowen and character in VERIFIED_SHUOWEN_REFERENCES:
                raw_shuowen, shuowen_kind, shuowen_headword = shuowen_candidate(VERIFIED_SHUOWEN_REFERENCES[character])
                if raw_shuowen:
                    shuowen_cross_reference = True
                    shuowen_borrowed_from = VERIFIED_SHUOWEN_REFERENCES[character]
                    coverage["shuowenCrossReference"] += 1
        if raw_shuowen:
            simplified = converter.convert(raw_shuowen).replace("𠀤", "并").replace("𡘋", "并")
            if usable(simplified):
                prefix = SHUOWEN_REFERENCE_PREFIXES.get(character, f"《说文》以“{shuowen_borrowed_from}”为字头，本条按明确异体关系补入。") if shuowen_cross_reference else f"《说文》以“{shuowen_headword}”为字头，本条按该来源明确列出的异体检索关系补入。" if shuowen_source_index else f"本条借 Unicode 标注的“{shuowen_borrowed_from}”字形的《说文解字》条文补入。" if shuowen_unicode_variant else f"本条借“{shuowen_borrowed_from}”字形的《说文解字》条文补入。" if shuowen_alias else ""
                record["shuowen"] = prefix + simplified
                record.pop("shuowenStatus", None)
                coverage["shuowen"] += 1
        records[character] = record

    chunks: dict[str, dict[str, dict]] = defaultdict(dict)
    for character, record in records.items():
        chunks[format(ord(character) >> 8, "02x")][character] = record
    args.output.mkdir(parents=True, exist_ok=True)
    files = []
    for key, entries in sorted(chunks.items()):
        filename = f"{key}.json"
        files.append(filename)
        (args.output / filename).write_text(json.dumps({"entries": entries}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    manifest = {
        "version": "2026-11-13",
        "range": args.range,
        "coverage": coverage,
        "sources": {
            "kangxi": "shunshi-ai/kangxi-mcp public-domain text transcription, simplified locally; legacy SQLite clean-text fallback",
            "kangxiWfg": "WFG Kangxi Dictionary, CC BY-SA 3.0; simplified locally and used as a clean fallback",
            "kangxiZdic": "Zdic character pages, explicit Kangxi cross-references and public-domain dictionary transcriptions; simplified locally",
            "shuowen": "Sogrey/Chinese-dictionary, gujilab/shuowen, and Zdic direct same-headword entries; simplified locally",
        },
        "chunks": files,
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps({"entries": len(records), **coverage}, ensure_ascii=False))


if __name__ == "__main__":
    main()
