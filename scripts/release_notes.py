#!/usr/bin/env python3
"""从共享版本记录提取 Release 正文，不连接网络或数据库。"""
import argparse
import re
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[1] / "frontend/src/help/content/changelog.md"


def release_notes(content: str, tag: str) -> str:
    version = tag.removeprefix("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"版本号格式不正确：{tag}")
    entries = list(re.finditer(rf"^## {re.escape(version)}(?:[（( \t].*)?$", content, re.MULTILINE))
    if len(entries) != 1:
        raise ValueError(f"版本记录中应有且仅有一条 {version}，实际找到 {len(entries)} 条")
    rest = content[entries[0].end():]
    following = re.search(r"^## ", rest, re.MULTILINE)
    notes = (rest[:following.start()] if following else rest).strip()
    if not notes:
        raise ValueError(f"版本 {version} 的发布说明为空")
    return notes + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="例如 v4.3.0 或 4.3.0")
    args = parser.parse_args()
    try:
        print(release_notes(CHANGELOG.read_text(encoding="utf-8"), args.tag), end="")
    except ValueError as error:
        parser.error(str(error))
