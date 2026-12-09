"""导入解析的日期、表头、状态及系统导出格式回归。"""

from datetime import datetime, date, time
from io import BytesIO
import pytest
from openpyxl import Workbook
from app.services.attendance_import_service import parse_excel, parse_date_hint, _status


def excel(rows):
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize(
    "title",
    [
        "2026年12月9日晚自习",
        "2026-12-09自习",
        "2026/12/09自习",
        "12/09自习",
        "12.09自习",
        "12月9日自习",
    ],
)
def test_title_dates(title):
    result = parse_excel(excel([["学号", title], ["001", "到"]]), "日期.xlsx")
    assert result["sessions"][0]["title"] == title
    assert result["sessions"][0]["occurred_at"] == datetime(
        2026 if title.startswith("2026") else datetime.now().year, 12, 9, 18
    )


def test_invalid_dates_are_not_guessed():
    for value in ("自习", "2026-02-30自习", "13/40自习", "第12次自习"):
        assert parse_date_hint(value, year=2026) is None
    assert parse_date_hint("2月29日自习", year=2024) == datetime(2024, 2, 29, 18)
    assert parse_date_hint("2月29日自习", year=2026) is None


@pytest.mark.parametrize(
    "value", ["打卡", "成功", "是", "打卡成功", "已打卡", "已提交", 1]
)
def test_added_present_aliases(value):
    assert _status(value, 1, "自习") == "present"


@pytest.mark.parametrize("value", ["缺卡", "打卡失败", "未打卡", "否", "未提交", 0])
def test_added_absent_aliases(value):
    assert _status(value, 1, "自习") == "absent"


def test_title_row_date_row_and_time_row():
    title = "  第一场  自习  "
    result = parse_excel(
        excel(
            [
                ["2026年学生姓名考勤汇总表"],
                ["学号", "姓名", title, "第二场"],
                ["日期", None, date(2026, 12, 8), "2026/12/09"],
                ["时间", None, time(19, 30), "20:00"],
                ["001", "甲", "到", "缺卡"],
            ]
        ),
        "多行.xlsx",
    )
    assert [s["title"] for s in result["sessions"]] == [title, "第二场"]
    assert [s["occurred_at"] for s in result["sessions"]] == [
        datetime(2026, 12, 8, 19, 30),
        datetime(2026, 12, 9, 20),
    ]
    assert len(result["rows"]) == 1
    assert result["rows"][0]["values"] == {"2": "present", "3": "absent"}


def test_exported_long_table_preserves_distinct_sessions_and_midnight():
    result = parse_excel(
        excel(
            [
                [
                    "日期",
                    "范围",
                    "点名时刻",
                    "操作人",
                    "学号",
                    "姓名",
                    "状态",
                    "标题",
                    "记录编号",
                ],
                [
                    "2026-12-09",
                    "全班",
                    "2026-12-09 00:00:00",
                    "班委",
                    "001",
                    "甲",
                    "到",
                    " 原名 ",
                    "attendance:1",
                ],
                [
                    "2026-12-09",
                    "全班",
                    "2026-12-09 00:00:00",
                    "班委",
                    "002",
                    "乙",
                    "迟到",
                    " 原名 ",
                    "attendance:1",
                ],
                [
                    "2026-12-09",
                    "全班",
                    "2026-12-09 00:00:00",
                    "班委",
                    "001",
                    "甲",
                    "请假",
                    " 原名 ",
                    "attendance:2",
                ],
            ]
        ),
        "系统导出.xlsx",
    )
    assert len(result["sessions"]) == 2
    assert all(s["title"] == " 原名 " for s in result["sessions"])
    assert all(s["occurred_at"] == datetime(2026, 12, 9) for s in result["sessions"])
    assert result["rows"][0]["values"] == {"export-0": "present", "export-1": "leave"}


def test_single_record_export_uses_preface_time_and_original_title():
    result = parse_excel(
        excel(
            [
                ["2026-12-09 全班 点名明细"],
                ["点名时刻：2026-12-09 18:30　发起人：班委"],
                ["标题：晚自习"],
                ["学号", "姓名", "状态"],
                ["001", "甲", "到"],
            ]
        ),
        "明细.xlsx",
    )
    assert result["sessions"][0]["title"] == "晚自习"
    assert result["sessions"][0]["occurred_at"] == datetime(2026, 12, 9, 18, 30)


def test_exported_excel_midnight_is_preserved():
    result = parse_excel(
        excel(
            [
                ["学号", "状态", "点名时刻", "标题"],
                ["001", "到", datetime(2026, 12, 9), "午夜点名"],
            ]
        ),
        "午夜.xlsx",
    )
    assert result["sessions"][0]["occurred_at"] == datetime(2026, 12, 9)


def test_metadata_colon_and_numeric_excel_time():
    result = parse_excel(
        excel(
            [
                ["学号", "第一场"],
                ["日期：", "2026/12/09"],
                ["时间：", 0.75],
                ["001", "成功"],
            ]
        ),
        "时间.xlsx",
    )
    assert result["sessions"][0]["occurred_at"] == datetime(2026, 12, 9, 18)


def test_date_row_label_can_be_under_sequence_column():
    result = parse_excel(
        excel(
            [
                ["序号", "学号", "姓名", "第一场"],
                ["日期", None, None, "2026-12-09"],
                [1, "001", "甲", "到"],
            ]
        ),
        "序号列.xlsx",
    )
    assert result["sessions"][0]["occurred_at"] == datetime(2026, 12, 9, 18)
