"""补充选票、代理请假及登录二次验证演示场景，仅修改截图演示库。"""

import os, sys
from pathlib import Path
from datetime import datetime, timedelta

root = Path(os.environ.get("SCREENSHOT_DIR", "/tmp/class-oa-shots")).resolve()
os.chdir(root)
os.environ["DATABASE_URL"] = f"sqlite:///{root}/demo.db"
sys.path.insert(0, str(root / "backend"))
from app.database import SessionLocal
from app.models import User, Student, LeaveRequest, Poll, PollTarget
from app.models.poll import (
    PollBallotConfig,
    PollBallotCandidate,
    PollBallotSubmission,
    PollBallotMark,
)
from app.models.collection import CollectionAnswer

with SessionLocal() as db:
    now = datetime.now()
    students = db.query(Student).order_by(Student.id).all()
    poll = db.query(Poll).filter_by(title="班级委员选举（已公布结果）").first()
    if not poll:
        poll = Poll(
            title="班级委员选举（已公布结果）",
            mode="ballot",
            anonymous=True,
            description="本次选举已结束，可查看票数和计票报告。",
            start_at=now - timedelta(days=2),
            end_at=now - timedelta(hours=2),
            closed_at=now - timedelta(hours=2),
            results_published_at=now - timedelta(hours=1),
            creator_no="20260001",
            creator_name="林知远",
            notify_on_start=False,
        )
        db.add(poll)
        db.flush()
        db.add(
            PollBallotConfig(
                poll_id=poll.id,
                org_name="演示班级委员会",
                ballot_title="班级委员选举票",
                max_winners=2,
                instructions="请核对候选人并选择表决意见。",
            )
        )
        candidates = []
        for i, s in enumerate(students[:4]):
            cand = PollBallotCandidate(poll_id=poll.id, sort=i, name=s.name)
            db.add(cand)
            db.flush()
            candidates.append(cand)
        for s in students:
            db.add(
                PollTarget(
                    poll_id=poll.id, student_no=s.student_no, student_name=s.name
                )
            )
        for s in students[2:6]:
            sub = PollBallotSubmission(
                poll_id=poll.id,
                student_no=s.student_no,
                student_name=s.name,
                agree_count=2,
                is_valid=True,
                ballot_date=now.date().isoformat(),
            )
            db.add(sub)
            db.flush()
            for i, cand in enumerate(candidates):
                db.add(
                    PollBallotMark(
                        poll_id=poll.id,
                        submission_id=sub.id,
                        candidate_id=cand.id,
                        candidate_name=cand.name,
                        mark="agree" if i < 2 else "abstain",
                    )
                )
    if not db.query(LeaveRequest).filter_by(batch_no="demo-leave-batch").first():
        for s in students[1:4]:
            db.add(
                LeaveRequest(
                    student_id=s.id,
                    student_no=s.student_no,
                    student_name=s.name,
                    leave_type="公假",
                    start_at=now + timedelta(days=1),
                    end_at=now + timedelta(days=1, hours=3),
                    reason="参加校内志愿服务活动",
                    batch_no="demo-leave-batch",
                    proxy_by_no="20260003",
                    proxy_by_name="周亦安",
                    status="accepted",
                    proof_file="sample.pdf",
                    proof_original_name="活动安排.pdf",
                )
            )
    db.query(User).filter_by(student_no="20260008").update(
        {"two_factor_method": "totp", "totp_secret": "JBSWY3DPEHPK3PXP"}
    )
    for row in db.query(CollectionAnswer).filter(CollectionAnswer.question_id == 3):
        row.rating = 4
    db.commit()
    print("专门流程演示数据就绪，已结束选票ID", poll.id)
