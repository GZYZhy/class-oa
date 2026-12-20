"""仅在独立演示目录中创建截图数据，不连接生产数据库。"""

import os, sys, json
from pathlib import Path
from datetime import datetime, timedelta
import httpx

ROOT = Path(os.environ.get("SCREENSHOT_DIR", "/tmp/class-oa-shots")).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{ROOT}/demo.db"
for key in [
    "PHOTO_DIR",
    "LEAVE_DIR",
    "EV_PASS_DIR",
    "CERT_ATTACH_DIR",
    "CERT_RESULT_DIR",
    "FEEDBACK_DIR",
    "RESOURCE_DIR",
    "NOTICE_ATTACH_DIR",
    "ANNOUNCEMENT_DIR",
    "COLLECTION_FILE_DIR",
    "EXPORT_DIR",
]:
    os.environ[key] = str(ROOT / key.lower())
    Path(os.environ[key]).mkdir(exist_ok=True)
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "backend"))
REPO = Path(__file__).resolve().parents[2]
c = httpx.Client(base_url="http://127.0.0.1:8189", timeout=30)
names = ["林知远", "陈书宁", "周亦安", "许清禾", "沈星辰", "陆思齐", "江予白", "顾南乔"]
people = [(f"2026000{i + 1}", name, f"01{i + 1:04d}") for i, name in enumerate(names)]
import sqlite3

with sqlite3.connect(ROOT / "demo.db") as connection:
    initialized = (
        connection.execute(
            "SELECT count(*) FROM users WHERE is_bootstrap=0"
        ).fetchone()[0]
        > 0
    )
if not initialized:
    r = c.post("/api/auth/login", json={"student_no": "admin", "password": "Demo2026"})
    assert r.status_code == 200, r.text
    for i, (no, name, tail) in enumerate(people):
        r = c.post(
            "/api/students",
            json={
                "student_no": no,
                "name": name,
                "id_card": "110101200601" + tail,
                "gender": "男" if i % 2 == 0 else "女",
                "dormitory": f"学苑{i % 2 + 1}号楼{301 + i // 2}",
                "class_position": "班长" if i == 0 else "学习委员" if i == 1 else "无",
                "political_status": "共青团员",
            },
        )
        assert r.status_code == 200, r.text
    assert (
        c.post("/api/setup/finish", json={"admin_student_no": people[0][0]}).status_code
        == 200
    )
from app.database import SessionLocal
from app.models import (
    User,
    Student,
    Notice,
    InboxMessage,
    Poll,
    PollTarget,
    PollQuestion,
    PollAnswer,
    Collection,
    CollectionTarget,
    CollectionQuestion,
    Checkin,
    CheckinTarget,
    AttendanceRecord,
    AttendanceItem,
    GradeTest,
    GradeSubject,
    GradeItem,
    Schedule,
    LeaveRequest,
    EvPassRequest,
    CertificateRequest,
    ChangeRequest,
    ArchiveViewRequest,
    SignPhotoRequest,
    ExportRequest,
    Feedback,
    Announcement,
    ResourceCategory,
    Resource,
    AboutSettings,
    RuntimeSetting,
)
from app.models.poll import PollBallotConfig, PollBallotCandidate
from app.models.collection import CollectionSubmission, CollectionAnswer
from app.models.schedule import ScheduleAttendanceLink
import pymupdf, openpyxl, shutil

font_candidates = (
    [Path(os.environ["SCREENSHOT_FONT"])]
    if os.environ.get("SCREENSHOT_FONT")
    else [
        Path("/System/Library/Fonts/Supplemental/Songti.ttc"),
        Path("/Library/Fonts/Arial Unicode.ttf"),
        REPO / "backend/assets/fonts/NotoSerifSC-Regular.ttf",
    ]
)
font = next((p for p in font_candidates if p.exists()), None)
if not font:
    raise RuntimeError(
        "请通过 SCREENSHOT_FONT 指定支持中文的字体，演示 PDF 需要嵌入字体"
    )
pdf = pymupdf.open()
page = pdf.new_page()
page.insert_font(fontname="demo", fontfile=str(font))
page.insert_text((60, 90), "在读证明（演示材料）", fontname="demo", fontsize=20)
page.insert_text(
    (60, 145),
    "兹证明陈书宁为本班学生。本文件仅用于操作手册截图。",
    fontname="demo",
    fontsize=12,
)
pdf.subset_fonts()
pdf.save(ROOT / "sample.pdf", deflate=True)
for folder in [
    "leave_dir",
    "ev_pass_dir",
    "cert_attach_dir",
    "cert_result_dir",
    "feedback_dir",
    "resource_dir",
    "announcement_dir",
]:
    shutil.copyfile(ROOT / "sample.pdf", ROOT / folder / "sample.pdf")
photo = next((REPO / "frontend/public").glob("logo*.png"), None)
if not photo:
    photo = next((REPO / "frontend/public").rglob("*.png"))
shutil.copyfile(photo, ROOT / "photo_dir/demo.png")
now = datetime.now().replace(microsecond=0)
day = now.date()
admin = people[0][0]
student = people[1][0]
db = SessionLocal()


def add(cls, **values):
    obj = cls(**{k: v for k, v in values.items() if hasattr(cls, k)})
    db.add(obj)
    db.flush()
    return obj


students = db.query(Student).order_by(Student.id).all()
for i, s in enumerate(students):
    s.gaokao_photo = "demo.png"
    s.id_photo = "demo.png"
    s.school_status = "正常"
    s.remark = "学习态度认真，积极参与班级活动。" if i == 1 else ""
for u in db.query(User):
    u.must_change_password = False
    if u.student_no == people[2][0]:
        u.role = "committee"
for i, title in enumerate(
    [
        "关于近期班级事务的提示",
        "关于参加大学英语等级考试的通知",
        "学习经验交流会安排",
        "本周晚自习教室安排",
        "班级志愿服务报名通知",
        "课程复习资料更新提醒",
        "冬季校园安全温馨提示",
        "班级主题团日活动安排",
        "期末复习互助小组报名",
        "关于核对个人档案信息的通知",
        "班级读书分享活动通知",
        "关于本周班会的通知",
    ]
):
    add(
        Notice,
        title=title,
        content="## 活动安排\n\n请同学们及时查看并按要求办理。\n\n- 时间：本周五下午\n- 地点：教学楼 A201\n- 提示：提前准备所需材料。",
        publish_date=day - timedelta(days=i),
        publisher=names[0],
        created_by_no=admin,
    )
for i, s in enumerate(students):
    add(
        InboxMessage,
        student_no=s.student_no,
        title="关于学习经验交流会的通知",
        body="本周五在教学楼 A201 举办学习经验交流会，请及时查看活动安排。",
        page="/notices?id=1",
        topic="notice:1",
    )
    add(
        InboxMessage,
        student_no=s.student_no,
        title="证明开具申请待处理",
        body="申请材料已收到，可在办件记录查看办理进度。",
        page="/certificate",
    )
for i in range(3):
    poll = add(
        Poll,
        title=["班级活动时间征集", "班委候选人表决", "班级读书分享主题投票"][i],
        description="请结合个人安排进行选择。",
        mode="ballot" if i == 1 else "vote",
        anonymous=i == 1,
        start_at=now - timedelta(days=2),
        end_at=now + timedelta(days=5),
        creator_no=admin,
        creator_name=names[0],
        notify_on_start=False,
        results_published_at=now if i == 2 else None,
    )
    for s in students:
        add(PollTarget, poll_id=poll.id, student_no=s.student_no, student_name=s.name)
    if i == 1:
        add(
            PollBallotConfig,
            poll_id=poll.id,
            org_name="演示班级委员会",
            ballot_title="班级委员选举票",
            max_winners=2,
            instructions="请在候选人姓名下方作出选择。",
        )
        for j, name in enumerate(names[:4]):
            add(PollBallotCandidate, poll_id=poll.id, sort=j, name=name)
    else:
        q = add(
            PollQuestion,
            poll_id=poll.id,
            sort=0,
            title="你更方便参加哪个时间段？",
            qtype="single",
            required=True,
            options=json.dumps(["周五下午", "周六上午", "周日下午"]),
        )
        for j, s in enumerate(students[2:]):
            add(
                PollAnswer,
                poll_id=poll.id,
                question_id=q.id,
                student_no=s.student_no,
                choices=json.dumps([j % 3]),
            )
collect = add(
    Collection,
    title="班级活动报名与需求收集",
    description="请填写活动报名信息，可上传相关材料。",
    start_at=now - timedelta(days=1),
    end_at=now + timedelta(days=5),
    creator_no=admin,
    creator_name=names[0],
    submit_quota=1,
    response_count=3,
    notify_on_start=False,
)
for s in students:
    add(
        CollectionTarget,
        collection_id=collect.id,
        student_no=s.student_no,
        student_name=s.name,
    )
questions = []
for j, (title, qtype) in enumerate(
    [("参加意向", "single"), ("活动建议", "long_text"), ("满意程度", "rating")]
):
    questions.append(
        add(
            CollectionQuestion,
            collection_id=collect.id,
            sort=j,
            title=title,
            qtype=qtype,
            required=True,
            options=json.dumps(["参加", "待定"]) if j == 0 else "[]",
        )
    )
for j, s in enumerate(students[2:5]):
    sub = add(
        CollectionSubmission,
        collection_id=collect.id,
        student_no=s.student_no,
        seq_no=1,
        duration_seconds=42 + j * 8,
    )
    for k, q in enumerate(questions):
        add(
            CollectionAnswer,
            collection_id=collect.id,
            submission_id=sub.id,
            question_id=q.id,
            choices="[0]" if k == 0 else "[]",
            text_value="希望增加交流环节" if k == 1 else "",
            rating_value=4 if k == 2 else None,
        )
for i in range(3):
    check = add(
        Checkin,
        code=f"demo-checkin-{i + 1}",
        mode="rolling" if i == 1 else "fixed",
        title=["晚自习签到", "班会签到", "活动补签"][i],
        remark="请到场后完成签到，遵守活动安排。",
        created_by_no=admin,
        created_by_name=names[0],
        start_at=now - timedelta(minutes=40),
        end_at=now + timedelta(hours=6) if i < 2 else now - timedelta(minutes=8),
        grace_minutes=5,
        late_minutes=60 if i == 2 else 5,
        qr_interval=30,
        require_photo=False,
        require_location=False,
        notify_on_start=False,
    )
    for j, s in enumerate(students):
        add(
            CheckinTarget,
            checkin_id=check.id,
            student_no=s.student_no,
            student_name=s.name,
            signed_at=now - timedelta(minutes=5) if j >= 2 else None,
        )
for i in range(6):
    rec = add(
        AttendanceRecord,
        call_date=day - timedelta(days=i),
        scope="全班",
        scope_label_snapshot="全班",
        called_at=now - timedelta(days=i),
        remark=f"晚自习考勤 {i + 1}",
        operator_no=admin,
        operator_name=names[0],
    )
    for j, s in enumerate(students):
        add(
            AttendanceItem,
            record_id=rec.id,
            student_no=s.student_no,
            student_name=s.name,
            status=["present", "late", "leave", "absent"][j % 4],
        )
for i in range(3):
    test = add(
        GradeTest,
        name=["阶段测验", "高等数学期中考试", "课程学习情况测评"][i],
        tested_at=day - timedelta(days=i * 10),
        remark="计分科目与通过制分别记录，不合计总分。",
        creator_no=admin,
        creator_name=names[0],
    )
    for j, (subject, mode, full) in enumerate(
        [
            ("高等数学", "score", 150),
            ("大学英语", "score", 100),
            ("计算机基础", "pass_fail", 100),
        ]
    ):
        sub = add(
            GradeSubject,
            test_id=test.id,
            name=subject,
            sort=j,
            mode=mode,
            full_score=full,
        )
        for k, s in enumerate(students):
            add(
                GradeItem,
                test_id=test.id,
                subject_id=sub.id,
                student_no=s.student_no,
                student_name=s.name,
                score=(full - 10 - k * 5 if mode == "score" else None),
                mark="通过" if mode == "pass_fail" else None,
            )
for s in students:
    for i, (title, hour) in enumerate(
        [("高等数学", 8), ("大学英语", 10), ("晚自习", 18)]
    ):
        event = add(
            Schedule,
            student_id=s.id,
            title=title,
            start_time=now.replace(hour=hour, minute=0),
            end_time=now.replace(hour=hour + 1, minute=30),
            location="教学楼 A201",
            description="请提前准备课程材料。",
            repeat_type="weekly",
            repeat_end_date=day + timedelta(days=90),
            source_series_id=f"demo-course-{i}",
            source_type="personal",
        )
        if i == 2 and s.id == students[0].id:
            add(
                ScheduleAttendanceLink,
                schedule_id=event.id,
                schedule_series_id=event.source_series_id,
                instance_date=day,
                checkin_id=1,
            )
for status in ["pending", "approved", "correcting", "rejected"]:
    for cls, extra in [
        (
            LeaveRequest,
            dict(
                leave_type="事假",
                start_at=now + timedelta(days=1),
                end_at=now + timedelta(days=1, hours=3),
                reason="参加校外志愿服务活动",
                proof_file="sample.pdf",
                proof_original_name="活动证明.pdf",
            ),
        ),
        (
            EvPassRequest,
            dict(
                brand="校园出行牌",
                plate_number="演示A001",
                license_file="sample.pdf",
                license_original_name="行驶证.pdf",
            ),
        ),
        (
            CertificateRequest,
            dict(
                title="在读证明",
                recipient="学生事务服务中心",
                content="申请开具在读证明，用于参加社会实践活动。",
                attachments=json.dumps(
                    [{"file": "sample.pdf", "name": "证明范本.pdf", "size": 5000}]
                ),
                results=json.dumps(
                    [{"file": "sample.pdf", "name": "在读证明.pdf", "size": 5000}]
                )
                if status == "approved"
                else "[]",
            ),
        ),
    ]:
        add(
            cls,
            student_id=students[1].id,
            student_no=student,
            student_name=names[1],
            status=status,
            created_at=now - timedelta(days=1),
            reviewer_name=names[0] if status != "pending" else None,
            reviewer_no=admin if status != "pending" else None,
            reviewed_at=now if status != "pending" else None,
            reject_reason="请核对材料后重新申请" if status == "rejected" else "",
            correction_reason="请补充清晰材料" if status == "correcting" else "",
            **extra,
        )
add(
    ChangeRequest,
    student_id=students[1].id,
    student_no=student,
    student_name=names[1],
    changes=json.dumps({"dormitory": "学苑1号楼302", "phone": "13800000000"}),
    status="pending",
)
for cls in [ArchiveViewRequest, SignPhotoRequest]:
    add(
        cls,
        student_id=students[1].id,
        student_no=student,
        student_name=names[1],
        applicant_no=people[2][0],
        applicant_name=names[2],
        status="pending",
    )
add(
    ExportRequest,
    student_id=students[2].id,
    student_no=people[2][0],
    student_name=names[2],
    export_type="excel_list",
    scope_type="all",
    fields=json.dumps(["student_no", "name", "gender", "dormitory"]),
    scope_param="{}",
    reason="用于核对班级活动名单",
    status="pending",
)
add(
    Feedback,
    student_id=students[1].id,
    student_no=student,
    student_name=names[1],
    title="关于班级复习互助的建议",
    content="建议安排每周一次的集中答疑和学习经验交流。",
    status="replied",
    reply_content="感谢建议，我们将结合课程安排开展复习互助。",
    reply_name=names[0],
    reply_no=admin,
    reply_at=now,
)
add(
    Announcement,
    title="班级事务办理流程说明",
    doc_number="演示班字〔2026〕1号",
    publish_date=day,
    file_path="/api/announcements/file/sample.pdf",
    file_name="班级事务办理流程.pdf",
    publisher=names[0],
    is_public=True,
)
if not db.query(ResourceCategory).filter_by(name="学习资料").first():
    add(ResourceCategory, name="学习资料", sort_order=1)
add(
    Resource,
    name="期末复习参考资料",
    file_name="sample.pdf",
    original_name="复习参考.pdf",
    category="学习资料",
    sort_order=1,
)
# 旧版默认资料也提供有效演示文件，分享和下载不会落到缺失文件。
from docx import Document

for resource in db.query(Resource):
    target = ROOT / "resource_dir" / resource.file_name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        continue
    if target.suffix == ".docx":
        document = Document()
        document.add_heading("演示申请表", 0)
        document.add_paragraph("本文件仅供操作手册截图使用，不含真实个人信息。")
        document.save(target)
    elif target.suffix == ".xlsx":
        workbook = openpyxl.Workbook()
        workbook.active.append(["学号", "姓名"])
        for no, name, _ in people:
            workbook.active.append([no, name])
        workbook.save(target)
    elif target.suffix == ".png":
        shutil.copyfile(photo, target)
    else:
        shutil.copyfile(ROOT / "sample.pdf", target)
about = db.query(AboutSettings).first()
if about:
    about.intro_enabled = True
    about.intro_markdown = (
        "## 我们的班级\n\n勤学、互助、笃行。这里展示班级介绍、组织成员与服务信息。"
    )
    about.roster_enabled = True
for key, value in [
    ("footer_uptime_enabled", "true"),
    ("footer_visits_enabled", "true"),
    ("site_started_at", "2026-09-01 08:00:00"),
]:
    existing = db.query(RuntimeSetting).filter_by(key=key).first()
    if existing:
        existing.value = value
    else:
        add(RuntimeSetting, key=key, value=value)
db.commit()
db.close()

# 用业务接口创建并登记电子名单，历史页展示真实修改记录。
demo_login = c.post("/api/auth/login", json={"student_no": people[0][0], "password": people[0][2]})
demo_login.raise_for_status()
checklist_title = "评奖材料收取"
existing_checklists = c.get("/api/checklists", params={"keyword": checklist_title})
existing_checklists.raise_for_status()
if not existing_checklists.json()["items"]:
    created = c.post("/api/checklists", json={
        "title": checklist_title,
        "description": "请核对原件后登记，复印件统一收齐。",
        "targets": [no for no, _, _ in people],
        "columns": [
            {"title": "申请表", "kind": "check", "description": "纸质原件，一式两份"},
            {"title": "成绩单", "kind": "check", "description": "须加盖学院公章"},
            {"title": "补充说明", "kind": "text", "description": "记录材料的交接情况"},
        ],
        "manager_nos": [people[2][0]],
    })
    created.raise_for_status()
    sheet = created.json()
    cell_map = {(cell["member_id"], cell["column_id"]): cell for cell in sheet["cells"]}
    changes = []
    for row, member in enumerate(sheet["members"]):
        for col, column in enumerate(sheet["columns"]):
            cell = cell_map[(member["id"], column["id"])]
            if col == 2 and row in (0, 2):
                values = {"status": "done", "text": "已交学院办公室", "note": "与纸质申请表一并交接"}
            elif col == 1 and row == 3:
                values = {"status": "na"}
            elif col < 2 and (row + col) % 3 != 1:
                values = {"status": "done"}
            else:
                continue
            changes.append({"id": cell["id"], "version": cell["version"], **values})
    updated = c.patch(f'/api/checklists/{sheet["id"]}/cells', json={"cells": changes})
    updated.raise_for_status()

for filename, headers, rows in [
    (
        "attendance.xlsx",
        ["学号", "姓名", f"{day}晚自习"],
        [[no, name, "到"] for no, name, _ in people],
    ),
    (
        "students.xlsx",
        ["学号", "姓名", "性别", "宿舍"],
        [["20260009", "秦知夏", "女", "学苑2号楼305"]],
    ),
    (
        "grades.xlsx",
        ["学号", "姓名", "高等数学", "大学英语"],
        [[no, name, 85 + i, 90 - i] for i, (no, name, _) in enumerate(people)],
    ),
]:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    wb.save(ROOT / filename)
(ROOT / "people.json").write_text(json.dumps(people, ensure_ascii=False))
print("演示环境就绪：8位虚构学生、12条通知、办件/考勤/成绩/日程/投票/收集")
