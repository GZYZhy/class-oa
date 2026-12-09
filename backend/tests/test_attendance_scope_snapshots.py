"""历史范围迁移只判断一次；新签到按发布时的名单确定。"""

from datetime import datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Student, AttendanceRecord, AttendanceItem, Checkin, CheckinTarget
from app import database_migrate as migration


def test_historical_scopes_are_filled_once(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(
            [
                Student(student_no="1", political_status="共青团员"),
                Student(student_no="2"),
            ]
        )
        db.add_all(
            [
                AttendanceRecord(id=1, scope="导入"),
                AttendanceRecord(id=2, scope="导入"),
                AttendanceRecord(id=3, scope="共青团员"),
            ]
        )
        db.add_all(
            [
                AttendanceItem(record_id=1, student_no="1", status="present"),
                AttendanceItem(record_id=1, student_no="2", status="absent"),
                AttendanceItem(record_id=2, student_no="1", status="present"),
            ]
        )
        db.add(
            Checkin(
                id=1, code="snapshot", title="自习", end_at=datetime(2026, 12, 9, 18)
            )
        )
        db.add(CheckinTarget(checkin_id=1, student_no="1", student_name="甲"))
        db.commit()
    monkeypatch.setattr(migration, "engine", engine)
    migration._backfill_attendance_scopes()
    with Session(engine) as db:
        assert [
            db.get(AttendanceRecord, i).scope_label_snapshot for i in (1, 2, 3)
        ] == ["全班", "1人", "团员"]
        assert db.get(Checkin, 1).scope_label_snapshot == "团员"
        db.add(Student(student_no="3", political_status="共青团员"))
        db.commit()
    migration._backfill_attendance_scopes()
    with Session(engine) as db:
        assert db.get(AttendanceRecord, 1).scope_label_snapshot == "全班"
        assert db.get(AttendanceRecord, 1).class_size_at_import == 2
        assert db.get(Checkin, 1).scope_label_snapshot == "团员"
    engine.dispose()
