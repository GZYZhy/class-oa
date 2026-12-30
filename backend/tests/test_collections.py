"""投票收集的回归：七种题型、每人多份、竞争名额、匿名、删除、导出、开始提醒

    cd backend && python -m pytest tests/test_collections.py -q

重点盯：
1. 一人多份与全局竞争名额（删除后释放）；
2. 必答/选答和每种题型的服务端校验；
3. 匿名只隐藏身份，不隐藏「谁还没填」；
4. 管理员才能删答卷；
5. 开始提醒只在到点发一次，改开始时间跟着新时间走（通过直接调调度器 tick 验证）。
"""

from datetime import datetime, timedelta
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from conftest import pdf_bytes, png_bytes

PW = "initpass123"
ADMIN = "2024000001"
ADMIN_PW = "010001"
CREATOR = "2024000002"
CREATOR_PW = "010002"
VOTER = "2024000003"
VOTER_PW = "010003"
OTHER = "2024000004"
OTHER_PW = "010004"
THIRD = "2024000005"
THIRD_PW = "010005"

PEOPLE = [
    (CREATOR, "学生02", CREATOR_PW),
    (VOTER, "学生03", VOTER_PW),
    (OTHER, "学生04", OTHER_PW),
    (THIRD, "学生05", THIRD_PW),
]
PNG = png_bytes()
# 附件题用：后端只看后缀和大小，不解析内容
PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< >>\n%%EOF\n"
# 真 PDF（能解析）：验水印用得上，上面那个 stub 走的是兜底
PDF_REAL = pdf_bytes("Sample Attachment")


def _world(backend, db_name):
    # 关掉后台开始提醒线程，提醒由用例自己调 tick，结果才确定
    b = backend(
        db=db_name, BOOTSTRAP_PASSWORD=PW, START_NOTIFY_SCHEDULER="0"
    )
    assert b.login(password=PW).status_code == 200

    r = b.client.post("/api/students", json={
        "student_no": ADMIN, "name": "甲", "id_card": "110101200501010001",
    })
    assert r.status_code < 300, r.text
    for no, name, pw in PEOPLE:
        r = b.client.post("/api/students", json={
            "student_no": no, "name": name,
            "id_card": f"11010120050101{no[-4:]}",
        })
        assert r.status_code < 300, r.text

    assert b.client.post("/api/setup/finish", json={"admin_student_no": ADMIN}).status_code == 200
    # 初始化完成后先以管理员登录，才能给发起人提权
    b.logout()
    assert b.login(student_no=ADMIN, password=ADMIN_PW).status_code == 200
    # 出卷人是班委，管理员是另一个人
    assert b.client.put(f"/api/admin/users/{CREATOR}/role", json={"role": "committee"}).status_code < 300
    b.logout()
    assert b.login(student_no=CREATOR, password=CREATOR_PW).status_code == 200
    return b


@pytest.fixture
def cb(backend):
    return _world(backend, "collections.db")


def _login(b, student_no, password):
    b.logout()
    assert b.login(student_no=student_no, password=password).status_code == 200


def _stamp(hours):
    return (datetime.now() + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")


def _q(qtype, title="题目", *, required=True, options=None, max_choices=None):
    return {
        "title": title,
        "qtype": qtype,
        "required": required,
        "options": options or [],
        "max_choices": max_choices,
    }


def _body(**kw):
    payload = {
        "title": "收集测试",
        "description": "说明",
        "anonymous": False,
        "start_at": _stamp(-1),
        "end_at": _stamp(3),
        "notify_on_start": True,
        "submit_quota": 1,
        "max_responses": 0,
        "targets": [VOTER],
        "questions": [_q("short_text", "姓名")],
    }
    payload.update(kw)
    return payload


def _create(b, **kw):
    r = b.client.post("/api/collections", json=_body(**kw))
    assert r.status_code < 300, r.text
    return r.json()


def _submit(b, collection_id, answers, duration=None):
    payload = {"answers": answers}
    if duration is not None:
        payload["duration_seconds"] = duration
    return b.client.post(f"/api/collections/{collection_id}/responses", json=payload)


def _poll_body(**kw):
    payload = {
        "title": "投票测试",
        "description": "",
        "anonymous": False,
        "start_at": _stamp(1),
        "end_at": _stamp(3),
        "notify_on_start": True,
        "targets": [VOTER],
        "questions": [{
            "title": "选一个", "multiple": False, "max_choices": 1,
            "options": ["甲", "乙"],
        }],
    }
    payload.update(kw)
    return payload


def _tick(b):
    """在测试进程里对测试库跑一轮开始提醒（后台线程被关掉了）"""
    from app.services import start_notify_service as sns

    engine = create_engine(f"sqlite:///{b.db}")
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        return sns.tick(now=datetime.now(), db=db)
    finally:
        db.close()


def _inbox_count(b, student_no):
    return b.rows(
        "SELECT COUNT(*) FROM inbox_messages WHERE student_no = ?", student_no
    )[0][0]


def test_answer_duration_is_recorded_and_summarized(cb):
    """答卷用时：提交时带上秒数，列表逐份可见，统计给平均/中位数/范围"""
    collection = _create(cb, submit_quota=2)
    cid = collection["id"]
    qid = collection["questions"][0]["id"]

    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "第一份"}], duration=30).status_code == 200
    assert _submit(cb, cid, [{"question_id": qid, "text": "第二份"}], duration=90).status_code == 200
    # 超出 24 小时的异常值由 schema 挡掉
    assert _submit(cb, cid, [{"question_id": qid, "text": "第三份"}], duration=86401).status_code == 422

    _login(cb, CREATOR, CREATOR_PW)
    items = cb.client.get(f"/api/collections/{cid}/responses").json()["items"]
    assert [item["duration_seconds"] for item in items] == [30, 90]

    stats = cb.client.get(f"/api/collections/{cid}/statistics").json()
    assert stats["duration"] == {
        "count": 2,
        "average_seconds": 60,
        "median_seconds": 60,
        "min_seconds": 30,
        "max_seconds": 90,
    }


def test_statistics_returns_question_description(cb):
    """统计接口带回题目说明（多行 Markdown），与填写页共用前端渲染；没写说明时为空串"""
    description = "请按以下格式填写：\n\n- 第一项\n- **第二项**"
    with_desc = _q("short_text", "带说明的题", required=False)
    with_desc["description"] = description
    collection = _create(cb, questions=[with_desc, _q("short_text", "普通题", required=False)])
    cid = collection["id"]
    qid, plain_qid = [q["id"] for q in collection["questions"]]

    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "回答"}]).status_code == 200

    _login(cb, CREATOR, CREATOR_PW)
    stats = cb.client.get(f"/api/collections/{cid}/statistics").json()
    items = {item["question_id"]: item for item in stats["items"]}
    assert items[qid]["description"] == description
    assert items[plain_qid]["description"] == ""


def test_admin_can_submit_on_behalf_of_a_target(cb):
    """管理员补录：答卷归目标同学，配额按目标同学算，并写操作日志"""
    collection = _create(cb)
    cid = collection["id"]
    qid = collection["questions"][0]["id"]

    _login(cb, ADMIN, ADMIN_PW)
    r = cb.client.post(
        f"/api/collections/{cid}/responses",
        json={
            "answers": [{"question_id": qid, "text": "管理员补录"}],
            "on_behalf_of": VOTER,
        },
    )
    assert r.status_code == 200, r.text

    rows = cb.rows(
        "SELECT student_no FROM collection_submissions WHERE collection_id = ?", cid
    )
    assert rows == [(VOTER,)]

    responses = cb.client.get(f"/api/collections/{cid}/responses").json()
    assert responses["total"] == 1
    assert responses["items"][0]["student_no"] == VOTER
    assert responses["items"][0]["student_name"] == "学生03"

    action, target, detail = cb.rows(
        "SELECT action, target, detail FROM operation_logs ORDER BY id DESC LIMIT 1"
    )[0]
    assert action == "补录答卷"
    assert "委托" not in target  # 标题是「收集测试」
    assert VOTER in detail

    # 目标同学的配额已满，不能再补录第二份
    r = cb.client.post(
        f"/api/collections/{cid}/responses",
        json={
            "answers": [{"question_id": qid, "text": "第二份"}],
            "on_behalf_of": VOTER,
        },
    )
    assert r.status_code == 400
    assert "填满" in r.json()["detail"]

    # 不在范围内的同学不能补录
    r = cb.client.post(
        f"/api/collections/{cid}/responses",
        json={
            "answers": [{"question_id": qid, "text": "越界"}],
            "on_behalf_of": OTHER,
        },
    )
    assert r.status_code == 400
    assert "不在本次收集" in r.json()["detail"]

    # 普通学生不能使用补录字段
    _login(cb, VOTER, VOTER_PW)
    r = cb.client.post(
        f"/api/collections/{cid}/responses",
        json={
            "answers": [{"question_id": qid, "text": "冒充"}],
            "on_behalf_of": OTHER,
        },
    )
    assert r.status_code == 403


def test_admin_can_proxy_for_frozen_student(cb):
    """冻结只拦学生本人登录，不拦管理员补录"""
    collection = _create(cb)
    cid = collection["id"]
    qid = collection["questions"][0]["id"]
    cb.run("UPDATE users SET is_frozen = 1 WHERE student_no = ?", VOTER)

    _login(cb, ADMIN, ADMIN_PW)
    r = cb.client.post(
        f"/api/collections/{cid}/responses",
        json={
            "answers": [{"question_id": qid, "text": "冻结同学由管理员补录"}],
            "on_behalf_of": VOTER,
        },
    )
    assert r.status_code == 200, r.text
    assert cb.rows(
        "SELECT student_no FROM collection_submissions WHERE collection_id = ?", cid
    ) == [(VOTER,)]


def test_admin_can_backfill_after_collection_closed(cb):
    """收集结束后管理员仍可补录，普通学生不能填写或上传；补录同样写日志"""
    collection = _create(cb, questions=[_q("image", "上传证明")])
    cid = collection["id"]
    qid = collection["questions"][0]["id"]
    assert cb.client.post(f"/api/collections/{cid}/close").status_code == 200

    _login(cb, VOTER, VOTER_PW)
    r = _submit(cb, cid, [{"question_id": qid, "files": ["stub"]}])
    assert r.status_code == 400
    assert "结束" in r.json()["detail"]
    upload = cb.client.post(
        f"/api/collections/{cid}/files",
        files={"file": ("普通.png", PNG, "image/png")},
    )
    assert upload.status_code == 400
    assert "不能上传" in upload.json()["detail"]

    _login(cb, ADMIN, ADMIN_PW)
    upload = cb.client.post(
        f"/api/collections/{cid}/files",
        files={"file": ("补录.png", PNG, "image/png")},
        data={"student_no": VOTER},
    )
    assert upload.status_code == 200, upload.text
    token = upload.json()["token"]
    r = cb.client.post(
        f"/api/collections/{cid}/responses",
        json={
            "answers": [{"question_id": qid, "files": [token]}],
            "on_behalf_of": VOTER,
        },
    )
    assert r.status_code == 200, r.text
    item = cb.client.get(f"/api/collections/{cid}/responses").json()["items"][0]
    assert item["student_no"] == VOTER
    assert item["answers"][0]["files"][0]["original"] == "补录.png"
    action = cb.rows(
        "SELECT action FROM operation_logs ORDER BY id DESC LIMIT 1"
    )[0][0]
    assert action == "补录答卷"


def test_admin_uploading_image_for_target_uses_target_token(cb):
    """补录含图片的收集：图片凭证必须绑目标学生，提交时才认"""
    collection = _create(
        cb,
        questions=[_q("image", "上传证明")],
    )
    cid = collection["id"]
    qid = collection["questions"][0]["id"]
    _login(cb, ADMIN, ADMIN_PW)

    upload = cb.client.post(
        f"/api/collections/{cid}/files",
        files={"file": ("补录.png", PNG, "image/png")},
        data={"student_no": VOTER},
    )
    assert upload.status_code == 200, upload.text
    token = upload.json()["token"]

    r = cb.client.post(
        f"/api/collections/{cid}/responses",
        json={
            "answers": [{"question_id": qid, "files": [token]}],
            "on_behalf_of": VOTER,
        },
    )
    assert r.status_code == 200, r.text
    item = cb.client.get(f"/api/collections/{cid}/responses").json()["items"][0]
    assert item["student_no"] == VOTER
    assert item["answers"][0]["files"][0]["original"] == "补录.png"


# ---------- 七种题型 ----------

def test_create_submit_all_question_types_and_export(cb):
    collection = _create(
        cb,
        questions=[
            _q("single", "单选", options=["甲", "乙"]),
            _q("multiple", "多选", options=["甲", "乙", "丙"], max_choices=2),
            _q("short_text", "短文本"),
            _q("long_text", "长文本", required=False),
            _q("image", "图片", required=False),
            _q("file", "附件", required=False),
            _q("rating", "评分"),
        ],
    )
    cid = collection["id"]
    assert collection["share_token"].startswith(f"{cid}.")
    assert collection["scope_label"] == "定向 1 人"
    assert collection["submit_quota"] == 1

    # 游客看公开信息：有标题/范围/份数，没有题目
    cb.logout()
    info = cb.client.get(f"/api/collections/share/{collection['share_token']}/info")
    assert info.status_code == 200, info.text
    data = info.json()
    assert data["title"] == "收集测试" and data["in_scope"] is False
    assert data["questions"] == []
    assert data["submit_quota"] == 1
    assert data["start_at"] and data["end_at"]

    # 范围内的人上传图片与附件、提交七种答案
    _login(cb, VOTER, VOTER_PW)
    upload = cb.client.post(
        f"/api/collections/{cid}/files",
        files={"file": ("证明.png", PNG, "image/png")},
    )
    assert upload.status_code == 200, upload.text
    token = upload.json()["token"]
    attach = cb.client.post(
        f"/api/collections/{cid}/files",
        data={"kind": "file"},
        files={"file": ("材料.pdf", PDF_REAL, "application/pdf")},
    )
    assert attach.status_code == 200, attach.text
    attach_token = attach.json()["token"]

    r = _submit(cb, cid, [
        {"question_id": collection["questions"][0]["id"], "choices": [1]},
        {"question_id": collection["questions"][1]["id"], "choices": [0, 2]},
        {"question_id": collection["questions"][2]["id"], "text": "张三"},
        {"question_id": collection["questions"][3]["id"], "text": "一段长文本"},
        {"question_id": collection["questions"][4]["id"], "files": [token]},
        {"question_id": collection["questions"][5]["id"], "files": [attach_token]},
        {"question_id": collection["questions"][6]["id"], "rating": 4},
    ], duration=95)
    assert r.status_code == 200, r.text
    assert r.json()["my_submitted_count"] == 1
    assert r.json()["can_submit"] is False

    # 提交后公开信息里我的进度正确，题目仍只在范围内下发
    data = cb.client.get(f"/api/collections/share/{collection['share_token']}/info").json()
    assert data["my_submitted_count"] == 1 and data["quota_reached"] is True
    assert len(data["questions"]) == 7

    # 发起人看答卷：按提交时间排序、姓名可读、答案齐全
    _login(cb, CREATOR, CREATOR_PW)
    responses = cb.client.get(f"/api/collections/{cid}/responses").json()
    assert responses["total"] == 1
    item = responses["items"][0]
    assert item["student_no"] == VOTER
    assert len(item["answers"]) == 7
    image_answer = next(a for a in item["answers"] if a["qtype"] == "image")
    assert image_answer["files"][0]["original"] == "证明.png"
    file = cb.client.get(
        f"/api/collections/{cid}/responses/{item['id']}/files/0"
    )
    assert file.status_code == 200
    assert file.headers["content-type"].startswith("image/")

    # 附件是 PDF：点开时盖水印（来源 col，file_id 指向收集本身），图片则原样
    from app.services import extract_watermark, parse_watermark_token

    attach_file = cb.client.get(
        f"/api/collections/{cid}/responses/{item['id']}/files/1"
    )
    assert attach_file.status_code == 200
    parsed = parse_watermark_token(extract_watermark(attach_file.content))
    assert parsed, "答卷附件里没找到水印"
    assert parsed["source"] == "col" and parsed["file_id"] == cid
    # 令牌记的是「取走这份的人」（这里是发起人），不是交卷的人
    assert parsed["user_no"] == CREATOR

    # 导出：有图片/附件 → zip（答卷.xlsx + 图片/ + 附件/），表和文件一起带走
    exported = cb.client.get(f"/api/collections/{cid}/responses/export")
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"] == "application/zip"
    bundle = ZipFile(BytesIO(exported.content))
    names = bundle.namelist()
    assert "答卷.xlsx" in names
    image_names = [name for name in names if name.startswith("图片/")]
    file_names = [name for name in names if name.startswith("附件/")]
    assert len(image_names) == 1 and len(file_names) == 1, names
    assert bundle.read(image_names[0]) == PNG, "包里的图片要和上传的字节一致"

    # 文件名是「学号_姓名_份数编号」，题号只在目录上，不在文件名里重复
    assert image_names[0].endswith("/2024000003_学生03_1.png"), image_names
    assert file_names[0].endswith("/2024000003_学生03_1.pdf"), file_names
    assert "第5题" in image_names[0].rsplit("/", 1)[0], "题号该留在目录上"
    assert "第6题" in file_names[0].rsplit("/", 1)[0]

    sheet = load_workbook(BytesIO(bundle.read("答卷.xlsx")))["答卷"]
    headers = [cell.value for cell in sheet[1]]
    assert "姓名" in headers and "学号" in headers
    assert "答题用时" in headers, "作答时间要能导出"
    assert headers[5:] == ["单选", "多选", "短文本", "长文本", "图片", "附件", "评分"]
    values = [cell.value for cell in sheet[2]]
    assert values[2] == "1分35秒", "95 秒要写成 1分35秒"
    assert values[5] == "B. 乙"
    assert values[6] == "A. 甲；C. 丙"
    assert values[7] == "张三" and values[8] == "一段长文本"
    # 单元格写的是压缩包内相对路径，解开就找得到文件
    assert values[9] == image_names[0] and values[10] == file_names[0]
    assert values[11] == 4


def test_export_attachment_naming(cb):
    """导出文件名：学号_姓名_份数编号

    题号只留在目录上，文件名里不再重复；同一题传了多个文件才补文件序号，
    一个人交多份时靠份数编号区分（取 seq_no，不是全表行号）。
    """
    collection = _create(cb, submit_quota=3, questions=[_q("file", "证明材料")])
    cid = collection["id"]
    qid = collection["questions"][0]["id"]

    _login(cb, VOTER, VOTER_PW)
    tokens = []
    for name in ("材料一.pdf", "材料二.pdf", "材料三.pdf"):
        r = cb.client.post(
            f"/api/collections/{cid}/files",
            data={"kind": "file"},
            files={"file": (name, PDF, "application/pdf")},
        )
        assert r.status_code == 200, r.text
        tokens.append(r.json()["token"])

    # 第 1 份只传一个文件；第 2 份同一题传两个
    r = _submit(cb, cid, [{"question_id": qid, "files": [tokens[0]]}])
    assert r.status_code == 200, r.text
    r = _submit(cb, cid, [{"question_id": qid, "files": [tokens[1], tokens[2]]}])
    assert r.status_code == 200, r.text

    _login(cb, CREATOR, CREATOR_PW)
    exported = cb.client.get(f"/api/collections/{cid}/responses/export")
    assert exported.status_code == 200, exported.text
    bundle = ZipFile(BytesIO(exported.content))
    names = sorted(n for n in bundle.namelist() if n.startswith("附件/"))
    assert names == [
        "附件/第1题_证明材料/2024000003_学生03_1.pdf",
        "附件/第1题_证明材料/2024000003_学生03_2_1.pdf",
        "附件/第1题_证明材料/2024000003_学生03_2_2.pdf",
    ], names


def test_confirm_question_respects_required(cb):
    """确认题：必答不勾不能交，选答不勾也能交；勾了记 choices=[0]"""
    collection = _create(cb, questions=[
        _q("confirm", "我确认以上信息真实", required=True),
    ])
    cid = collection["id"]
    qid = collection["questions"][0]["id"]
    optional = _create(cb, questions=[
        _q("confirm", "可选确认", required=False),
    ])
    od = optional["id"]
    oq = optional["questions"][0]["id"]

    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "choices": []}]).status_code == 400

    r = _submit(cb, cid, [{"question_id": qid, "choices": [0]}])
    assert r.status_code == 200, r.text

    _login(cb, VOTER, VOTER_PW)
    r = _submit(cb, od, [{"question_id": oq, "choices": []}])
    assert r.status_code == 200, r.text

    _login(cb, CREATOR, CREATOR_PW)
    stats = cb.client.get(f"/api/collections/{od}/statistics").json()
    item = next(row for row in stats["items"] if row["question_id"] == oq)
    assert item["qtype"] == "confirm" and item["confirm_count"] == 0


def test_file_question_limits(cb):
    """附件题：白名单外的类型不收；图片题的凭证交到附件题可以，反过来不行

    上传接口只按 kind 收，真正决定能不能交的是**提交时按题型再判一次** ——
    少了这一步，拿一张 pdf 的凭证就能交上图片题。
    """
    # quota 给够：下面要连交几次，别先撞在「已经填满」上
    # 图片题设成选答：后面要单独交附件题来验「最多 3 个」，别被必答挡在前面
    collection = _create(
        cb, submit_quota=5,
        questions=[_q("image", "图片", required=False), _q("file", "附件", required=False)],
    )
    cid = collection["id"]
    image_qid = collection["questions"][0]["id"]
    file_qid = collection["questions"][1]["id"]

    _login(cb, VOTER, VOTER_PW)
    # 附件题收 pdf，不收 exe
    r = cb.client.post(
        f"/api/collections/{cid}/files",
        data={"kind": "file"},
        files={"file": ("坏东西.exe", b"MZ", "application/octet-stream")},
    )
    assert r.status_code == 400
    pdf = cb.client.post(
        f"/api/collections/{cid}/files",
        data={"kind": "file"},
        files={"file": ("材料.pdf", PDF, "application/pdf")},
    )
    assert pdf.status_code == 200, pdf.text
    pdf_token = pdf.json()["token"]

    # pdf 的凭证交到图片题：拒
    r = _submit(cb, cid, [{"question_id": image_qid, "files": [pdf_token]}])
    assert r.status_code == 400
    assert "不支持" in r.json()["detail"]

    # 换成真正的图片交图片题，再把同一张图挂到附件题（图属于附件白名单）：过
    pic = cb.client.post(
        f"/api/collections/{cid}/files",
        files={"file": ("照片.png", PNG, "image/png")},
    )
    assert pic.status_code == 200, pic.text
    r = _submit(cb, cid, [
        {"question_id": image_qid, "files": [pic.json()["token"]]},
        {"question_id": file_qid, "files": [pdf_token]},
    ])
    assert r.status_code == 200, r.text

    # 超过 3 个：拒
    tokens = [
        cb.client.post(
            f"/api/collections/{cid}/files",
            data={"kind": "file"},
            files={"file": (f"材料{i}.pdf", PDF, "application/pdf")},
        ).json()["token"]
        for i in range(4)
    ]
    r = _submit(cb, cid, [{"question_id": file_qid, "files": tokens}])
    assert r.status_code == 400
    assert "最多 3 个附件" in r.json()["detail"]


# ---------- 配额 / 竞争 / 删除权限 ----------

def test_per_person_quota(cb):
    collection = _create(cb, submit_quota=2)
    cid = collection["id"]
    qid = collection["questions"][0]["id"]
    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "第一份"}]).status_code == 200
    assert _submit(cb, cid, [{"question_id": qid, "text": "第二份"}]).status_code == 200
    r = _submit(cb, cid, [{"question_id": qid, "text": "第三份"}])
    assert r.status_code == 400 and "最多填写 2 份" in r.json()["detail"]

    _login(cb, CREATOR, CREATOR_PW)
    row = cb.client.get("/api/collections").json()["items"][0]
    assert row["submitted_count"] == 2
    assert row["completed_count"] == 1
    assert row["my_submitted_count"] == 0


def test_pending_includes_self_but_remind_skips_self(cb):
    """发起人自己也在范围里时，未填名单要算上他；提醒仍然跳过本人"""
    collection = _create(cb, targets=[CREATOR, VOTER])
    cid = collection["id"]

    pending = cb.client.get(f"/api/collections/{cid}/pending").json()
    assert pending["total"] == 2
    by_no = {row["student_no"]: row for row in pending["items"]}
    assert by_no[CREATOR]["is_self"] is True
    assert by_no[VOTER]["is_self"] is False

    reminded = cb.client.post(f"/api/collections/{cid}/remind")
    assert reminded.status_code == 200, reminded.text
    assert reminded.json()["reminded"] == 1

    # 只有自己一个人在范围里：未填显示 1 人，但催填不会给自己发
    solo = _create(cb, targets=[CREATOR], title="只给自己填")
    solo_pending = cb.client.get(
        f"/api/collections/{solo['id']}/pending"
    ).json()
    assert solo_pending["total"] == 1
    assert solo_pending["items"][0]["is_self"] is True
    assert cb.client.post(
        f"/api/collections/{solo['id']}/remind"
    ).json()["reminded"] == 0


def test_remind_unfilled_and_partial_are_separate(cb):
    """「提醒未填」只催一份没交的；「提醒未填满」只催交过但没填满的"""
    collection = _create(cb, submit_quota=2, targets=[VOTER, OTHER])
    cid = collection["id"]
    qid = collection["questions"][0]["id"]

    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "交了一份"}]).status_code == 200

    _login(cb, CREATOR, CREATOR_PW)
    pending = cb.client.get(f"/api/collections/{cid}/pending").json()
    assert pending["total"] == 2
    assert pending["unfilled_count"] == 1  # OTHER
    assert pending["partial_count"] == 1  # VOTER
    by_no = {row["student_no"]: row for row in pending["items"]}
    assert by_no[OTHER]["unfilled"] is True
    assert by_no[VOTER]["unfilled"] is False

    r = cb.client.post(f"/api/collections/{cid}/remind", params={"scope": "unfilled"})
    assert r.status_code == 200, r.text
    assert r.json()["reminded"] == 1
    assert _inbox_count(cb, VOTER) == 0
    assert _inbox_count(cb, OTHER) == 1

    r = cb.client.post(f"/api/collections/{cid}/remind", params={"scope": "partial"})
    assert r.status_code == 200, r.text
    assert r.json()["reminded"] == 1
    assert _inbox_count(cb, VOTER) == 1
    assert _inbox_count(cb, OTHER) == 1

    # 匿名时行里不显示份数，但聚合计数和分组仍然按库里的真实份数算
    anonymous = _create(
        cb,
        anonymous=True,
        submit_quota=2,
        targets=[VOTER, OTHER],
        title="匿名分开提醒",
    )
    _login(cb, VOTER, VOTER_PW)
    assert _submit(
        cb, anonymous["id"], [{"question_id": anonymous["questions"][0]["id"], "text": "x"}]
    ).status_code == 200
    _login(cb, CREATOR, CREATOR_PW)
    rows = cb.client.get(f"/api/collections/{anonymous['id']}/pending").json()
    assert rows["unfilled_count"] == 1 and rows["partial_count"] == 1
    assert all(row["submitted_count"] is None for row in rows["items"])
    # 匿名不返回份数，但仍要给出「是否一份都没交」，前端复制未填名单靠它
    anon_by_no = {row["student_no"]: row for row in rows["items"]}
    assert anon_by_no[OTHER]["unfilled"] is True
    assert anon_by_no[VOTER]["unfilled"] is False


def test_collection_targets_only_for_managers(cb):
    """复用范围用的名单接口只给发起人/管理员"""
    collection = _create(cb)
    cid = collection["id"]

    own = cb.client.get(f"/api/collections/{cid}/targets")
    assert own.status_code == 200, own.text
    assert [row["student_no"] for row in own.json()["items"]] == [VOTER]

    _login(cb, VOTER, VOTER_PW)
    assert cb.client.get(f"/api/collections/{cid}/targets").status_code == 404

    _login(cb, ADMIN, ADMIN_PW)
    assert cb.client.get(f"/api/collections/{cid}/targets").status_code == 200


def test_competitive_cap_and_delete_releases_slot(cb):
    collection = _create(
        cb,
        max_responses=2, targets=[VOTER, OTHER, THIRD]
    )
    cid = collection["id"]
    qid = collection["questions"][0]["id"]

    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "a"}]).status_code == 200
    _login(cb, OTHER, OTHER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "b"}]).status_code == 200
    _login(cb, THIRD, THIRD_PW)
    r = _submit(cb, cid, [{"question_id": qid, "text": "c"}])
    assert r.status_code == 400 and "名额已满" in r.json()["detail"]

    # 发起人不能删答卷
    _login(cb, CREATOR, CREATOR_PW)
    responses = cb.client.get(f"/api/collections/{cid}/responses").json()
    first_id = responses["items"][0]["id"]
    assert cb.client.delete(f"/api/collections/{cid}/responses/{first_id}").status_code == 403

    # 管理员可以删；删完名额释放，第三个人能补上
    _login(cb, ADMIN, ADMIN_PW)
    deleted = cb.client.delete(f"/api/collections/{cid}/responses/{first_id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["response_count"] == 1

    _login(cb, THIRD, THIRD_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "c"}]).status_code == 200

    # 管理员批量删除
    _login(cb, ADMIN, ADMIN_PW)
    responses = cb.client.get(f"/api/collections/{cid}/responses").json()["items"]
    ids = [item["id"] for item in responses]
    r = cb.client.post(
        f"/api/collections/{cid}/responses/batch-delete",
        json={"response_ids": ids},
    )
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] == len(ids)


def test_required_optional_and_type_validation(cb):
    collection = _create(
        cb,
        questions=[
            _q("single", "单选", options=["甲", "乙"]),
            _q("short_text", "必答文本"),
            _q("rating", "选答评分", required=False),
        ]
    )
    cid = collection["id"]
    q1, q2, q3 = [q["id"] for q in collection["questions"]]

    _login(cb, VOTER, VOTER_PW)
    # 必答题缺失
    r = _submit(cb, cid, [{"question_id": q1, "choices": [0]}])
    assert r.status_code == 400 and "必答题" in r.json()["detail"]
    # 单选只能一项
    r = _submit(cb, cid, [
        {"question_id": q1, "choices": [0, 1]},
        {"question_id": q2, "text": "ok"},
    ])
    assert r.status_code == 400 and "单选题" in r.json()["detail"]
    # 评分越界
    r = _submit(cb, cid, [
        {"question_id": q1, "choices": [0]},
        {"question_id": q2, "text": "ok"},
        {"question_id": q3, "rating": 6},
    ])
    assert r.status_code == 400 and "评分" in r.json()["detail"]
    # 必答齐全、选答不填 → 成功
    r = _submit(cb, cid, [
        {"question_id": q1, "choices": [0]},
        {"question_id": q2, "text": "ok"},
    ])
    assert r.status_code == 200, r.text


def test_list_search_is_independent(cb):
    """收集列表的标题搜索只命中自己这个 Tab 的数据"""
    _create(cb, title="入党推优材料收集")
    _create(cb, title="国庆去向登记")
    r = cb.client.get("/api/collections", params={"keyword": "推优"})
    assert r.status_code == 200, r.text
    titles = [item["title"] for item in r.json()["items"]]
    assert titles == ["入党推优材料收集"]


# ---------- 匿名 ----------

def test_anonymous_hides_identity_but_keeps_pending_names(cb):
    collection = _create(
        cb,
        anonymous=True,
        targets=[VOTER, OTHER],
        questions=[_q("short_text", "备注")],
    )
    cid = collection["id"]
    qid = collection["questions"][0]["id"]
    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "悄悄说"}]).status_code == 200

    _login(cb, CREATOR, CREATOR_PW)
    item = cb.client.get(f"/api/collections/{cid}/responses").json()["items"][0]
    assert item.get("student_no") is None and item.get("student_name") is None
    assert item["answers"][0]["text"] == "悄悄说"

    # 未填名单：匿名也允许知道「谁还没填」，但不给份数
    pending = cb.client.get(f"/api/collections/{cid}/pending").json()
    assert pending["total"] == 1
    assert pending["items"][0]["name"] == "学生04"
    assert pending["items"][0]["submitted_count"] is None
    assert pending["items"][0]["remaining"] is None

    exported = cb.client.get(f"/api/collections/{cid}/responses/export")
    assert exported.status_code == 200
    headers = [cell.value for cell in load_workbook(BytesIO(exported.content))["答卷"][1]]
    assert "姓名" not in headers and "学号" not in headers


# ---------- 开始提醒 ----------

def test_start_notify_follows_time_and_does_not_repeat(cb):
    """没到点不发；改开始时间跟着走；到点只发一次；错过整场不补发；投票也同一套"""
    # 进程停过一整场（开始和截止都过去了）：回来时不补发
    expired = _create(
        cb, title="已经结束的收集", start_at=_stamp(1), end_at=_stamp(3)
    )
    cb.run(
        "UPDATE collections SET start_at = ?, end_at = ? WHERE id = ?",
        (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S.%f"),
        (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S.%f"),
        expired["id"],
    )
    _tick(cb)
    assert _inbox_count(cb, VOTER) == 0
    assert cb.rows(
        "SELECT start_notified_at FROM collections WHERE id = ?", expired["id"]
    )[0][0] is None

    collection = _create(
        cb,
        title="需要提醒的收集", start_at=_stamp(1), end_at=_stamp(3)
    )
    cid = collection["id"]
    assert _inbox_count(cb, VOTER) == 0

    # 改开始时间（未开始、未提醒）：提醒跟着新时间
    updated = cb.client.patch(
        f"/api/collections/{cid}",
        json={
            "title": "需要提醒的收集",
            "description": "说明",
            "start_at": _stamp(2),
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["start_notified_at"] is None
    assert _inbox_count(cb, VOTER) == 0

    # 把开始时间拨到过去，手动跑一轮巡检 → 发一次
    cb.run(
        "UPDATE collections SET start_at = ? WHERE id = ?",
        (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.%f"),
        cid,
    )
    assert _tick(cb) >= 1
    assert _inbox_count(cb, VOTER) == 1
    _tick(cb)
    assert _inbox_count(cb, VOTER) == 1, "同一个活动不能重复提醒"

    # 投票同样：创建时不发，到点发一次
    r = cb.client.post("/api/polls", json=_poll_body())
    assert r.status_code < 300, r.text
    pid = r.json()["id"]
    assert _inbox_count(cb, VOTER) == 1
    cb.run(
        "UPDATE polls SET start_at = ? WHERE id = ?",
        (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.%f"),
        pid,
    )
    _tick(cb)
    assert _inbox_count(cb, VOTER) == 2
    _tick(cb)
    assert _inbox_count(cb, VOTER) == 2


def test_pause_and_resume_blocks_submission(cb):
    """暂停不是结束：暂停期间不能填，恢复后照常；重复暂停/恢复幂等"""
    collection = _create(cb)
    cid = collection["id"]
    qid = collection["questions"][0]["id"]

    assert cb.client.post(f"/api/collections/{cid}/pause").status_code == 200
    assert cb.client.post(f"/api/collections/{cid}/pause").status_code == 200

    _login(cb, VOTER, VOTER_PW)
    info = cb.client.get(
        f"/api/collections/share/{collection['share_token']}/info"
    ).json()
    assert info["status"] == "paused" and info["can_submit"] is False
    r = _submit(cb, cid, [{"question_id": qid, "text": "暂停时提交"}])
    assert r.status_code == 400 and "暂停" in r.json()["detail"]

    _login(cb, CREATOR, CREATOR_PW)
    assert cb.client.post(f"/api/collections/{cid}/resume").status_code == 200
    assert cb.client.post(f"/api/collections/{cid}/resume").status_code == 200

    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "恢复后提交"}]).status_code == 200


# ---------- 每人一份时的回显 / 本人撤回 ----------

def test_quota_one_shows_my_response_and_withdraw(cb):
    """配额 1：答过打开回显自己的答卷；允许撤回后撤回，再打开回到作答表单

    同时验证「本人能看自己答卷里的图片」，以及非本人/非管理者仍是 404。
    """
    collection = _create(
        cb,
        questions=[
            _q("short_text", "备注"),
            _q("image", "证明", required=False),
        ],
    )
    cid = collection["id"]
    text_q, image_q = [question["id"] for question in collection["questions"]]
    assert collection["allow_withdraw"] is False

    _login(cb, VOTER, VOTER_PW)
    upload = cb.client.post(
        f"/api/collections/{cid}/files",
        files={"file": ("证明.png", PNG, "image/png")},
    )
    assert upload.status_code == 200, upload.text
    assert _submit(
        cb,
        cid,
        [
            {"question_id": text_q, "text": "我的答案"},
            {"question_id": image_q, "files": [upload.json()["token"]]},
        ],
    ).status_code == 200

    info = cb.client.get(
        f"/api/collections/share/{collection['share_token']}/info"
    ).json()
    assert info["quota_reached"] is True and info["can_submit"] is False
    my = info["my_responses"][0]
    assert my and my["seq_no"] == 1
    assert my["answers"][0]["text"] == "我的答案"
    assert len(my["answers"][1]["files"]) == 1

    # 本人能读自己答卷的图片；范围外的人读不到
    own = cb.client.get(f"/api/collections/{cid}/responses/{my['id']}/files/0")
    assert own.status_code == 200, own.text
    _login(cb, OTHER, OTHER_PW)
    assert cb.client.get(
        f"/api/collections/{cid}/responses/{my['id']}/files/0"
    ).status_code == 404

    # 不是本人的答卷统一 404（不暴露收集的设置）
    assert cb.client.post(
        f"/api/collections/{cid}/responses/{my['id']}/withdraw"
    ).status_code == 404

    # 没开启「允许撤回」时，本人也撤不了
    _login(cb, VOTER, VOTER_PW)
    assert cb.client.post(
        f"/api/collections/{cid}/responses/{my['id']}/withdraw"
    ).status_code == 400

    # 出卷人打开开关
    _login(cb, CREATOR, CREATOR_PW)
    patched = cb.client.patch(
        f"/api/collections/{cid}",
        json={"title": "收集测试", "description": "说明", "allow_withdraw": True},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["allow_withdraw"] is True

    _login(cb, VOTER, VOTER_PW)
    withdrawn = cb.client.post(f"/api/collections/{cid}/responses/{my['id']}/withdraw")
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["response_count"] == 0
    assert withdrawn.json()["my_submitted_count"] == 0
    assert withdrawn.json()["can_submit"] is True

    info = cb.client.get(
        f"/api/collections/share/{collection['share_token']}/info"
    ).json()
    assert info["my_responses"] == [] and info["can_submit"] is True


def test_withdraw_earlier_copy_and_resubmit(cb):
    """撤回较早的一份会留下空号：再交一份不能和现有最大序号撞车"""
    collection = _create(cb, submit_quota=2, allow_withdraw=True)
    cid = collection["id"]
    qid = collection["questions"][0]["id"]

    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "第一份"}]).status_code == 200
    assert _submit(cb, cid, [{"question_id": qid, "text": "第二份"}]).status_code == 200

    info = cb.client.get(
        f"/api/collections/share/{collection['share_token']}/info"
    ).json()
    assert [item["seq_no"] for item in info["my_responses"]] == [1, 2]

    # 撤掉第 1 份，现有最大序号还是 2
    first_id = info["my_responses"][0]["id"]
    assert cb.client.post(
        f"/api/collections/{cid}/responses/{first_id}/withdraw"
    ).status_code == 200

    # 再交一份应拿到第 3 份，而不是和现有的第 2 份撞唯一约束
    again = _submit(cb, cid, [{"question_id": qid, "text": "补交"}])
    assert again.status_code == 200, again.text
    assert again.json()["seq_no"] == 3

    info = cb.client.get(
        f"/api/collections/share/{collection['share_token']}/info"
    ).json()
    assert [item["seq_no"] for item in info["my_responses"]] == [2, 3]


def test_withdraw_releases_competitive_slot(cb):
    """竞争收集：本人撤回后名额释放，后来的人能补上"""
    collection = _create(
        cb,
        max_responses=1,
        targets=[VOTER, OTHER],
        allow_withdraw=True,
    )
    cid = collection["id"]
    qid = collection["questions"][0]["id"]

    _login(cb, VOTER, VOTER_PW)
    first = _submit(cb, cid, [{"question_id": qid, "text": "占位"}])
    assert first.status_code == 200, first.text
    response_id = first.json()["id"]

    _login(cb, OTHER, OTHER_PW)
    full = _submit(cb, cid, [{"question_id": qid, "text": "补位"}])
    assert full.status_code == 400 and "名额已满" in full.json()["detail"]

    # 别人不能撤回我的答卷
    assert cb.client.post(
        f"/api/collections/{cid}/responses/{response_id}/withdraw"
    ).status_code == 404

    _login(cb, VOTER, VOTER_PW)
    assert cb.client.post(
        f"/api/collections/{cid}/responses/{response_id}/withdraw"
    ).status_code == 200

    _login(cb, OTHER, OTHER_PW)
    assert _submit(cb, cid, [{"question_id": qid, "text": "补位"}]).status_code == 200


def test_collection_manager_grant_and_revoke(cb):
    candidate = OTHER
    cb.logout()
    assert cb.login(student_no=ADMIN, password=ADMIN_PW).status_code == 200
    assert cb.client.put(f"/api/admin/users/{candidate}/role", json={
        "role": "committee",
    }).status_code < 300
    cb.logout()
    assert cb.login(student_no=CREATOR, password=CREATOR_PW).status_code == 200

    collection = _create(cb)
    cid = collection["id"]
    r = cb.client.put(f"/api/collections/{cid}/managers", json={
        "manager_nos": [candidate],
    })
    assert r.status_code == 200, r.text
    assert r.json()["manager_nos"] == [candidate]

    cb.logout()
    assert cb.login(student_no=candidate, password=OTHER_PW).status_code == 200
    detail = cb.client.get(f"/api/collections/{cid}").json()
    assert detail["can_manage"] is True

    _login(cb, CREATOR, CREATOR_PW)
    assert cb.client.put(f"/api/collections/{cid}/managers", json={
        "manager_nos": [],
    }).status_code == 200
    _login(cb, candidate, OTHER_PW)
    assert cb.client.get(f"/api/collections/{cid}").status_code == 404

    _login(cb, ADMIN, ADMIN_PW)
    assert cb.client.get(f"/api/collections/{cid}").status_code == 200


def test_full_collection_notifies_creator_without_closing(cb):
    collection = _create(cb)
    cid = collection["id"]
    qid = collection["questions"][0]["id"]
    _login(cb, VOTER, VOTER_PW)
    r = _submit(cb, cid, [{"question_id": qid, "text": "完成"}])
    assert r.status_code == 200, r.text

    row = cb.rows(
        "SELECT full_notified_at, closed_at FROM collections WHERE id = ?", cid
    )[0]
    assert row[0] is not None
    assert row[1] is None, "收集满不能自动结束"
    titles = [r[0] for r in cb.rows("SELECT title FROM inbox_messages")]
    assert any("收集已满" in title for title in titles)


@pytest.mark.parametrize("kind,limit", [("image", 1), ("image", 4), ("file", 1), ("file", 4)])
def test_question_upload_count_is_configured_per_question(cb, kind, limit):
    question = dict(_q(kind, "材料"), max_files=limit)
    collection = _create(cb, questions=[question])
    cid = collection['id']
    qid = collection['questions'][0]['id']
    assert collection['questions'][0]['max_files'] == limit
    _login(cb, VOTER, VOTER_PW)
    tokens = []
    for i in range(limit + 1):
        response = cb.client.post(f'/api/collections/{cid}/files', data={'kind': kind},
            files={'file': (f'材料{i}.png', PNG, 'image/png')})
        assert response.status_code == 200, response.text
        tokens.append(response.json()['token'])
    bad = _submit(cb, cid, [{'question_id': qid, 'files': tokens}])
    assert bad.status_code == 400
    assert f'最多 {limit}' in bad.json()['detail']
    good = _submit(cb, cid, [{'question_id': qid, 'files': tokens[:limit]}])
    assert good.status_code == 200, good.text


def test_attachment_size_50mb_and_invalid_question_limits(cb):
    collection = _create(cb, questions=[_q('file')])
    assert collection['questions'][0]['max_files'] == 3
    for invalid in (0, -1, 1.5):
        response = cb.client.post('/api/collections', json=_body(
            questions=[dict(_q('file'), max_files=invalid)]))
        assert response.status_code == 422
    _login(cb, VOTER, VOTER_PW)
    endpoint = f'/api/collections/{collection["id"]}/files'
    accepted = cb.client.post(endpoint, data={'kind': 'file'}, files={
        'file': ('大附件.pdf', b'%PDF' + b'x' * (50 * 1024 * 1024 - 4), 'application/pdf')})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()['size'] == 50 * 1024 * 1024
    rejected = cb.client.post(endpoint, data={'kind': 'file'}, files={
        'file': ('超限.pdf', b'x' * (50 * 1024 * 1024 + 1), 'application/pdf')})
    assert rejected.status_code == 400
    assert '50MB' in rejected.json()['detail']


def test_upload_limits_survive_edit_and_legacy_upgrade(cb, backend):
    import sqlite3

    collection = _create(cb, start_at=_stamp(2), questions=[dict(_q('image'), max_files=5)])
    response = cb.client.patch(f'/api/collections/{collection["id"]}', json={
        'title': collection['title'], 'questions': [dict(_q('file'), max_files=7)]})
    assert response.status_code == 200, response.text
    assert response.json()['questions'][0]['max_files'] == 7
    old_db = cb.db.parent / 'old-collection-upload.db'
    with sqlite3.connect(cb.db) as source, sqlite3.connect(old_db) as target:
        source.backup(target)
        target.execute('ALTER TABLE collection_questions DROP COLUMN max_files')
    upgraded = backend(db=old_db.name)
    assert upgraded.login(CREATOR, CREATOR_PW).status_code == 200
    item = upgraded.client.get(f'/api/collections/{collection["id"]}').json()
    assert item['questions'][0]['max_files'] == 3


def test_image_question_whiten_policy(cb):
    """图片题的白化策略与来源限制存得住、读得出；附件题传了也一律归零"""
    image_q = dict(_q("image", "拍答题纸"), whiten_mode="force", camera_only=True)
    file_q = dict(_q("file", "交材料"), whiten_mode="force", camera_only=True)

    collection = _create(cb, questions=[image_q, file_q])
    questions = collection["questions"]
    assert questions[0]["whiten_mode"] == "prompt"  # 历史强制模式兼容为开启
    assert questions[0]["camera_only"] is True
    # 附件题传的是 PDF/压缩包，没有「拍照提亮」这回事，落库前就被归零
    assert questions[1]["whiten_mode"] == "off"
    assert questions[1]["camera_only"] is False
    # 已落库的历史 force 也只呈现为开启，不能重新出现第三种选择。
    import sqlite3
    with sqlite3.connect(cb.db) as connection:
        connection.execute("UPDATE collection_questions SET whiten_mode='force' WHERE id=?", (questions[0]["id"],))
    current = cb.client.get(f'/api/collections/{collection["id"]}').json()
    assert current["questions"][0]["whiten_mode"] == "prompt"


def test_whiten_mode_defaults_to_prompt_and_rejects_unknown(cb):
    """新题默认由提交人自己选；拼错的策略直接 400，不静默当成 off"""
    collection = _create(cb, questions=[_q("image", "拍答题纸")])
    question = collection["questions"][0]
    assert question["whiten_mode"] == "prompt"
    assert question["camera_only"] is False

    bad = dict(_q("image", "拍答题纸"), whiten_mode="ultra")
    r = cb.client.post("/api/collections", json=_body(questions=[bad]))
    assert r.status_code == 400
    assert "白化策略" in r.json()["detail"]


def test_legacy_questions_default_to_whiten_off(cb, backend):
    """老题补列后必须是 off：这些题出的时候还没有这个选项，不能凭空多出一层交互"""
    import sqlite3

    collection = _create(cb, questions=[_q("image", "拍答题纸")])
    old_db = cb.db.parent / "old-collection-whiten.db"
    with sqlite3.connect(cb.db) as source, sqlite3.connect(old_db) as target:
        source.backup(target)
        target.execute("ALTER TABLE collection_questions DROP COLUMN whiten_mode")
        target.execute("ALTER TABLE collection_questions DROP COLUMN camera_only")

    upgraded = backend(db=old_db.name)
    assert upgraded.login(CREATOR, CREATOR_PW).status_code == 200
    item = upgraded.client.get(f'/api/collections/{collection["id"]}').json()
    assert item["questions"][0]["whiten_mode"] == "off"
    assert item["questions"][0]["camera_only"] is False


# ---------- 附件哈希 ----------

def test_response_file_hash_rejects_watermarked_pdf(cb):
    """图片原样下发：返回 md5 / sha1 / sha256 + size + name；PDF 会打水印，不提供哈希"""
    import hashlib

    collection = _create(
        cb,
        questions=[
            _q("image", "照片"),
            _q("file", "附件"),
        ],
    )
    cid = collection["id"]
    image_q, file_q = [question["id"] for question in collection["questions"]]

    _login(cb, VOTER, VOTER_PW)
    image_token = cb.client.post(
        f"/api/collections/{cid}/files",
        files={"file": ("证明.png", PNG, "image/png")},
    ).json()["token"]
    pdf_token = cb.client.post(
        f"/api/collections/{cid}/files",
        data={"kind": "file"},
        files={"file": ("材料.pdf", PDF_REAL, "application/pdf")},
    ).json()["token"]
    assert _submit(cb, cid, [
        {"question_id": image_q, "files": [image_token]},
        {"question_id": file_q, "files": [pdf_token]},
    ]).status_code == 200

    _login(cb, CREATOR, CREATOR_PW)
    response_id = cb.client.get(f"/api/collections/{cid}/responses").json()["items"][0]["id"]

    # 第 0 个是图片：哈希就是下载到的同一份字节
    h = cb.client.get(
        f"/api/collections/{cid}/responses/{response_id}/files/0/hash"
    )
    assert h.status_code == 200, h.text
    data = h.json()
    assert data == {
        "name": "证明.png",
        "size": len(PNG),
        "md5": hashlib.md5(PNG).hexdigest(),
        "sha1": hashlib.sha1(PNG).hexdigest(),
        "sha256": hashlib.sha256(PNG).hexdigest(),
    }
    file_resp = cb.client.get(f"/api/collections/{cid}/responses/{response_id}/files/0")
    assert file_resp.status_code == 200
    assert hashlib.sha256(file_resp.content).hexdigest() == data["sha256"]

    # 第 1 个是 PDF：下载会盖水印、字节会变，不提供哈希
    p = cb.client.get(
        f"/api/collections/{cid}/responses/{response_id}/files/1/hash"
    )
    assert p.status_code == 400 and "水印" in p.json()["detail"]

    # 越权口径同下载：范围外的人一律 404
    _login(cb, OTHER, OTHER_PW)
    assert cb.client.get(
        f"/api/collections/{cid}/responses/{response_id}/files/0/hash"
    ).status_code == 404


# ---------- 题目显示条件（显隐逻辑） ----------

def _cond(index, op, values=None):
    return {"question_index": index, "op": op, "values": values or []}


def test_visible_if_validation_and_detail(cb):
    """条件只能引用前面的题，运算符和选项必须合法；详情原样返回"""
    good = _create(
        cb,
        questions=[
            _q("single", "是否参加", options=["参加", "不参加"]),
            {
                **_q("short_text", "原因"),
                "visible_if": _cond(0, "selected", [0]),
            },
        ],
    )
    detail = cb.client.get(f"/api/collections/{good['id']}").json()
    assert detail["questions"][1]["visible_if"] == _cond(0, "selected", [0])

    bad_cases = [
        # 第一题不能有显示条件
        [{**_q("short_text", "题"), "visible_if": _cond(0, "filled")}],
        [
            _q("single", "题", options=["a", "b"]),
            {**_q("short_text", "后题"), "visible_if": _cond(1, "filled")},
        ],
        [
            _q("single", "题", options=["a", "b"]),
            {**_q("short_text", "后题"), "visible_if": _cond(0, "any", [0])},
        ],
        [
            _q("single", "题", options=["a", "b"]),
            {**_q("short_text", "后题"), "visible_if": _cond(0, "selected", [0, 1])},
        ],
        [
            _q("single", "题", options=["a", "b"]),
            {**_q("short_text", "后题"), "visible_if": _cond(0, "selected", [2])},
        ],
        [
            _q("short_text", "题"),
            {**_q("short_text", "后题"), "visible_if": _cond(0, "filled", [0])},
        ],
        [
            _q("confirm", "确认"),
            {**_q("short_text", "后题"), "visible_if": _cond(0, "checked", [0])},
        ],
        [
            _q("rating", "评分"),
            {**_q("short_text", "后题"), "visible_if": _cond(0, "gte", [6])},
        ],
        [
            _q("rating", "评分"),
            {**_q("short_text", "后题"), "visible_if": _cond(0, "filled", [])},
        ],
    ]
    for questions in bad_cases:
        r = cb.client.post("/api/collections", json=_body(questions=questions))
        assert r.status_code == 400, (questions, r.text)


def test_visible_if_filters_required_and_hidden_answers(cb):
    """隐藏题不校验必答；隐藏题就算前端传了答案也不入库；统计给出可见份数"""
    collection = _create(
        cb,
        submit_quota=5,
        questions=[
            _q("single", "选择", options=["A", "B"]),
            {
                **_q("short_text", "补充", required=True),
                "visible_if": _cond(0, "selected", [0]),
            },
            {
                **_q("image", "传图", required=True),
                "visible_if": _cond(1, "filled"),
            },
            {
                **_q("file", "传附件", required=False),
                "visible_if": _cond(2, "filled"),
            },
        ],
    )
    cid = collection["id"]
    q0, q1, q2, q3 = [item["id"] for item in collection["questions"]]

    _login(cb, VOTER, VOTER_PW)
    # 选 B：第 2~4 题隐藏，必答不生效；硬塞第 2 题答案也会被丢掉
    r = _submit(cb, cid, [
        {"question_id": q0, "choices": [1]},
        {"question_id": q1, "text": "隐藏题的答案不该入库"},
    ])
    assert r.status_code == 200, r.text
    my = cb.client.get(f"/api/collections/share/{collection['share_token']}/info").json()["my_responses"][0]
    assert [answer["question_id"] for answer in my["answers"]] == [q0]

    # 选 A：第 2 题显示且必答，没填会报错
    r = _submit(cb, cid, [{"question_id": q0, "choices": [0]}])
    assert r.status_code == 400 and "第 2 题是必答题" in r.json()["detail"]

    # 填第 2 题后，第 3 题（图片）显示且必答；上传图片后提交成功
    image_token = cb.client.post(
        f"/api/collections/{cid}/files",
        files={"file": ("照片.png", PNG, "image/png")},
    ).json()["token"]
    r = _submit(cb, cid, [
        {"question_id": q0, "choices": [0]},
        {"question_id": q1, "text": "有内容"},
        {"question_id": q2, "files": [image_token]},
    ])
    assert r.status_code == 200, r.text
    latest = cb.client.get(f"/api/collections/share/{collection['share_token']}/info").json()["my_responses"][-1]
    assert [answer["question_id"] for answer in latest["answers"]] == [q0, q1, q2]

    _login(cb, CREATOR, CREATOR_PW)
    stats = {
        item["question_id"]: item
        for item in cb.client.get(f"/api/collections/{cid}/statistics").json()["items"]
    }
    assert stats[q0]["visible_count"] == 2 and stats[q0]["answered_count"] == 2
    assert stats[q1]["visible_count"] == 1 and stats[q1]["answered_count"] == 1
    assert stats[q2]["visible_count"] == 1 and stats[q2]["answered_count"] == 1
    assert stats[q3]["visible_count"] == 1 and stats[q3]["answered_count"] == 0
    assert stats[q1]["visible_if"] == _cond(0, "selected", [0])


def test_visible_if_multiple_and_confirm(cb):
    """多选题的 any / none 与确认题的 checked / unchecked 条件"""
    collection = _create(
        cb,
        submit_quota=5,
        questions=[
            _q("multiple", "多选", options=["甲", "乙", "丙"]),
            {
                **_q("confirm", "确认", required=False),
                "visible_if": _cond(0, "any", [0]),
            },
            {
                **_q("short_text", "确认后必答", required=True),
                "visible_if": _cond(1, "checked"),
            },
            {
                **_q("short_text", "都没选时显示", required=True),
                "visible_if": _cond(0, "none", [0, 1]),
            },
        ],
    )
    cid = collection["id"]
    q0, q1, q2, q3 = [item["id"] for item in collection["questions"]]
    _login(cb, VOTER, VOTER_PW)

    # 选甲：第 2 题显示；不勾确认则第 3 题隐藏，第 4 题也隐藏 → 只答了第 1 题
    r = _submit(cb, cid, [{"question_id": q0, "choices": [0]}])
    assert r.status_code == 200, r.text

    # 勾了确认：第 3 题显示且必答
    r = _submit(cb, cid, [
        {"question_id": q0, "choices": [0]},
        {"question_id": q1, "choices": [0]},
    ])
    assert r.status_code == 400 and "第 3 题是必答题" in r.json()["detail"]

    # 选丙：第 2/3 题隐藏，第 4 题（none [甲,乙]）显示且必答
    r = _submit(cb, cid, [{"question_id": q0, "choices": [2]}])
    assert r.status_code == 400 and "第 4 题是必答题" in r.json()["detail"]
    r = _submit(cb, cid, [
        {"question_id": q0, "choices": [2]},
        {"question_id": q3, "text": "只选丙"},
    ])
    assert r.status_code == 200, r.text


def test_visible_if_condition_matrix():
    """各题型运算符的求值矩阵（和前端 utils/collection.js 同一套语义）"""
    from types import SimpleNamespace

    from app.services.collection_service import evaluate_visible_if

    def q(qtype):
        return SimpleNamespace(qtype=qtype)

    def a(choices=(), text="", rating=None, files=None):
        return SimpleNamespace(choices=list(choices), text=text, text_value=text,
                               rating=rating, files=files or [])

    cond = lambda op, values=None: {"op": op, "values": values or []}
    # 单选：选中 / 没有选中；未答按没有选中
    assert evaluate_visible_if(cond("selected", [0]), q("single"), a([0]))
    assert not evaluate_visible_if(cond("selected", [0]), q("single"), a([1]))
    assert not evaluate_visible_if(cond("selected", [0]), q("single"), None)
    assert evaluate_visible_if(cond("not_selected", [0]), q("single"), a([1]))
    assert evaluate_visible_if(cond("not_selected", [0]), q("single"), None)
    # 多选：任一 / 全部 / 一项都没选
    assert evaluate_visible_if(cond("any", [1, 2]), q("multiple"), a([0, 2]))
    assert not evaluate_visible_if(cond("any", [1]), q("multiple"), a([0, 2]))
    assert evaluate_visible_if(cond("all", [0, 2]), q("multiple"), a([0, 2]))
    assert not evaluate_visible_if(cond("all", [0, 1]), q("multiple"), a([0, 2]))
    assert evaluate_visible_if(cond("none", [1]), q("multiple"), a([0, 2]))
    assert not evaluate_visible_if(cond("none", [2]), q("multiple"), a([0, 2]))
    # 确认题：已勾选 / 未勾选
    assert evaluate_visible_if(cond("checked"), q("confirm"), a([0]))
    assert not evaluate_visible_if(cond("checked"), q("confirm"), a([]))
    assert evaluate_visible_if(cond("unchecked"), q("confirm"), None)
    # 文本 / 图片 / 附件：二元「有内容 / 空」
    assert evaluate_visible_if(cond("filled"), q("short_text"), a(text="有字"))
    assert not evaluate_visible_if(cond("filled"), q("short_text"), a(text="  "))
    assert evaluate_visible_if(cond("empty"), q("short_text"), a(text=" "))
    assert evaluate_visible_if(cond("filled"), q("image"), a(files=["t1"]))
    assert evaluate_visible_if(cond("empty"), q("file"), None)
    # 评分题：x 分及以上 / 及以下
    assert evaluate_visible_if(cond("gte", [4]), q("rating"), a(rating=4))
    assert evaluate_visible_if(cond("gte", [4]), q("rating"), a(rating=5))
    assert not evaluate_visible_if(cond("gte", [4]), q("rating"), a(rating=3))
    assert evaluate_visible_if(cond("lte", [2]), q("rating"), a(rating=2))
    assert evaluate_visible_if(cond("lte", [2]), q("rating"), a(rating=1))
    assert not evaluate_visible_if(cond("lte", [2]), q("rating"), a(rating=3))
    assert not evaluate_visible_if(cond("gte", [4]), q("rating"), a(rating=None))



def test_visible_if_rating_threshold(cb):
    """评分题作为条件：x 分及以上 / x 分及以下"""
    from openpyxl import load_workbook
    from io import BytesIO

    collection = _create(
        cb,
        submit_quota=5,
        questions=[
            _q("rating", "满意度"),
            {
                **_q("short_text", "高分说明", required=True),
                "visible_if": _cond(0, "gte", [4]),
            },
            {
                **_q("short_text", "低分说明", required=False),
                "visible_if": _cond(0, "lte", [2]),
            },
        ],
    )
    cid = collection["id"]
    q0, q1, q2 = [item["id"] for item in collection["questions"]]
    detail = cb.client.get(f"/api/collections/{cid}").json()
    assert detail["questions"][1]["visible_if"] == _cond(0, "gte", [4])
    assert detail["questions"][2]["visible_if"] == _cond(0, "lte", [2])

    _login(cb, VOTER, VOTER_PW)
    # 3 分：高分题隐藏、低分题也隐藏（不在 ≤2 范围）
    r = _submit(cb, cid, [{"question_id": q0, "rating": 3}])
    assert r.status_code == 200, r.text
    # 5 分：高分说明显示且必答
    r = _submit(cb, cid, [{"question_id": q0, "rating": 5}])
    assert r.status_code == 400 and "第 2 题是必答题" in r.json()["detail"]
    r = _submit(cb, cid, [
        {"question_id": q0, "rating": 5},
        {"question_id": q1, "text": "很满意"},
    ])
    assert r.status_code == 200, r.text
    # 1 分：低分说明显示（选答不填也行）；高分说明隐藏
    r = _submit(cb, cid, [{"question_id": q0, "rating": 1}])
    assert r.status_code == 200, r.text


def test_export_marks_hidden_questions(cb):
    """导出的 Excel 里被显示条件隐藏的题写「（按条件被隐藏）」"""
    from io import BytesIO
    from openpyxl import load_workbook

    collection = _create(
        cb,
        questions=[
            _q("single", "选择", options=["A", "B"]),
            {
                **_q("short_text", "隐藏题", required=False),
                "visible_if": _cond(0, "selected", [0]),
            },
            {
                **_q("short_text", "可见但没填", required=False),
                "visible_if": _cond(0, "selected", [1]),
            },
        ],
    )
    cid = collection["id"]
    q0 = collection["questions"][0]["id"]
    _login(cb, VOTER, VOTER_PW)
    assert _submit(cb, cid, [{"question_id": q0, "choices": [1]}]).status_code == 200

    _login(cb, CREATOR, CREATOR_PW)
    r = cb.client.get(f"/api/collections/{cid}/responses/export")
    assert r.status_code == 200, r.text
    sheet = load_workbook(BytesIO(r.content))["答卷"]
    header = [cell.value for cell in sheet[1]]
    row = [cell.value for cell in sheet[2]]
    hidden_col = header.index("隐藏题")
    visible_col = header.index("可见但没填")
    assert row[hidden_col] == "（按条件被隐藏）"
    assert row[visible_col] in (None, "")



def test_question_description_roundtrip(cb):
    """题目说明：多行文本保存与返回；旧题没有该字段时默认空串"""
    description = "第一行说明\n[示例链接](https://example.com)"
    collection = _create(
        cb,
        questions=[{**_q("short_text", "题干"), "description": description}],
    )
    detail = cb.client.get(f"/api/collections/{collection['id']}").json()
    assert detail["questions"][0]["title"] == "题干"
    assert detail["questions"][0]["description"] == description

    legacy = _create(cb, title="没有说明的收集", questions=[_q("short_text", "旧题")])
    old_detail = cb.client.get(f"/api/collections/{legacy['id']}").json()
    assert old_detail["questions"][0]["description"] == ""


def test_question_limit_is_200(cb):
    """题目数量：200 道可以创建，201 道被拒绝"""
    questions = [_q("short_text", f"题{i}") for i in range(200)]
    collection = _create(cb, questions=questions)
    assert len(collection["questions"]) == 200

    too_many = _q("short_text", "题")
    r = cb.client.post("/api/collections", json=_body(questions=questions + [too_many]))
    assert r.status_code == 422


def test_choice_option_limit_is_26(cb):
    """选择题选项：26 个可以创建，27 个被拒绝"""
    options = [f"选项{i}" for i in range(26)]
    collection = _create(cb, questions=[_q("single", "题", options=options)])
    assert len(collection["questions"][0]["options"]) == 26

    r = cb.client.post(
        "/api/collections",
        json=_body(questions=[_q("single", "题", options=options + ["选项26"])]),
    )
    assert r.status_code == 422
