"""代理请假：班委一次替多名同学提，审核一批一起办

口径：
· 一批共用一份时间段、事由与证明材料（证明材料选填、可后补、只存一份）
· 审核页聚成一行；审批只能整批受理、整批通过或驳回，**不支持退回补正**
· 被代理人不能自己改或撤，但批准后各有自己的一条、各收一条通知、各能下自己的表
· 代提的班委和管理员可以把整批打成 zip

cd backend && python -m pytest tests/test_leave_proxy_batch.py -q
"""
import io
import zipfile
from datetime import datetime, timedelta

import httpx
import pytest

PW = "initpass123"
ADMIN = ("2024000001", "甲", "010001")
COMMITTEE = ("2024000002", "乙", "010002")
FIRST = ("2024000003", "丙", "010003")
SECOND = ("2024000004", "丁", "010004")

PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< >>\n%%EOF\n"


@pytest.fixture
def b(backend):
    inst = backend(db="leave-proxy.db", BOOTSTRAP_PASSWORD=PW)
    assert inst.login(password=PW).status_code == 200
    for no, name, tail in (ADMIN, COMMITTEE, FIRST, SECOND):
        assert inst.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120060101{tail}",
        }).status_code == 200
    assert inst.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN[0]},
    ).status_code == 200
    inst.logout()
    assert inst.login(ADMIN[0], ADMIN[2]).status_code == 200
    assert inst.client.put(
        f"/api/admin/users/{COMMITTEE[0]}/role", json={"role": "committee"},
    ).status_code == 200
    return inst


def as_user(b, who):
    no, _name, tail = who
    c = httpx.Client(base_url=str(b.client.base_url), timeout=15)
    assert c.post("/api/auth/login", json={"student_no": no, "password": tail}).status_code == 200
    return c


def submit_batch(client, nos, proof=None):
    now = datetime.now()
    data = {
        "student_nos": str([no for no, *_ in nos]).replace("'", '"'),
        "leave_type": "事假",
        "start_at": (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"),
        "end_at": (now + timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S"),
        "reason": "学院统一安排参赛",
    }
    files = {"proof": ("证明.pdf", proof, "application/pdf")} if proof else None
    return client.post("/api/leaves/proxy-batch", data=data, files=files)


def test_committee_submits_a_batch_and_it_shows_as_one_row(b):
    c = as_user(b, COMMITTEE)
    r = submit_batch(c, [FIRST, SECOND], proof=PDF)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == 2
    batch_no = body["batch_no"]
    # 一批共用一份证明材料：只落盘一次，三个人指向同一个文件名
    proofs = b.rows(
        "select proof_file from leave_requests where batch_no = ?", batch_no
    )
    assert len(proofs) == 2 and len({row[0] for row in proofs}) == 1, proofs

    # 审核页：一批一行
    items = c.get("/api/leaves/batches", params={"status": "open"}).json()["items"]
    row = next(item for item in items if item["batch_no"] == batch_no)
    assert row["count"] == 2
    assert row["proxy_by_no"] == COMMITTEE[0]
    assert {m["student_no"] for m in row["members"]} == {FIRST[0], SECOND[0]}
    c.close()


def test_only_committee_can_proxy(b):
    student = as_user(b, FIRST)
    assert submit_batch(student, [SECOND]).status_code == 403
    student.close()


def test_bad_selection_is_rejected(b):
    c = as_user(b, COMMITTEE)
    assert submit_batch(c, []).status_code in (400, 422)
    bad = submit_batch(c, [("2999000001", "无此人")])
    assert bad.status_code == 400 and "查不到" in bad.json()["detail"]
    c.close()


def test_times_are_cut_to_the_hour_single_and_batch(b):
    """起止时间只记到「小时」：单人提交与代理批走同一个口径

    前端的时间选择器只送 HH:00，但接口是公开的 —— 绕过表单直接带分钟进来时，
    库里不能出现「08:37」这种表单上根本选不出来的时间（审批表按「时」打印，
    带分钟的时间和对不上）。
    """
    start = datetime.now().replace(minute=37, second=12, microsecond=0)
    end = start + timedelta(hours=4)
    fmt = "%Y-%m-%d %H:%M:%S"

    def whole(dt):
        return dt.replace(minute=0, second=0).isoformat()

    form = {
        "leave_type": "事假",
        "start_at": start.strftime(fmt),
        "end_at": end.strftime(fmt),
        "reason": "学院统一安排参赛",
    }

    # 单人提交
    me = as_user(b, FIRST)
    one = me.post("/api/leaves", data=form)
    assert one.status_code == 200, one.text
    assert (one.json()["start_at"], one.json()["end_at"]) == (whole(start), whole(end))
    me.close()

    # 代理批：一批共用同一对时间，截断方式必须一样
    c = as_user(b, COMMITTEE)
    batch = c.post("/api/leaves/proxy-batch", data={
        **form, "student_nos": str([SECOND[0]]).replace("'", '"'),
    })
    assert batch.status_code == 200, batch.text
    for item in batch.json()["items"]:
        assert (item["start_at"], item["end_at"]) == (whole(start), whole(end))
    c.close()


def test_the_proxy_student_cannot_edit_or_cancel_it(b):
    """被代理的人只能看，改和撤都得找代提的人 —— 那是一条别人替他写的申请"""
    c = as_user(b, COMMITTEE)
    batch_no = submit_batch(c, [FIRST]).json()["batch_no"]
    c.close()

    mine = as_user(b, FIRST)
    leave_id = b.rows("select id from leave_requests where batch_no = ?", batch_no)[0][0]
    now = datetime.now()
    put = mine.put(f"/api/leaves/{leave_id}", data={
        "leave_type": "事假",
        "start_at": (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),
        "end_at": (now + timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"),
        "reason": "想自己改一下",
    })
    assert put.status_code == 403, put.text
    assert mine.delete(f"/api/leaves/{leave_id}").status_code == 403
    mine.close()


def test_single_hand_approval_is_refused_for_a_batch(b):
    c = as_user(b, COMMITTEE)
    batch_no = submit_batch(c, [FIRST, SECOND]).json()["batch_no"]
    c.close()
    leave_id = b.rows("select id from leave_requests where batch_no = ?", batch_no)[0][0]

    assert b.client.post(f"/api/leaves/{leave_id}/accept").status_code == 400
    assert b.client.post(
        f"/api/leaves/{leave_id}/correcting", json={"reason": "补材料"},
    ).status_code == 400


def test_whole_batch_flows_through_and_notifies_each_student(b):
    c = as_user(b, COMMITTEE)
    batch_no = submit_batch(c, [FIRST, SECOND]).json()["batch_no"]
    c.close()

    # 没受理就直接批：整批不干
    assert b.client.post(f"/api/leaves/batches/{batch_no}/approve").status_code == 400

    r = b.client.post(f"/api/leaves/batches/{batch_no}/accept")
    assert r.status_code == 200, (r.status_code, r.text)
    statuses = b.rows(
        "select status from leave_requests where batch_no = ?", batch_no
    )
    assert {row[0] for row in statuses} == {"accepted"}

    approved = b.client.post(f"/api/leaves/batches/{batch_no}/approve")
    assert approved.status_code == 200, approved.text
    statuses = b.rows("select status from leave_requests where batch_no = ?", batch_no)
    assert {row[0] for row in statuses} == {"approved"}

    # 每人各收一条「已通过」，不是一批只发一条
    topics = b.rows(
        "select topic from inbox_messages where title = '请假申请已通过' and topic like 'leave:%'"
    )
    ids = {
        str(row[0]) for row in b.rows(
            "select id from leave_requests where batch_no = ?", batch_no
        )
    }
    assert {t[0].split(":")[1] for t in topics} >= ids

    # 学生本人各能下自己的表；班委能整批打成 zip
    student = as_user(b, FIRST)
    first_id = b.rows(
        "select id from leave_requests where batch_no = ? and student_no = ?",
        batch_no, FIRST[0],
    )[0][0]
    own = student.get(f"/api/leaves/{first_id}/pdf")
    assert own.status_code == 200 and own.content[:4] == b"%PDF"
    student.close()

    c = as_user(b, COMMITTEE)
    bundle = c.get(f"/api/leaves/batches/{batch_no}/pdf/zip")
    assert bundle.status_code == 200, bundle.text
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as zf:
        names = zf.namelist()
        assert len(names) == 2 and all(name.endswith(".pdf") for name in names)
    c.close()

    # 访问日志要记成「批」：学生下自己的表落在本人名下，班委整批打包只写**一条**
    # （不是一排 28 行，也不是一条都不记）
    logs = b.rows(
        "select user_no, user_name, file_id, file_title from file_access_logs"
        " where source = 'leave_table' order by id"
    )
    assert len(logs) == 2, logs
    assert (logs[0][0], logs[0][1]) == (FIRST[0], FIRST[1]), "学生下自己的表，访问人得是他自己"
    assert logs[0][2] == first_id and logs[0][3] == f"{FIRST[1]}的请假审批表", logs[0]
    assert (logs[1][0], logs[1][1]) == (COMMITTEE[0], COMMITTEE[1])
    assert logs[1][3].startswith("请假审批表（整批 2 人"), logs[1][3]

    # 包里每一份的令牌 file_id 各不相同，日志却只有一条 —— 溯源要能凭「整批」
    # 这个标题前缀兜回那条记录，不能说「没找到下发记录」
    from app.services import extract_watermark, parse_watermark_token

    with zipfile.ZipFile(io.BytesIO(bundle.content)) as zf:
        for name in zf.namelist():
            payload = zf.read(name)
            parsed = parse_watermark_token(extract_watermark(payload))
            assert parsed and parsed["source"] == "lea", f"{name} 的水印不对"
            traced = b.client.post(
                "/api/admin/file-access-logs/extract",
                files={"file": ("x.pdf", payload, "application/pdf")},
            ).json()
            assert traced["found"] is True
            assert traced["source_type"] == "leave"
            assert traced["user_no"] == COMMITTEE[0]
            assert traced["log_matched"] is True, f"{name} 没核到整批那条日志"


def test_whole_batch_can_be_rejected_with_one_reason(b):
    c = as_user(b, COMMITTEE)
    batch_no = submit_batch(c, [FIRST, SECOND]).json()["batch_no"]
    c.close()

    r = b.client.post(f"/api/leaves/batches/{batch_no}/accept")
    assert r.status_code == 200, (r.status_code, r.text)
    r = b.client.post(
        f"/api/leaves/batches/{batch_no}/reject", json={"reason": "时间与考试冲突"},
    )
    assert r.status_code == 200, r.text
    rows = b.rows(
        "select status, reject_reason from leave_requests where batch_no = ?", batch_no
    )
    assert all(row[0] == "rejected" and row[1] == "时间与考试冲突" for row in rows)


def test_batch_approval_takes_the_signature_up_front(b):
    """整批通过时就把签字选好：和单人一样，不用「先空着、事后补」

    前端整批通过弹的是和单人同一个签字弹窗（意见 + 两位签字人），
    这里守住接口那一侧：一次请求，这一批每份都签上，没人掉队。
    """
    c = as_user(b, COMMITTEE)
    batch_no = submit_batch(c, [FIRST, SECOND]).json()["batch_no"]
    c.close()

    assert b.client.post(f"/api/leaves/batches/{batch_no}/accept").status_code == 200

    # 签字落的是签字图快照，先给管理员传一张
    import base64
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    admin_sid = b.rows("select id from students where student_no = ?", ADMIN[0])[0][0]
    assert b.client.post(
        f"/api/sign-photos/image/{admin_sid}",
        files={"file": ("sign.png", png, "image/png")},
    ).status_code == 200

    approved = b.client.post(
        f"/api/leaves/batches/{batch_no}/approve",
        json={
            "advisor_opinion": "学院统一安排，情况属实",
            "advisor_sign_no": ADMIN[0],
            "college_opinion": "同意",
            "college_sign_no": ADMIN[0],
        },
    )
    assert approved.status_code == 200, approved.text

    rows = b.rows(
        "select status, advisor_sign_file, college_sign_file,"
        " advisor_opinion, college_opinion from leave_requests where batch_no = ?",
        batch_no,
    )
    assert {row[0] for row in rows} == {"approved"}
    assert all(row[1] and row[2] for row in rows), "同一批还有人没签上"
    assert {row[3] for row in rows} == {"学院统一安排，情况属实"}
    assert {row[4] for row in rows} == {"同意"}


def test_signing_one_record_signs_the_whole_batch(b):
    """补签字、补学院意见也是整批一份：同批的人手里不能一半签了一半没签"""
    c = as_user(b, COMMITTEE)
    batch_no = submit_batch(c, [FIRST, SECOND]).json()["batch_no"]
    c.close()

    assert b.client.post(f"/api/leaves/batches/{batch_no}/accept").status_code == 200
    assert b.client.post(f"/api/leaves/batches/{batch_no}/approve").status_code == 200

    # 补签字要用签字图：先给管理员传一张
    import base64
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    admin_sid = b.rows("select id from students where student_no = ?", ADMIN[0])[0][0]
    assert b.client.post(
        f"/api/sign-photos/image/{admin_sid}",
        files={"file": ("sign.png", png, "image/png")},
    ).status_code == 200

    first_id = b.rows("select id from leave_requests where batch_no = ? order by id", batch_no)[0][0]
    sign = b.client.post(
        f"/api/leaves/{first_id}/advisor-sign",
        json={"advisor_opinion": "该生情况属实", "advisor_sign_no": ADMIN[0]},
    )
    assert sign.status_code == 200, sign.text

    rows = b.rows(
        "select advisor_sign_file, advisor_opinion from leave_requests where batch_no = ?",
        batch_no,
    )
    assert all(row[0] for row in rows), "同批还有没人签上的"
    assert {row[1] for row in rows} == {"该生情况属实"}

    # 已经全签过：再补一次 400
    again = b.client.post(
        f"/api/leaves/{first_id}/advisor-sign",
        json={"advisor_sign_no": ADMIN[0], "advisor_opinion": "改一下"},
    )
    assert again.status_code == 400

    # 学院意见同理
    college = b.client.post(
        f"/api/leaves/{first_id}/college-sign",
        json={"college_opinion": "同意", "college_sign_no": ADMIN[0]},
    )
    assert college.status_code == 200, college.text
    rows = b.rows(
        "select college_sign_file, college_opinion from leave_requests where batch_no = ?",
        batch_no,
    )
    assert all(row[0] for row in rows) and {row[1] for row in rows} == {"同意"}


def test_a_rejected_leave_refuses_new_proof(b):
    """驳回是「这件事不批了」：再补证明不会重审，只会让人以为还有转机"""
    c = as_user(b, COMMITTEE)
    batch_no = submit_batch(c, [FIRST]).json()["batch_no"]
    c.close()

    assert b.client.post(f"/api/leaves/batches/{batch_no}/accept").status_code == 200
    assert b.client.post(
        f"/api/leaves/batches/{batch_no}/reject", json={"reason": "时间冲突"},
    ).status_code == 200

    leave_id = b.rows("select id from leave_requests where batch_no = ?", batch_no)[0][0]
    r = b.client.post(
        f"/api/leaves/{leave_id}/proof",
        files={"proof": ("补.pdf", PDF, "application/pdf")},
    )
    assert r.status_code == 400, r.text
    assert "已驳回" in r.json()["detail"]


def test_a_proxy_record_shows_on_the_student_page_without_its_proof(b):
    """代理批到本人账上：带批号和代提人（前端打「代理」标记），证明材料不给本人"""
    c = as_user(b, COMMITTEE)
    batch_no = submit_batch(c, [FIRST], proof=PDF).json()["batch_no"]
    c.close()

    student = as_user(b, FIRST)
    rows = student.get("/api/leaves/my").json()
    assert len(rows) == 1
    row = rows[0]
    assert row["batch_no"] == batch_no, "少了批号，前端认不出这条是代提的"
    assert row["proxy_by_name"] == COMMITTEE[1]

    # 证明材料是代提人传的一份、同批共用，本人取不到（前端也不给按钮）
    assert student.get(f"/api/leaves/{row['id']}/proof").status_code == 403
    student.close()

    # 自己交的单人申请批号是空串：前端靠它区分代理/本人
    solo = as_user(b, SECOND)
    data = {
        "leave_type": "病假",
        "start_at": "2026-11-20 08:00:00",
        "end_at": "2026-11-21 18:00:00",
        "reason": "发烧",
    }
    assert solo.post("/api/leaves", data=data).status_code == 200
    assert solo.get("/api/leaves/my").json()[0]["batch_no"] == ""
    solo.close()
