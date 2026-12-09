"""考勤Excel解析：宽表、系统导出明细及日期提示；不修改场次原名。"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time
from io import BytesIO
from typing import Optional
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

_PREVIEW_CACHE: dict[str, dict] = {}
_PREVIEW_TTL_SECONDS = 900
INFO_HEADERS = {
    "学号",
    "姓名",
    "学生学号",
    "学生姓名",
    "序号",
    "编号",
    "性别",
    "班级",
    "年级",
    "专业",
    "备注",
}
OUT_OF_SCOPE = {"", "无", "-", "--", "/", "—", "－－"}
PRESENT = {
    "到",
    "出勤",
    "出席",
    "准时",
    "正常",
    "打卡",
    "成功",
    "是",
    "打卡成功",
    "已打卡",
    "已提交",
}
LATE = {"迟到"}
ABSENT = {
    "无应答",
    "缺勤",
    "未出勤",
    "未到",
    "旷课",
    "缺卡",
    "打卡失败",
    "未打卡",
    "否",
    "未提交",
}
CHECK_MARKS = {"✓", "✔", "√", "☑", "✅", "🗸"}
CROSS_MARKS = {"X", "x", "×", "✗", "✘", "✕", "✖", "╳", "❌", "❎", "☒", "☓", "⨯"}
INVISIBLE_MARKS = {"\ufe0f", "\ufe0e", "\u20e3"}


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _header(value) -> str:
    return "".join(_text(value).split())


def _status(value, row: int, title: str) -> Optional[str]:
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value in (0, 1)
    ):
        return "present" if value == 1 else "absent"
    text = _text(value)
    if text in OUT_OF_SCOPE:
        return None
    if text in PRESENT:
        return "present"
    if text in LATE:
        return "late"
    if text in ABSENT:
        return "absent"
    marks = "".join(c for c in text if c not in INVISIBLE_MARKS and not c.isspace())
    if marks and all(c in CHECK_MARKS for c in marks):
        return "present"
    if marks and all(c in CROSS_MARKS for c in marks):
        return "absent"
    if text.endswith("假"):
        return "leave"
    raise ValueError(f"第 {row} 行「{title}」无法识别状态：{text}")


def parse_date_hint(
    value, year: int | None = None, preserve_midnight: bool = False
) -> datetime | None:
    """无年份使用当前年，仅日期使用18:00；非法日期不做推测。"""
    if isinstance(value, datetime):
        return (
            value.replace(hour=18)
            if value.time() == time() and not preserve_midnight
            else value
        )
    if isinstance(value, date):
        return datetime.combine(value, time(18))
    text = _text(value)
    full = re.search(
        r"(?<!\d)(\d{4})\s*(?:年|[-/.])\s*(\d{1,2})\s*(?:月|[-/.])\s*(\d{1,2})(?:日)?(?!\d)",
        text,
    )
    short = (
        None
        if full
        else re.search(
            r"(?<![\d/.-])(\d{1,2})\s*(?:月|[/.])\s*(\d{1,2})(?:日)?(?!\d)", text
        )
    )
    if not full and not short:
        return None
    parts = (
        tuple(map(int, full.groups()))
        if full
        else (year or datetime.now().year, *map(int, short.groups()))
    )
    clock = re.search(r"(?<!\d)(\d{1,2}):(\d{2})(?::(\d{2}))?(?!\d)", text)
    try:
        return datetime(
            *parts,
            *(tuple(int(x or 0) for x in clock.groups()) if clock else (18, 0, 0)),
        )
    except ValueError:
        return None


def _find_header(rows):
    for index, row in enumerate(rows[:20]):
        headers = [_header(v) for v in row]
        # 精确识别列名，不能把第一行「学生姓名考勤汇总表」误当成表头。
        no = next((i for i, v in enumerate(headers) if v in ("学号", "学生学号")), None)
        name = next(
            (i for i, v in enumerate(headers) if v in ("姓名", "学生姓名")), None
        )
        if no is not None or name is not None:
            return index, headers, no, name
    return None


def _cell(row, index):
    return row[index] if index is not None and index < len(row) else None


def _wide_table(rows, header, warnings):
    index, headers, no_col, name_col = header
    columns = [
        (i, str(v) if v is not None else "")
        for i, v in enumerate(rows[index])
        if _text(v) and headers[i] not in INFO_HEADERS
    ]
    if not columns:
        raise ValueError("没有识别到任何场次列")
    shared_date = next(
        (
            hint
            for row in rows[:index]
            for value in row
            if (hint := parse_date_hint(value))
        ),
        None,
    )
    sessions = [
        {
            "key": str(i),
            "title": title,
            "occurred_at": parse_date_hint(_cell(rows[index], i)) or shared_date,
        }
        for i, title in columns
    ]
    by_key = {s["key"]: s for s in sessions}
    seen_titles = set()
    for s in sessions:
        if s["title"] in seen_titles:
            warnings.append(f"场次标题「{s['title']}」重复，按两场处理")
        seen_titles.add(s["title"])
    parsed, seen = [], set()
    for offset, row in enumerate(rows[index + 1 :], start=index + 2):
        identity = [_text(_cell(row, i)) for i in (no_col, name_col) if i is not None]
        row_label = next((_text(value) for value in row if _text(value)), "")
        if any(
            _header(value).rstrip("：:")
            in ("日期", "时间", "考勤日期", "考勤时间", "日期/时间", "日期时间")
            for value in [row_label, *identity]
        ):
            for i, _ in columns:
                value = _cell(row, i)
                if isinstance(value, (int, float)) and (
                    20000 < value < 80000 or 0 <= value < 1
                ):
                    value = from_excel(value)
                hint = parse_date_hint(value)
                session = by_key[str(i)]
                if hint:
                    session["occurred_at"] = hint
                else:
                    clock = value if isinstance(value, time) else None
                    if clock is None and re.fullmatch(
                        r"\d{1,2}:\d{2}(?::\d{2})?", _text(value)
                    ):
                        try:
                            clock = datetime.strptime(
                                _text(value),
                                "%H:%M:%S" if _text(value).count(":") == 2 else "%H:%M",
                            ).time()
                        except ValueError:
                            pass
                    if clock and session["occurred_at"]:
                        session["occurred_at"] = datetime.combine(
                            session["occurred_at"].date(), clock
                        )
            continue
        no, name = _text(_cell(row, no_col)), _text(_cell(row, name_col))
        if not no and not name:
            continue
        if no and no in seen:
            warnings.append(f"第 {offset} 行学号 {no} 重复，已跳过")
            continue
        values = {
            str(i): status
            for i, title in columns
            if (status := _status(_cell(row, i), offset, title))
        }
        if values:
            if no:
                seen.add(no)
            parsed.append(
                {"row": offset, "student_no": no, "name": name, "values": values}
            )
    return sessions, parsed


def _long_tables(tables):
    sessions, people, groups = [], {}, {}
    for sheet_name, rows, header in tables:
        index, headers, no_col, name_col = header
        col = {v: i for i, v in enumerate(headers)}
        status_col = col.get("状态", col.get("出勤状态"))
        prefix_values = [
            _text(value) for row in rows[:index] for value in row if _text(value)
        ]
        shared_date = next(
            (
                hint
                for value in prefix_values
                if "时刻" in value and (hint := parse_date_hint(value))
            ),
            None,
        )
        shared_date = shared_date or next(
            (hint for value in prefix_values if (hint := parse_date_hint(value))), None
        )
        shared_title = next(
            (
                value.split("：", 1)[1]
                for value in prefix_values
                if value.startswith("标题：")
            ),
            prefix_values[0] if prefix_values else "",
        )
        date_col = next(
            (col[v] for v in ("点名时刻", "截止时间", "日期", "截止日期") if v in col),
            None,
        )
        for offset, row in enumerate(rows[index + 1 :], start=index + 2):
            no, name = _text(_cell(row, no_col)), _text(_cell(row, name_col))
            if not no and not name:
                continue
            title = _cell(row, col.get("标题"))
            title = (
                shared_title
                if title is None and "标题" not in col
                else ("" if title is None else str(title))
            )
            occurred = parse_date_hint(_cell(row, date_col), preserve_midnight=True)
            if occurred is None:
                occurred = (
                    parse_date_hint(_cell(row, col.get("日期")))
                    or parse_date_hint(_cell(row, col.get("截止日期")))
                    or shared_date
                )
            record_id = _text(_cell(row, col.get("记录编号")))
            group = (
                ("id", record_id)
                if record_id
                else (
                    sheet_name,
                    title,
                    occurred,
                    _text(_cell(row, col.get("范围"))),
                    _text(_cell(row, col.get("操作人"))),
                )
            )
            if group not in groups:
                key = f"export-{len(sessions)}"
                groups[group] = key
                sessions.append({"key": key, "title": title, "occurred_at": occurred})
            key = groups[group]
            status = _status(_cell(row, status_col), offset, title)
            if not status:
                continue
            identity = ("no", no) if no else ("name", name)
            person = people.setdefault(
                identity, {"row": offset, "student_no": no, "name": name, "values": {}}
            )
            previous = person["values"].get(key)
            if previous and previous != status:
                raise ValueError(
                    f"第 {offset} 行与同一场次的已有状态冲突：{name or no}"
                )
            person["values"][key] = status
    return sessions, list(people.values())


def parse_excel(data: bytes, filename: str) -> dict:
    workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
    try:
        tables = []
        for sheet in workbook.worksheets:
            rows = list(sheet.iter_rows(values_only=True))
            header = _find_header(rows)
            if header:
                tables.append((sheet.title, rows, header))
        if not tables:
            raise ValueError("没有找到「学号」或「姓名」列")
        warnings = []
        exported = [t for t in tables if {"状态", "出勤状态"}.intersection(t[2][1])]
        if exported:
            # 系统导出第一张考勤表已含结算签到；存在旧版无编号表时不重复导入签到页。
            primary = [
                t
                for t in exported
                if "状态" in t[2][1]
                and any(
                    _text(_cell(row, t[2][2])) or _text(_cell(row, t[2][3]))
                    for row in t[1][t[2][0] + 1 :]
                )
            ]
            # 新版导出两页使用同一编号，可合并去重；旧版优先读取完整考勤页。
            selected = (
                exported
                if all("记录编号" in t[2][1] for t in exported)
                else (primary or exported)
            )
            sessions, parsed = _long_tables(selected)
            sheet_name = "、".join(t[0] for t in selected)
        else:
            sheet_name, rows, header = tables[0]
            sessions, parsed = _wide_table(rows, header, warnings)
        if not parsed:
            raise ValueError("没有识别到任何有出勤状态的学生行")
        return {
            "sheet_name": sheet_name,
            "filename": filename,
            "sessions": sessions,
            "rows": parsed,
            "warnings": warnings,
        }
    finally:
        workbook.close()


def save_preview(parsed: dict) -> str:
    token = uuid.uuid4().hex
    _PREVIEW_CACHE[token] = {
        **parsed,
        "created_at": datetime.now(),
    }
    _purge_expired()
    return token


def load_preview(token: str) -> Optional[dict]:
    _purge_expired()
    data = _PREVIEW_CACHE.get(token)
    if not data:
        return None
    if (datetime.now() - data["created_at"]).total_seconds() > _PREVIEW_TTL_SECONDS:
        _PREVIEW_CACHE.pop(token, None)
        return None
    return data


def drop_preview(token: str) -> None:
    _PREVIEW_CACHE.pop(token, None)


def _purge_expired() -> None:
    now = datetime.now()
    for key, value in list(_PREVIEW_CACHE.items()):
        if (now - value["created_at"]).total_seconds() > _PREVIEW_TTL_SECONDS:
            _PREVIEW_CACHE.pop(key, None)
