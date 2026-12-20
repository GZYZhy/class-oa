"""报送盖章：完整流转、权限与类型隔离、成品溯源、导出和旧库升级。"""
from io import BytesIO

import openpyxl
from sqlalchemy import create_engine, text

from test_certificate_api import cp, FORM, PDF_REAL, APPLICANT, CLASSMATE, submit as submit_certificate


def submit(cp):
    response = cp.applicant.post("/api/submissions", data={
        **FORM, "title": "竞赛报名材料盖章", "recipient": "xx学院学生工作部",
        "content": "报名表加盖学院公章后报送", "extra_request": "两份",
    })
    assert response.status_code == 200, response.text
    assert response.json()["kind"] == "submission"
    return response.json()["id"]


def test_submission_flow_permissions_and_separation(cp):
    cert = submit_certificate(cp, files=None)
    rid = submit(cp)
    admin = cp.b.client
    base = f"/api/submissions/{rid}"
    assert [r["id"] for r in admin.get("/api/certificates").json()] == [cert]
    assert [r["id"] for r in admin.get("/api/submissions").json()] == [rid]
    assert [r["id"] for r in cp.applicant.get("/api/submissions/my").json()] == [rid]
    assert admin.post(f"/api/certificates/{rid}/accept").status_code == 404
    assert admin.post(f"/api/submissions/{cert}/accept").status_code == 404
    assert cp.cm.post(base + "/accept").status_code == 403
    assert cp.classmate.put(base, data=FORM).status_code == 403
    assert admin.post(base + "/approve").status_code == 400
    masked = cp.cm.get("/api/submissions").json()[0]
    assert masked["title"] != "竞赛报名材料盖章" and not masked["content"]
    badges = admin.get("/api/badges").json()["review_tabs"]
    assert badges["submission"] == 1 and badges["certificate"] == 1
    assert admin.post(base + "/accept").status_code == 200
    assert admin.post(base + "/correcting", json={"reason": "请补充盖章位置"}).status_code == 200
    assert cp.applicant.put(base, data={**FORM, "title": "竞赛报送修改"}).status_code == 200
    assert admin.get("/api/submissions").json()[0]["status"] == "accepted"
    assert admin.post(base + "/approve").status_code == 200
    assert admin.post(base + "/results", files={
        "files": ("盖章材料.pdf", PDF_REAL, "application/pdf"),
    }).status_code == 200
    assert cp.cm.get(base + "/result/0").status_code == 403
    assert cp.classmate.get(base + "/result/0").status_code == 403
    result = cp.applicant.get(base + "/result/0?download=1")
    assert result.status_code == 200
    traced = admin.post("/api/admin/file-access-logs/extract", files={
        "file": ("盖章材料.pdf", result.content, "application/pdf"),
    }).json()
    assert traced["source_type"] == "submission" and traced["log_matched"]
    assert "报送盖章" in traced["file_title"]
    submitted = cp.applicant.get("/api/workspace/submitted").json()
    assert any(item["type"] == "submission" and item["detail_url"] == "/submission?tab=record" for item in submitted)
    involved = admin.get("/api/workspace/involved").json()
    assert any(item["type"] == "submission" and item["detail_url"] == "/review?tab=submission" for item in involved)
    assert admin.post(base + "/revoke").status_code == 200
    assert cp.applicant.get(base + "/result/0").status_code == 400
    assert cp.applicant.put(base, data=FORM).status_code == 400


def test_submission_export_and_delete_protection(cp):
    submit_certificate(cp, files=None)
    rid = submit(cp)
    response = cp.b.client.get("/api/docket-exports/submission")
    assert response.status_code == 200, response.text
    sheet = openpyxl.load_workbook(BytesIO(response.content)).active
    assert sheet.max_row == 2
    headers = [c.value for c in sheet[1]]
    assert all(label in headers for label in ["报送事项", "报送单位", "描述与要求", "备注"])
    student_id = cp.applicant.get("/api/submissions/my").json()[0]["student_id"]
    rejected = cp.b.client.delete(f"/api/students/{student_id}")
    assert rejected.status_code == 400 and "报送盖章" in rejected.text
    assert cp.applicant.delete(f"/api/submissions/{rid}").status_code == 200
    assert cp.applicant.get("/api/submissions/my").json() == []
    assert len(cp.applicant.get("/api/certificates/my").json()) == 1


def test_legacy_certificate_kind_migration(tmp_path, monkeypatch):
    from app import database_migrate
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE certificate_requests (id INTEGER PRIMARY KEY, title TEXT)"))
        conn.execute(text("INSERT INTO certificate_requests (title) VALUES ('旧证明')"))
    monkeypatch.setattr(database_migrate, "engine", engine)
    database_migrate._migrate_document_kind()
    database_migrate._migrate_document_kind()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT title, kind FROM certificate_requests")).all() == [("旧证明", "certificate")]
    engine.dispose()


def test_submission_reaches_student_detail_and_personal_pdf(cp):
    from test_student_pdf_data import _pdf_text
    rid = submit(cp)
    sid = cp.applicant.get('/api/submissions/my').json()[0]['student_id']
    response = cp.b.client.get(f'/api/workspace/student/{sid}/submitted')
    assert response.status_code == 200, response.text
    rows = [row for row in response.json() if row['type'] == 'submission']
    assert len(rows) == 1 and rows[0]['id'] == rid
    assert rows[0]['type_name'] == '报送盖章'
    assert rows[0]['detail_url'] == '/submission?tab=record'
    exported = _pdf_text(cp.b, APPLICANT, '丙', sections=['dockets'])
    assert '报送盖章' in exported and '竞赛报名材料盖章' in exported
    other = _pdf_text(cp.b, CLASSMATE, '丁', sections=['dockets'])
    assert '竞赛报名材料盖章' not in other
