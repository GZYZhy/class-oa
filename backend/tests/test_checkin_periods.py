"""签到新时段的边界与弱网资格：使用固定时钟，不等待真实分钟流逝。"""
from datetime import datetime, timedelta
from types import SimpleNamespace
import pytest
from starlette.requests import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Checkin, CheckinTarget, AttendanceItem
from app.services.checkin_service import arrival_status, checkin_status, closing_time, protection_until, finalize_due, qualify
from app.api import checkins as api
from tests.test_checkins import _world, _create, _login, _sign, _upload_photo, _open_token, PEOPLE

END = datetime(2026, 12, 9, 17, 50)


def checkin(grace=5, late=5):
    return SimpleNamespace(id=1, end_at=END, grace_minutes=grace, late_minutes=late,
                           closed_at=None, finalized_at=None, start_at=None, paused_at=None)


@pytest.mark.parametrize('minute,expected', [(53,'present'),(55,'present'),(57,'late'),(60,'late'),(61,None)])
def test_user_timeline(minute, expected):
    assert arrival_status(checkin(), END.replace(minute=0) + timedelta(minutes=minute)) == expected


@pytest.mark.parametrize('grace,late,minute,expected', [(0,0,50,None),(5,0,53,'present'),(0,5,53,'late'),(5,0,56,None),(0,5,56,None)])
def test_independent_periods_and_legacy_boundary(grace, late, minute, expected):
    assert arrival_status(checkin(grace, late), END.replace(minute=minute)) == expected


@pytest.mark.parametrize('opened,submitted,expected', [('17:55','17:58','present'),('18:00','18:03','late'),('17:55','18:01',None),('18:00','18:06',None)])
def test_open_receipt_protection_survives_upload_and_boundary(monkeypatch, opened, submitted, expected):
    monkeypatch.setattr(api, 'resolve_session_secret', lambda: 'period-unit-secret')
    event = checkin()
    at = lambda text: datetime.fromisoformat('2026-12-09 '+text)
    token = api._open_token(event, 'student', at(opened))
    request = Request({'type':'http', 'headers':[(b'cookie', f'checkin_open_1={token}'.encode())]})
    accepted = api._accepted_qualification(None, request, event, 'student', at(submitted))
    assert (accepted.status if accepted else None) == expected
    # 上传凭证不依赖 Cookie 仍然保留最初资格。
    empty = Request({'type':'http','headers':[]})
    accepted_upload = api._accepted_qualification(None, empty, event, 'student', at(submitted), qualify(event, at(opened), at(submitted)))
    assert (accepted_upload.status if accepted_upload else None) == expected


def test_forged_and_wrong_account_cannot_gain_present(monkeypatch):
    monkeypatch.setattr(api, 'resolve_session_secret', lambda: 'period-unit-secret')
    token = api._open_token(checkin(), 'other', END)
    request = Request({'type':'http','headers':[(b'cookie', f'checkin_open_1={token}'.encode())]})
    accepted = api._accepted_qualification(None, request, checkin(), 'student', END+timedelta(minutes=7))
    assert accepted.status == 'late'


def test_late_period_defers_settlement_and_keeps_late_result():
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        event = Checkin(code='period', title='时段测试', end_at=END, grace_minutes=5, late_minutes=5)
        db.add(event); db.flush()
        for no, signed in [('present','present'),('late','late'),('absent',None)]:
            db.add(CheckinTarget(checkin_id=event.id, student_no=no, student_name=no,
                signed_at=END if signed else None, attendance_status=signed or 'present'))
        db.commit()
        finalize_due(db, END+timedelta(minutes=7))
        assert event.finalized_at is None
        finalize_due(db, END+timedelta(minutes=10))
        assert event.finalized_at is None  # 最后时刻仍可进入
        finalize_due(db, END+timedelta(minutes=10, microseconds=1))
        db.refresh(event)
        assert event.finalized_at == END+timedelta(minutes=10)
        rows = db.query(AttendanceItem).filter_by(record_id=event.attendance_record_id).all()
        assert {r.student_no:r.status for r in rows} == {'present':'present','late':'late','absent':'absent'}
    engine.dispose()


def test_early_close_does_not_add_configured_periods():
    event = checkin()
    event.closed_at = END-timedelta(minutes=1)
    assert closing_time(event) == event.closed_at
    assert arrival_status(event, END) is None
    assert protection_until(event, END-timedelta(minutes=2)) == END+timedelta(minutes=3)


def test_api_preserves_present_receipt_and_reports_late_before_settlement(backend):
    secret = 'period-api-secret'
    b = _world(backend, 'periods.db', SESSION_SECRET_KEY=secret)
    event = _create(b, [no for no,_ in PEOPLE[:3]], require_photo=True, grace_minutes=5, late_minutes=5)
    end = datetime.now()-timedelta(minutes=7)
    b.run('UPDATE checkins SET end_at=? WHERE id=?', end.isoformat(' '),event['id'])
    _login(b, PEOPLE[0][0])
    opened = end+timedelta(minutes=5)
    token = _open_token(secret,event['id'],opened,PEOPLE[0][0])
    b.client.cookies.set(f"checkin_open_{event['id']}",token,path='/api/checkins')
    refreshed = b.client.get(f"/api/checkins/public/{event['code']}")
    assert refreshed.json()['sign_status'] == 'present'
    assert 'checkin_open_' not in refreshed.headers.get('set-cookie', '')  # 刷新不能把原本到场改成迟到
    photo = _upload_photo(b,event['code'])
    result = _sign(b,event['code'],photo_token=photo)
    assert result.status_code == 200,result.text
    assert result.json()['my_status'] == 'present'
    assert result.json()['arrival_at'] is not None
    assert result.json()['status'] == 'ongoing'
    _login(b, PEOPLE[1][0])
    photo = _upload_photo(b,event['code'])
    result = _sign(b,event['code'],photo_token=photo)
    assert result.status_code == 200,result.text
    assert result.json()['my_status'] == 'late'
    mine = b.client.get('/api/attendance/mine').json()
    assert any(item['status'] == 'late' for item in mine['items'])
    # 通过公开结果之外的真实记录检查，避免仅前端文字发生变化。
    assert b.rows('SELECT attendance_status FROM checkin_targets WHERE checkin_id=? AND student_no=?',event['id'],PEOPLE[1][0])[0][0] == 'late'
    assert not b.rows('SELECT finalized_at FROM checkins WHERE id=?',event['id'])[0][0]

    from io import BytesIO
    from zipfile import ZipFile
    from openpyxl import load_workbook
    from tests.test_checkins import _as_admin
    _as_admin(b)
    exported = b.client.get(f"/api/attendance/checkin/{event['id']}/export")
    assert exported.status_code == 200, exported.text
    with ZipFile(BytesIO(exported.content)) as archive:
        workbook = load_workbook(BytesIO(archive.read('签到明细.xlsx')))
        assert any('迟到' in row for row in workbook.active.iter_rows(values_only=True))
    # 最终关闭后，保留真实迟到；未参与者结算为无应答。
    b.run('UPDATE checkins SET end_at=? WHERE id=?',(datetime.now()-timedelta(minutes=11)).isoformat(' '),event['id'])
    detail = b.client.get(f"/api/checkins/{event['id']}").json()
    statuses = {row['student_no']:row['status'] for row in detail['targets']}
    assert statuses == {PEOPLE[0][0]:'present', PEOPLE[1][0]:'late', PEOPLE[2][0]:'absent'}


def test_old_database_migration_is_idempotent(monkeypatch):
    from sqlalchemy import text
    from app import database_migrate as migrations
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO checkins (id,code,title,end_at) VALUES (1,'old','旧签到','2026-12-09 17:50:00')"))
        conn.execute(text("INSERT INTO checkin_targets (id,checkin_id,student_no,signed_at) VALUES (1,1,'old','2026-12-09 17:49:00')"))
        conn.execute(text("INSERT INTO attendance_records (id,scope) VALUES (1,'导入')"))
        for table,column,_ in migrations.CHECKIN_PERIOD_COLUMNS:
            conn.execute(text(f'ALTER TABLE {table} DROP COLUMN {column}'))
    monkeypatch.setattr(migrations,'engine',engine)
    migrations._migrate_checkin_periods()
    migrations._migrate_checkin_periods()
    with engine.connect() as conn:
        assert conn.execute(text('SELECT grace_minutes,late_minutes,mode,qr_interval,qr_version FROM checkins')).one() == (0,0,'fixed',30,1)
        assert conn.execute(text('SELECT arrival_at,attendance_status FROM checkin_targets')).one() == (None,'present')
        assert conn.execute(text('SELECT class_size_at_import FROM attendance_records')).scalar() is None
        # 老签到升级后标记为已通知，避免后台巡检补发历史结果通知
        notified = conn.execute(text('SELECT arrived_notified_at, ended_notified_at FROM checkins WHERE id=1')).one()
        assert notified[0] is not None and notified[1] is not None
    engine.dispose()


def test_boundary_request_keeps_qualification_if_lazy_settlement_races(monkeypatch):
    monkeypatch.setattr(api, 'resolve_session_secret', lambda: 'period-unit-secret')
    event = checkin()
    event.finalized_at = closing_time(event)
    request = Request({'type':'http','headers':[]})
    at_boundary = END+timedelta(minutes=10)
    assert api._accepted_qualification(None,request,event,'student',at_boundary).arrived_at == at_boundary
    assert api._accepted_qualification(None,request,event,'student',at_boundary+timedelta(microseconds=1)) is None


@pytest.mark.parametrize('grace,late,opened,submitted,expected', [
    (5,5,'17:50','17:57','late'),(5,5,'17:50','18:00:01',None),
    (5,2,'17:50','17:56','late'),(5,2,'17:50','17:57:01',None),
    (5,2,'17:54','17:58','present'),(5,2,'17:56','18:00','late'),
    (5,2,'17:56','18:01','late'),(5,2,'17:56','18:01:01',None),
])
def test_own_protection_and_late_continuation(grace,late,opened,submitted,expected):
    at = lambda value: datetime.fromisoformat('2026-12-09 '+value)
    result = qualify(checkin(grace,late),at(opened),at(submitted))
    assert (result.status if result else None) == expected


def test_before_start_never_provides_a_protected_receipt():
    event = checkin()
    event.start_at = END-timedelta(minutes=10)
    assert qualify(event,event.start_at-timedelta(seconds=1),event.start_at+timedelta(seconds=1)) is None
