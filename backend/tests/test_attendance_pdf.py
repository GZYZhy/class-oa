"""管理员考勤签字 PDF：权限、当前状态、签字、版本和既有水印接入。"""
import re


from tests.pdf_inspection import read_pdf
from conftest import png_bytes
from test_certificate_api import cp, ADMIN, CM, APPLICANT, CLASSMATE


def seed(cp):
    b = cp.b
    b.run("INSERT INTO attendance_records (id,call_date,called_at,scope,remark,operator_no) VALUES (1,'2026-01-01','2026-01-02 12:00:00','全班','志愿服务活动',?)", CM)
    for no, name, status in [(ADMIN, '甲', 'present'), (CM, '乙', 'late'), (APPLICANT, '丙', 'absent'), (CLASSMATE, '丁', 'leave')]:
        b.run("INSERT INTO attendance_items (record_id,student_no,student_name,status) VALUES (1,?,?,?)", no, name, status)
    b.run("INSERT INTO leave_requests (student_no,leave_type,start_at,end_at,status) VALUES (?,'病假','2026-01-02 00:00:00','2026-01-03 00:00:00','approved')", CLASSMATE)
    photos = b.db.parent / 'photos'
    photos.mkdir(exist_ok=True)
    (photos / 'sign.png').write_bytes(png_bytes())
    for no in (ADMIN, CM, APPLICANT, CLASSMATE):
        b.run("UPDATE students SET sign_photo='sign.png' WHERE student_no=?", no)
    return b


def pdf_info(response):
    assert response.status_code == 200, response.text
    doc = read_pdf(response.content)
    text = ''.join(page.get_text() for page in doc)
    code = re.search(r'[RH][0-9A-Z]{3}-[0-9A-Z]{4}-[0-9A-Z]{4}', text).group()
    return doc, text, code


def test_admin_only_preview_download_lookup_and_status_versions(cp):
    b = seed(cp)
    for client in (cp.cm, cp.applicant, cp.classmate):
        for suffix in ('', '?download=1'):
            assert client.get('/api/attendance/1/pdf' + suffix).status_code == 403
    doc, text, code = pdf_info(b.client.get('/api/attendance/1/pdf'))
    assert '2026-01-02' in text
    assert '志愿服务活动签到记录' in text and '病假' in text and '-' in text
    assert '出勤情况统计' in text
    for part in ('应到人数', '实到人数', '请假人数', '出勤率', '备注', '4', '2', '1', '50.0%'):
        assert part in text, part
    # 两个出勤状态各印一次，缺席和请假即便有签字也不能印。
    assert len(doc[0].get_image_info()) == 2
    for client in (cp.cm, cp.applicant):
        for path in ('/api/admin/code-lookup', '/api/admin/code-lookup/pdf'):
            assert client.get(path, params={'code': code}).status_code == 403
    lookup = b.client.get('/api/admin/code-lookup', params={'code': code})
    assert lookup.status_code == 200, lookup.text
    assert not lookup.json()['outdated']
    b.run("UPDATE attendance_items SET status='present' WHERE record_id=1 AND student_no=?", APPLICANT)
    current = b.client.get('/api/admin/code-lookup', params={'code': code}).json()
    assert current['outdated'] and current['current_code'] != code
    assert any('丙' in change and '无应答' in change for change in current['changes'])
    _, _, next_code = pdf_info(b.client.get('/api/admin/code-lookup/pdf', params={'code': code}))
    assert next_code == current['current_code']
    # 有效签字图替换也形成新版本，不会悄悄沿用旧码。
    from PIL import Image
    Image.new('RGB', (80, 24), (60, 80, 120)).save(b.db.parent / 'photos' / 'sign.png')
    changed = b.client.get('/api/admin/code-lookup', params={'code': next_code}).json()
    assert changed['outdated'] and any('签字图' in c for c in changed['changes'])


def test_missing_signature_blank_watermark_logs_and_deletion(cp):
    from app.services import extract_watermark, parse_watermark_token
    b = seed(cp)
    b.run("UPDATE students SET sign_photo=NULL WHERE student_no=?", CM)
    r = b.client.get('/api/attendance/1/pdf')
    doc, _, code = pdf_info(r)
    assert len(doc[0].get_image_info()) == 1
    token = parse_watermark_token(extract_watermark(r.content))
    assert token['source'] == 'att' and token['file_id'] == 1 and token['user_no'] == ADMIN
    traced = b.client.post('/api/admin/file-access-logs/extract', files={'file': ('记录.pdf', r.content, 'application/pdf')})
    assert traced.status_code == 200, traced.text
    assert traced.json()['source_type'] == 'attendance_sheet'
    assert traced.json()['log_matched'] and traced.json()['action'] == 'view'
    r = b.client.get('/api/attendance/1/pdf?download=1')
    assert r.status_code == 200 and r.headers['content-disposition'].startswith('attachment;')
    assert b.rows("SELECT action FROM file_access_logs WHERE source='attendance_sheet' ORDER BY id") == [('view',), ('download',)]
    assert b.client.delete('/api/attendance/1').status_code == 200
    assert b.client.get('/api/admin/code-lookup', params={'code': code}).status_code == 404
    assert b.rows("SELECT count(*) FROM material_versions WHERE kind='attendance_sheet'")[0][0] == 0


def test_checkin_uses_deadline_and_current_corrected_attendance(cp):
    b = seed(cp)
    b.run("INSERT INTO checkins (id,code,title,created_by_no,created_at,end_at,closed_at,finalized_at,attendance_record_id) VALUES (1,'example','晚自习',?,'2026-01-01 08:00:00','2026-01-03 23:00:00','2026-01-02 12:00:00','2026-01-02 12:00:00',1)", CM)
    for no in (ADMIN, CM, APPLICANT, CLASSMATE):
        b.run("INSERT INTO checkin_targets (checkin_id,student_no,student_name,signed_at) VALUES (1,?,?,'2026-01-02 11:00:00')", no, no)
    for client in (cp.cm, cp.applicant):
        for suffix in ('', '?download=1'):
            assert client.get('/api/checkins/1/pdf' + suffix).status_code == 403
    doc, text, code = pdf_info(b.client.get('/api/checkins/1/pdf'))
    assert '2026-01-03' in text and '晚自习签到记录' in text
    assert len(doc[0].get_image_info()) == 2  # signed_at 不得覆盖修正后的无应答/请假
    assert code.startswith('H')
    b.run("UPDATE attendance_items SET status='late' WHERE student_no=?", APPLICANT)
    current = b.client.get('/api/admin/code-lookup', params={'code': code}).json()
    assert current['outdated'] and any('无应答' in c and '迟到' in c for c in current['changes'])


def test_many_students_and_long_names_stay_inside_pages():
    from app.services.attendance_pdf_service import render_sheet
    items = [{'student_no': f'26102030{i:03}', 'student_name': '阿依古丽麦麦提', 'mark': '（病假）', 'status': 'leave', 'sign_digest': ''} for i in range(65)]
    snapshot = {'title': '长名单活动', 'activity_date': '2026-12-20', 'export_date': '2099-12-31', 'items': items}
    doc = read_pdf(render_sheet(snapshot, {}, 'R000-1234-5678'))
    assert len(doc) >= 2
    text = ''.join(p.get_text() for p in doc)
    assert '2099-12-31' not in text, '页面不再显示导出日期'
    assert '出勤情况统计' in text
    for item in items:
        assert text.count(item['student_no']) == 1
    for page in doc:
        assert 'R000-1234-5678' in page.get_text()
        boxes = [line["bbox"] for line in page.text_lines]
        boxes.extend(image["bbox"] for image in page.get_image_info())
        for x0, y0, x1, y1 in boxes:
            assert x0 >= 20 and x1 <= page.rect.width - 20 and y0 >= 20 and y1 < page.rect.height


def test_ongoing_checkin_does_not_finalize_and_unsigned_leave(cp):
    from datetime import datetime, timedelta
    b = seed(cp)
    end = datetime.now() + timedelta(days=3)
    b.run("INSERT INTO checkins (id,code,title,created_at,end_at) VALUES (1,'ongoing','测试活动',?,?)", datetime.now().isoformat(' '), end.isoformat(' '))
    for no in (ADMIN, CM, CLASSMATE):
        b.run("INSERT INTO checkin_targets (checkin_id,student_no,student_name,signed_at) VALUES (1,?,?,?)", no, no, datetime.now().isoformat(' ') if no == ADMIN else None)
    b.run("UPDATE leave_requests SET start_at=?,end_at=?", (end - timedelta(hours=1)).isoformat(' '), (end + timedelta(hours=1)).isoformat(' '))
    doc, text, _ = pdf_info(b.client.get('/api/checkins/1/pdf'))
    assert len(doc[0].get_image_info()) == 1 and '病假' in text and '-' in text
    assert b.rows('SELECT finalized_at,attendance_record_id FROM checkins WHERE id=1') == [(None, None)]
