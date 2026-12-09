"""滚动二维码：码按时间窗签名，不逐轮落库；领取的资格只写一次。"""
import base64
import hashlib
import hmac
import secrets
from datetime import datetime
from fastapi import HTTPException
from ..config import resolve_session_secret
from ..models.checkin import CheckinReceipt, CheckinTarget
from .checkin_service import checkin_status, arrival_status, CHECKIN_ONGOING


def frame_number(checkin, now):
    anchor = checkin.start_at or checkin.created_at
    return int((now - anchor).total_seconds() // checkin.qr_interval)


def sign_frame(checkin, now):
    payload = f'{checkin.id}:{checkin.qr_version}:{frame_number(checkin, now)}'
    signature = hmac.new(resolve_session_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f'{payload}:{signature}'.encode()).decode()


def validate_frame(checkin, token, now):
    if checkin.mode != 'rolling' or checkin_status(checkin, now) != CHECKIN_ONGOING or not arrival_status(checkin, now):
        raise HTTPException(400, '当前不接受新的扫码资格')
    try:
        payload, signature = base64.urlsafe_b64decode(token.encode()).decode().rsplit(':', 1)
        cid, version, number = payload.split(':')
        current = frame_number(checkin, now)
        expected = hmac.new(resolve_session_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
        valid = hmac.compare_digest(signature, expected) and cid == str(checkin.id) and version == str(checkin.qr_version) and int(number) >= 0 and int(number) in (current, current - 1)
    except (ValueError, UnicodeError, OverflowError):
        valid = False
    if not valid:
        raise HTTPException(400, '二维码已过期或无效，请扫描现场最新二维码')


def cookie_name(checkin):
    return f'checkin_receipt_{checkin.id}'


def rolling_receipt(db, request, checkin, student_no):
    key = request.cookies.get(cookie_name(checkin), '')
    if not key:
        return None
    row = db.get(CheckinReceipt, key)
    if not row or row.checkin_id != checkin.id:
        return None
    if row.student_no and row.student_no != student_no:
        return None
    if student_no and not row.student_no:
        target = db.query(CheckinTarget.id).filter_by(checkin_id=checkin.id, student_no=student_no).first()
        if not target:
            return None
        db.query(CheckinReceipt).filter(CheckinReceipt.id == key, CheckinReceipt.student_no.is_(None)).update({CheckinReceipt.student_no: student_no}, synchronize_session=False)
        db.commit()
        db.refresh(row)
        if row.student_no != student_no:
            return None
    return row.arrived_at


def create_receipt(db, checkin, student_no, now):
    # 凭证随机串仅通过 HttpOnly Cookie 返回，不放入分享链接。
    row = CheckinReceipt(id=secrets.token_urlsafe(32), checkin_id=checkin.id, student_no=student_no or None, arrived_at=now)
    db.add(row)
    db.commit()
    return row.id
