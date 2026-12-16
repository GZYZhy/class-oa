"""滚动码时窗、访客绑定与固定入口隔离。"""
from datetime import datetime, timedelta
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from app.services import rolling_checkin_service as rolling
from tests.test_checkins import _world, _create, _login, _sign, _as_admin, PEOPLE

@pytest.mark.parametrize('interval',[20,30,45])
def test_current_previous_only(monkeypatch, interval):
    monkeypatch.setattr(rolling,'resolve_session_secret',lambda:'rolling-test-secret')
    start=datetime(2026,12,9,17)
    event=SimpleNamespace(id=7,mode='rolling',qr_version=1,qr_interval=interval,start_at=start,created_at=start,
        end_at=start+timedelta(hours=1),closed_at=None,finalized_at=None,paused_at=None,grace_minutes=5,late_minutes=2)
    token=rolling.sign_frame(event,start)
    rolling.validate_frame(event,token,start+timedelta(seconds=interval))
    rolling.validate_frame(event,token,start+timedelta(seconds=2*interval,microseconds=-1))
    for at in (start-timedelta(microseconds=1),start+timedelta(seconds=2*interval)):
        with pytest.raises(HTTPException): rolling.validate_frame(event,token,at)
    for bad in ('!!!',token[:-3]+'abc',rolling.sign_frame(event,start+timedelta(seconds=2*interval))):
        with pytest.raises(HTTPException): rolling.validate_frame(event,bad,start)
    event.qr_version+=1
    with pytest.raises(HTTPException): rolling.validate_frame(event,token,start)
    token=rolling.sign_frame(event,start+timedelta(hours=1,minutes=7))
    rolling.validate_frame(event,token,start+timedelta(hours=1,minutes=7))
    with pytest.raises(HTTPException): rolling.validate_frame(event,token,start+timedelta(hours=1,minutes=7,microseconds=1))


def test_rolling_claim_binding_and_resume(backend):
    b=_world(backend,'rolling.db',SESSION_SECRET_KEY='rolling-api-secret')
    event=_create(b,[no for no,_ in PEOPLE[:3]],mode='rolling',qr_interval=20,grace_minutes=5,late_minutes=2)
    root=f"/api/checkins/{event['id']}"
    public=f"/api/checkins/public/{event['code']}"
    qr=b.client.get(root+'/qr')
    assert qr.status_code==200,qr.text
    assert qr.headers['cache-control']=='no-store'
    assert qr.json()['remark']==event['remark']
    assert qr.json()['end_at']==event['end_at']
    assert qr.json()['close_at']==event['close_at']
    assert not qr.json()['require_photo']
    from urllib.parse import urlparse,parse_qs
    token=parse_qs(urlparse(qr.json()['link']).query)['qr'][0]
    assert b.rows('SELECT count(*) FROM checkin_receipts')[0][0]==0
    b.logout()
    assert b.client.get(root+'/qr').status_code in (401,403)
    fixed=b.client.get(public).json()
    assert fixed['scan_required'] and not fixed['can_sign']
    claimed=b.client.post(public+'/claim',json={'token':token})
    assert claimed.status_code==200,claimed.text
    assert not claimed.json()['scan_required']
    stamp=b.rows('SELECT arrived_at FROM checkin_receipts')[0][0]
    assert b.client.post(public+'/claim',json={'token':token}).status_code==200
    assert b.rows('SELECT count(*) FROM checkin_receipts')[0][0]==1
    assert b.rows('SELECT arrived_at FROM checkin_receipts')[0][0]==stamp
    _login(b,PEOPLE[0][0])
    mine=b.client.get(public).json()
    assert mine['can_sign']
    assert b.rows('SELECT student_no FROM checkin_receipts')[0][0]==PEOPLE[0][0]
    _login(b,PEOPLE[1][0])
    assert not b.client.get(public).json()['can_sign']
    assert _sign(b,event['code']).status_code==400
    _as_admin(b)
    assert b.client.post(root+'/pause').status_code==200
    assert not b.client.get(root+'/qr').json()['link']
    assert b.client.post(public+'/claim',json={'token':token}).status_code==400
    assert b.client.post(root+'/resume').status_code==200
    assert b.client.post(public+'/claim',json={'token':token}).status_code==400
    # 已经验证并绑定的个人资格不因恢复换码而重置。
    _login(b,PEOPLE[0][0])
    assert b.client.get(public).json()['can_sign']
    assert _sign(b,event['code']).status_code==200
    _as_admin(b)
    assert b.client.delete(root).status_code==200
    assert b.rows('SELECT count(*) FROM checkin_receipts')[0][0]==0


def test_rolling_scan_qualification_stays_valid_through_present_window(backend):
    """扫码后过了 5 分钟弱网保护、但仍在记到时段内，不应该突然变成“签到已经结束”"""
    from urllib.parse import urlparse, parse_qs

    b = _world(backend, 'rolling-present-long.db', SESSION_SECRET_KEY='rolling-api-secret')
    event = _create(b, [PEOPLE[0][0]], mode='rolling', qr_interval=30,
                    grace_minutes=5, late_minutes=5)
    root = f"/api/checkins/{event['id']}"
    public = f"/api/checkins/public/{event['code']}"
    token = parse_qs(urlparse(b.client.get(root + '/qr').json()['link']).query)['qr'][0]
    _login(b, PEOPLE[0][0])
    assert b.client.post(public + '/claim', json={'token': token}).status_code == 200

    now = datetime.now()
    b.run(
        'UPDATE checkins SET start_at=?, end_at=?, grace_minutes=5, late_minutes=5 WHERE id=?',
        (now - timedelta(minutes=20)).isoformat(' '),
        (now + timedelta(minutes=10)).isoformat(' '),
        event['id'],
    )
    b.run('UPDATE checkin_receipts SET arrived_at=?',
          (now - timedelta(minutes=6)).isoformat(' '))

    current = b.client.get(public).json()
    assert current['can_sign'] and current['sign_status'] == 'present'
    r = _sign(b, event['code'])
    assert r.status_code == 200, r.text
    assert r.json()['my_status'] == 'present'


def test_rolling_expired_receipt_late_continuation_and_manual_priority(backend):
    b=_world(backend,'rolling-late.db',SESSION_SECRET_KEY='rolling-api-secret')
    event=_create(b,[no for no,_ in PEOPLE[:3]],mode='rolling',grace_minutes=5,late_minutes=2)
    root=f"/api/checkins/{event['id']}"
    public=f"/api/checkins/public/{event['code']}"
    from urllib.parse import urlparse,parse_qs
    token=parse_qs(urlparse(b.client.get(root+'/qr').json()['link']).query)['qr'][0]
    _login(b,PEOPLE[0][0])
    assert b.client.post(public+'/claim',json={'token':token}).status_code==200
    now=datetime.now()
    b.run('UPDATE checkins SET end_at=? WHERE id=?',(now-timedelta(minutes=6)).isoformat(' '),event['id'])
    b.run('UPDATE checkin_receipts SET arrived_at=?',(now-timedelta(minutes=6)).isoformat(' '))
    current=b.client.get(public).json()
    assert current['can_sign'] and current['sign_status']=='late'
    assert _sign(b,event['code']).json()['my_status']=='late'
    # 新学生在迟到期取得资格，人工结算并改为请假后，受保护提交不能覆盖人工结果。
    _as_admin(b)
    token=parse_qs(urlparse(b.client.get(root+'/qr').json()['link']).query)['qr'][0]
    _login(b,PEOPLE[1][0])
    assert b.client.post(public+'/claim',json={'token':token}).status_code==200
    _as_admin(b)
    assert b.client.post(root+'/close').status_code==200
    rid=b.rows('SELECT attendance_record_id FROM checkins WHERE id=?',event['id'])[0][0]
    changed=b.client.patch(f'/api/attendance/{rid}/items/{PEOPLE[1][0]}',json={'status':'leave'})
    assert changed.status_code==200,changed.text
    _login(b,PEOPLE[1][0])
    result=_sign(b,event['code'])
    assert result.status_code==200,result.text
    assert result.json()['my_status']=='leave'
    assert b.rows('SELECT status FROM attendance_items WHERE record_id=? AND student_no=?',rid,PEOPLE[1][0])[0][0]=='leave'


def test_expired_rolling_receipt_cannot_extend_beyond_late_close(backend):
    b=_world(backend,'rolling-expired.db',SESSION_SECRET_KEY='rolling-api-secret')
    event=_create(b,[PEOPLE[0][0]],mode='rolling',grace_minutes=5,late_minutes=2)
    root=f"/api/checkins/{event['id']}"
    public=f"/api/checkins/public/{event['code']}"
    from urllib.parse import urlparse,parse_qs
    token=parse_qs(urlparse(b.client.get(root+'/qr').json()['link']).query)['qr'][0]
    _login(b,PEOPLE[0][0])
    assert b.client.post(public+'/claim',json={'token':token}).status_code==200
    old=datetime.now()-timedelta(minutes=8)
    b.run('UPDATE checkins SET end_at=? WHERE id=?',old.isoformat(' '),event['id'])
    b.run('UPDATE checkin_receipts SET arrived_at=?',old.isoformat(' '))
    assert not b.client.get(public).json()['can_sign']
    assert b.client.post(public+'/claim',json={'token':token}).status_code==400
    assert _sign(b,event['code']).status_code==400
    assert b.rows('SELECT status FROM attendance_items')[0][0]=='absent'
