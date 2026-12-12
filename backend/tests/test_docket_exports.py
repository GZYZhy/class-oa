"""办件导出：八类、权限、分页与筛选、批次、边界、附件及表格安全。"""

import json
import sqlite3
from io import BytesIO
from zipfile import ZipFile

import openpyxl
from tests.test_schedules import b, as_student


def workbook(response):
    assert response.status_code == 200, response.text
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.headers["cache-control"] == "no-store"
    return openpyxl.load_workbook(BytesIO(response.content))


def insert(con, table, **values):
    columns = ",".join(values)
    marks = ",".join("?" for _ in values)
    return con.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())
    ).lastrowid


def test_admin_exports_all_types_filters_batches_and_attachments(b):
    root = b.db.parent
    with sqlite3.connect(b.db) as con:
        sid = con.execute(
            "SELECT id FROM students WHERE student_no='2024000001'"
        ).fetchone()[0]
        common = dict(
            student_id=sid, created_at="2026-12-11 12:00:00", status="pending"
        )
        person = dict(student_no="00123", student_name="=SUM(1,2)")
        insert(
            con,
            "change_requests",
            **common,
            **person,
            changes=json.dumps({"name": "新姓名", "id_photo": "missing.png"}),
        )
        insert(
            con,
            "leave_requests",
            **common,
            **person,
            batch_no="batch1",
            reason="事由",
            leave_type="事假",
        )
        insert(
            con,
            "leave_requests",
            **common,
            student_no="00456",
            student_name="另一成员",
            batch_no="batch1",
            reason="事由",
        )
        insert(con, "ev_pass_requests", **common, brand="品牌", plate_number="123")
        cert = insert(
            con,
            "certificate_requests",
            **common,
            title="在读证明",
            attachments=json.dumps(
                [
                    {"file": "a.pdf", "name": "同名.pdf"},
                    {"file": "b.pdf", "name": "同名.pdf"},
                    {"file": "lost.pdf", "name": "缺失.pdf"},
                    {"file": "../outside.txt", "name": "危险路径.txt"},
                ]
            ),
            result_file="old.pdf",
            result_original_name="旧成品.pdf",
        )
        for table in ["sign_photo_requests", "archive_view_requests"]:
            insert(
                con,
                table,
                **common,
                **person,
                applicant_no="00999",
                applicant_name="申请班委",
            )
        for i in range(105):
            insert(
                con,
                "export_requests",
                **common,
                **person,
                export_type="excel_list",
                scope_type="all",
                reason=str(i),
            )
        insert(
            con,
            "feedbacks",
            **{**common, "status": "unread"},
            **person,
            title="意见",
            content="内容",
            attachments="[]",
        )
    for folder, files in [
        ("cert_attachments", {"a.pdf": b"a", "b.pdf": b"b"}),
        ("cert_results", {"old.pdf": b"old"}),
    ]:
        (root / folder).mkdir(exist_ok=True)
        for name, data in files.items():
            (root / folder / name).write_bytes(data)
    # 外部文件不能被路径穿越带入包。
    (root / "outside.txt").write_text("secret")
    base = "/api/docket-exports/"
    for kind in [
        "change",
        "leave",
        "evpass",
        "certificate",
        "signphoto",
        "archive",
        "export",
        "feedback",
    ]:
        response = b.client.get(base + kind, params={"scope": "all"})
        book = workbook(response)
        assert book.active.freeze_panes == "A2"
        assert book.active.auto_filter.ref
        if kind == "export":
            assert book.active.max_row == 106
        if kind == "change":
            assert book.active["C2"].value == "00123"
            assert book.active["B2"].value == "=SUM(1,2)"
            assert book.active["B2"].data_type == "s"
            assert "姓名：新姓名" in book.active["K2"].value
    # 与页面关键词同口径，命中一人导出整批。
    book = workbook(
        b.client.get(base + "leave", params={"scope": "current", "keyword": "00123"})
    )
    assert book.active.max_row == 3
    # 全部范围忽略页面过滤；当前过滤及时间范围严格执行。
    assert (
        workbook(
            b.client.get(
                base + "export",
                params={"scope": "all", "status": "rejected", "keyword": "不存在"},
            )
        ).active.max_row
        == 106
    )
    assert (
        b.client.get(
            base + "export", params={"scope": "current", "status": "rejected"}
        ).status_code
        == 400
    )
    assert (
        workbook(
            b.client.get(
                base + "export",
                params={"scope": "current", "start": "2026-12-11", "end": "2026-12-11"},
            )
        ).active.max_row
        == 106
    )
    assert (
        workbook(
            b.client.get(
                base + "export",
                params={
                    "scope": "range",
                    "since": "2026-12-11 12:00:00",
                    "until": "2026-12-11 12:00:00",
                },
            )
        ).active.max_row
        == 106
    )
    assert (
        b.client.get(
            base + "export",
            params={
                "scope": "range",
                "since": "2026-12-11 12:00:01",
                "until": "2026-12-11 13:00:00",
            },
        ).status_code
        == 400
    )
    for params in [
        {"scope": "range"},
        {
            "scope": "range",
            "since": "2026-12-12 00:00:00",
            "until": "2026-12-11 00:00:00",
        },
        {"scope": "current", "start": "2026-12-12", "end": "2026-12-11"},
    ]:
        assert b.client.get(base + "export", params=params).status_code == 400
    # 管理员材料包有稳定相对路径、同名不覆盖、兼容老成品并标注缺失。
    response = b.client.get(base + "certificate", params={"attachments": True})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(response.content)) as archive:
        names = archive.namelist()
        assert len(names) == 4 and len(set(names)) == 4
        assert all(".." not in name for name in names)
        assert sorted(
            archive.read(name) for name in names if name.endswith(".pdf")
        ) == [b"a", b"b", b"old"]
        sheet = openpyxl.load_workbook(BytesIO(archive.read("证明开具.xlsx"))).active
        values = dict(zip([c.value for c in sheet[1]], [c.value for c in sheet[2]]))
        assert "文件缺失：缺失.pdf" in values["申请材料"]
        for path in values["申请材料"].splitlines():
            if not path.startswith("文件缺失"):
                assert path in names
        assert values["办理成品"] in names
    # 没有可用附件仍返回 xlsx；不把授权对象本身的资料带出。
    workbook(b.client.get(base + "archive", params={"attachments": True}))
    workbook(b.client.get(base + "change", params={"attachments": True}))
    with sqlite3.connect(b.db) as con:
        assert (
            con.execute(
                "SELECT count(*) FROM operation_logs WHERE action='导出办件记录'"
            ).fetchone()[0]
            >= 8
        )
        con.execute("UPDATE users SET role='committee' WHERE student_no='2024000002'")
    c = as_student(b, 1)
    for kind in [
        "change",
        "leave",
        "evpass",
        "certificate",
        "signphoto",
        "archive",
        "export",
        "feedback",
    ]:
        assert c.get(base + kind).status_code == 403
    c.close()
    b.logout()
    assert b.client.get(base + "leave").status_code == 401


def test_temporary_export_is_removed_when_download_disconnects():
    import asyncio
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import pytest
    from app.api.docket_exports import ExportFileResponse

    directory = TemporaryDirectory(prefix="class-oa-export-test-")
    path = Path(directory.name) / "records.xlsx"
    path.write_bytes(b"excel")
    response = ExportFileResponse(path, directory=directory)

    async def send(message):
        raise RuntimeError("模拟下载连接中断")

    async def receive():
        return {"type": "http.disconnect"}

    with pytest.raises(RuntimeError, match="模拟下载连接中断"):
        asyncio.run(
            response(
                {"type": "http", "method": "GET", "headers": [], "extensions": {}},
                receive,
                send,
            )
        )
    assert not path.parent.exists()


def test_generated_forms_are_archived_as_products(b):
    """请假与电动车的正式表格是按记录现生成的，不落盘

    导出必须自己生成一次，否则「办理成品」对这两类办件永远是空的。
    只给已通过的记录生成：待处理时表上的意见和签字都还没定。
    """
    with sqlite3.connect(b.db) as con:
        sid = con.execute(
            "SELECT id FROM students WHERE student_no='2024000001'"
        ).fetchone()[0]
        common = dict(
            student_id=sid,
            student_no="2024000001",
            student_name="甲",
            created_at="2026-12-11 12:00:00",
        )
        for status in ("approved", "pending"):
            insert(
                con,
                "leave_requests",
                **common,
                status=status,
                leave_type="事假",
                reason="家中有事",
                start_at="2026-12-11 08:00:00",
                end_at="2026-12-11 18:00:00",
            )
            # 通行证表只存 student_id，没有 student_no / student_name
            insert(
                con,
                "ev_pass_requests",
                **{k: v for k, v in common.items()
                   if k not in ("student_no", "student_name")},
                status=status,
                brand="品牌",
                plate_number="123",
            )

    base = "/api/docket-exports/"
    # 请假：只有已通过那条有成品
    response = b.client.get(base + "leave", params={"attachments": True})
    assert response.status_code == 200, response.text
    with ZipFile(BytesIO(response.content)) as archive:
        names = archive.namelist()
        sheet = openpyxl.load_workbook(BytesIO(archive.read("请假申请.xlsx"))).active
        products = [
            sheet.cell(row=i, column=sheet.max_column).value
            for i in range(2, sheet.max_row + 1)
        ]
        filled = [v for v in products if v]
        assert len(filled) == 1, "只有已通过的请假该有成品"
        assert "请假审批表" in filled[0]
        # 列出的包内路径必须真在包里，内容是 PDF
        for path in filled[0].splitlines():
            assert path in names
            assert archive.read(path).startswith(b"%PDF")

        # 表格：编号升序、单元格上下左右居中
        ids = [sheet.cell(row=i, column=1).value for i in range(2, sheet.max_row + 1)]
        assert ids == sorted(ids), "记录应按申请编号升序"
        cell = sheet.cell(row=2, column=1)
        assert (cell.alignment.horizontal, cell.alignment.vertical) == ("center", "center")
        head = sheet.cell(row=1, column=1)
        assert (head.alignment.horizontal, head.alignment.vertical) == ("center", "center")

    # 电动车：申请通过的那条出「申请表 + 承诺书」两份
    response = b.client.get(base + "evpass", params={"attachments": True})
    assert response.status_code == 200, response.text
    with ZipFile(BytesIO(response.content)) as archive:
        pdfs = [n for n in archive.namelist() if n.endswith(".pdf")]
        assert len(pdfs) == 2, "一辆已通过的电动车要有申请表与承诺书"
        joined = "".join(pdfs)
        assert "申请表" in joined and "承诺书" in joined
        for name in pdfs:
            assert archive.read(name).startswith(b"%PDF")
