"""Publish only cross-references actually used by the classical-text layer."""

from __future__ import annotations

import ast
import json
import re
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "assets" / "data"


def checked_pairs(name: str) -> dict[str, str]:
    tree = ast.parse((ROOT / "tools" / "build-hanzi-basic-classical.py").read_text(encoding="utf-8"))
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in statement.targets
        ):
            keys = [key.value for key in statement.value.keys]
            if len(keys) != len(set(keys)):
                raise ValueError(f"Repeated character in {name}")
            return ast.literal_eval(statement.value)
    raise ValueError(f"Missing {name}")


def classical_records() -> dict[str, dict]:
    records = {}
    for folder in ("hanzi-basic-classical", "hanzi-exta-classical"):
        for file in (DATA / folder).glob("[0-9a-f]*.json"):
            records.update(json.loads(file.read_text(encoding="utf-8")).get("entries", {}))
    return records


def main() -> None:
    records = classical_records()
    relations: dict[str, dict[str, str]] = defaultdict(dict)
    stubs: dict[str, dict] = defaultdict(dict)

    def add(source: str, headword: str, label: str) -> None:
        if source == headword or len(source) != 1 or len(headword) != 1:
            return
        relations[source][headword] = label
        relations[headword].setdefault(source, "相关字形")

    for source, headword in checked_pairs("VERIFIED_SHUOWEN_REFERENCES").items():
        content = records.get(source, {}).get("shuowen", "")
        if headword in content[:80] and content.startswith("《说文》以"):
            add(source, headword, "《说文》字头")
            start = re.search(r"【卷\d+】", content)
            if 0x20000 <= ord(headword) <= 0x2A6DF and start:
                stubs[headword]["shuowen"] = content[start.start():]

    for source, headword in checked_pairs("VERIFIED_ZDIC_KANGXI_REFERENCES").items():
        lines = records.get(source, {}).get("kangxiLines", [])
        if lines and lines[0].startswith("汉典注明《康熙》") and headword in lines[0]:
            add(source, headword, "《康熙》字头")
            if 0x20000 <= ord(headword) <= 0x2A6DF:
                stubs[headword]["kangxiLines"] = lines[1:]

    entries = {
        character: [
            {"character": related, "relation": label}
            for related, label in sorted(links.items(), key=lambda item: ord(item[0]))
        ]
        for character, links in sorted(relations.items(), key=lambda item: ord(item[0]))
    }
    output = DATA / "hanzi-reviewed-relations.json"
    output.write_text(json.dumps({"entries": entries, "stubs": stubs}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps({"characters": len(entries), "directedLinks": sum(map(len, entries.values())), "classicalStubs": len(stubs)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
