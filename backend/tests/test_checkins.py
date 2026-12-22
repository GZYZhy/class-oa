"""签到式点名的回归：发布、站内信、签到、定位、照片与结算

    cd backend && python -m pytest tests/test_checkins.py -q

盯的是结算规则本身（用户口径）：

- 签到了 → 「到」。持有有效请假的人**同样能签**，签了也算「到」；
- 没签、且截止那一刻在已批准请假区间内 → 「请假」；
- 其余 → 「无应答」。

第二容易写丢的是结算的参考时刻：要按 `closed_at or end_at` 算，不是按
「懒结算碰巧被触发的那一刻」算 —— 否则班委隔一天才打开考勤页，截止之后
才开始的请假会被误算进来，而且这种错在页面上看不出来，只是一片「请假」。

第三个坑是路由顺序：`/public/{code}` 必须排在 `/{checkin_id}` 前面，
不然公开页会撞上数字解析直接 422（本文件第一条用例就用未登录请求兜住它）。
"""
import base64
import hashlib
import hmac
import time
from datetime import datetime, timedelta
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from conftest import png_bytes

PW = "initpass123"
ADMIN = "2024000001"
ADMIN_PW = "010001"

# 学号 → 姓名。密码是身份证后 6 位，即 010002 起的这一串
PEOPLE = [
    ("2024000002", "学生02"),
    ("2024000003", "学生03"),
    ("2024000004", "学生04"),
    ("2024000005", "学生05"),
    ("2024000006", "学生06"),
]
# 身份证是「11010120050101」+ 学号后四位，所以后六位是 01 + 后四位
STUDENT_PW = {no: "01" + no[-4:] for no, _ in PEOPLE}

# 发布时用的坐标（武汉一带随便取的一点，GCJ-02）
LAT, LNG = 30.5000, 114.3000
PNG = png_bytes()


def _world(backend, db_name, **env):
    """初始化完毕、库里 1 个管理员 + 5 个学生，管理员已登录（同 test_polls）

    `**env` 原样传给后端子进程；测开页凭证时要把 SESSION_SECRET_KEY 钉死，
    测试进程才签得出服务端认得出的 Cookie。
    """
    b = backend(db=db_name, BOOTSTRAP_PASSWORD=PW, **env)
    assert b.login(password=PW).status_code == 200

    r = b.client.post("/api/students", json={
        "student_no": ADMIN, "name": "甲", "id_card": "110101200501010001",
    })
    assert r.status_code < 300, r.text

    for no, name in PEOPLE:
        r = b.client.post("/api/students", json={
            "student_no": no,
            "name": name,
            "id_card": f"11010120050101{no[-4:]}",
        })
        assert r.status_code < 300, r.text

    assert b.client.post("/api/setup/finish", json={"admin_student_no": ADMIN}).status_code == 200
    b.logout()
    assert b.login(student_no=ADMIN, password=ADMIN_PW).status_code == 200
    return b


@pytest.fixture
def cb(backend):
    return _world(backend, "checkins.db")


# ---------- 小工具 ----------

def _login(b, student_no):
    b.logout()
    r = b.login(student_no=student_no, password=STUDENT_PW[student_no])
    assert r.status_code == 200, r.text


def _as_admin(b):
    b.logout()
    assert b.login(student_no=ADMIN, password=ADMIN_PW).status_code == 200


def _end_at(minutes=30):
    return datetime.now() + timedelta(minutes=minutes)


def _create(b, targets, *, minutes=30, title="晚点名", remark="宿舍区集合",
            require_photo=False, camera_only=None, location=None, end_at=None,
            start_at=None, notify_on_start=None, grace_minutes=None, late_minutes=None, mode="fixed", qr_interval=30):
    payload = {
        "title": title,
        "mode": mode,
        "qr_interval": qr_interval,
        "remark": remark,
        "targets": list(targets),
        "end_at": (end_at or _end_at(minutes)).strftime("%Y-%m-%dT%H:%M:%S"),
        "require_photo": require_photo,
        "location": location,
    }
    if grace_minutes is not None:
        payload["grace_minutes"] = grace_minutes
    if late_minutes is not None:
        payload["late_minutes"] = late_minutes
    # 不传 = 走 schema 的默认值（现场拍摄），用来验证默认口径
    if camera_only is not None:
        payload["camera_only"] = camera_only
    # 不传 = 发布即可签（老前端的写法），新前端总会带上
    if start_at is not None:
        payload["start_at"] = start_at.strftime("%Y-%m-%dT%H:%M:%S")
    if notify_on_start is not None:
        payload["notify_on_start"] = notify_on_start
    r = b.client.post("/api/checkins", json=payload)
    assert r.status_code == 200, r.text
    return r.json()


def _upload_photo(b, code, photo=PNG):
    """先在选照片时上传，拿回签到用的令牌"""
    r = b.client.post(
        f"/api/checkins/public/{code}/photo",
        files={"photo": ("签到.png", photo, "image/png")},
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _sign(b, code, *, lat=None, lng=None, photo_token=None):
    """提交签到。

    总带一个占位表单字段：Starlette 在 Content-Type 不是表单时会抛断言，
    而 FastAPI 的 Form(None) 只认 multipart / urlencoded。真实前端用 FormData
    没这个问题，测试里空 body 会直接 500，别被误导成「签到接口炸了」。
    """
    data = {"source": "test"}
    if lat is not None:
        data["lat"] = str(lat)
    if lng is not None:
        data["lng"] = str(lng)
    if photo_token:
        data["photo_token"] = photo_token
    return b.client.post(f"/api/checkins/public/{code}/sign", data=data)


def _add_leave(b, student_no, start, end, status="approved"):
    """直接往库里塞一条请假。接口那条链路（审批、签字）不是本文件要测的"""
    sid = b.rows("SELECT id FROM students WHERE student_no=?", student_no)[0][0]
    name = dict(PEOPLE).get(student_no, "")
    fmt = "%Y-%m-%d %H:%M:%S.%f"
    b.run(
        "INSERT INTO leave_requests "
        "(student_id, student_no, student_name, leave_type, start_at, end_at, "
        " reason, status, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        sid, student_no, name, "事假",
        start.strftime(fmt), end.strftime(fmt), "回家", status,
        datetime.now().strftime(fmt),
    )


def _force_end(b, checkin_id, past_minutes=5):
    """把截止时间拨到过去，模拟「到点」；结算由下一次读接口触发"""
    end_at = datetime.now() - timedelta(minutes=past_minutes)
    b.run(
        "UPDATE checkins SET end_at=? WHERE id=?",
        end_at.strftime("%Y-%m-%d %H:%M:%S.%f"), checkin_id,
    )


def _open_token(secret, checkin_id, opened_at, student_no=""):
    """照后端 `_open_token` 的样子签一张开页凭证

    只有显式配了 SESSION_SECRET_KEY 的用例才能调 —— 平时服务端密钥是启动时
    随机生成、存在数据目录里的，测试进程拿不到，也不该去拿。
    """
    payload = f"{checkin_id}:{student_no}:{int(opened_at.timestamp())}"
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    return base64.urlsafe_b64encode(f"{payload}:{sig}".encode()).decode()


def _attendance_of(b, scope):
    """拉考勤列表（内部会先做懒结算），返回 scope 对应的那一条"""
    r = b.client.get("/api/attendance")
    assert r.status_code == 200, r.text
    return next((x for x in r.json()["items"] if x["scope"] == scope), None)


# ---------- 发布与权限 ----------

def test_create_returns_code_and_link(cb):
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])
    code = checkin["code"]

    assert code and len(code) >= 10
    base = str(cb.client.base_url).rstrip("/")
    # 分享地址是真实路径：服务器能按场次写 meta，微信抓得到卡片
    assert checkin["link"] == f"{base}/share/checkin/{code}"
    assert checkin["status"] == "ongoing"
    assert checkin["target_count"] == 2
    assert checkin["signed_count"] == 0
    assert checkin["created_by_no"] == ADMIN
    # 姓名以 Student 表为准
    assert {t["student_name"] for t in checkin["targets"]} == {"学生02", "学生03"}
    assert all(t["signed_at"] is None for t in checkin["targets"])

    # 普通学生既不能发布，也看不到班委端的列表
    _login(cb, PEOPLE[0][0])
    r = cb.client.post("/api/checkins", json={
        "title": "偷偷点名", "targets": [PEOPLE[0][0]],
        "end_at": _end_at().strftime("%Y-%m-%dT%H:%M:%S"),
    })
    assert r.status_code == 403, r.text
    assert cb.client.get("/api/checkins").status_code == 403


def test_share_link_redirects_and_meta_is_server_rendered(cb):
    """旧地址 302 到真实路径；新 meta 由服务端渲染，爬虫能读到"""
    checkin = _create(cb, [PEOPLE[0][0]], title="周六晚点名")

    r = cb.client.get(f"/api/checkins/share/{checkin['code']}")
    assert r.status_code == 302
    assert r.headers["location"].endswith(f"/share/checkin/{checkin['code']}")

    r = cb.client.get(f"/api/share-meta/share/checkin/{checkin['code']}")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    html = r.text
    assert "<title>签到：周六晚点名</title>" in html
    assert '<meta property="og:title" content="签到：周六晚点名">' in html
    assert 'name="robots" content="index,follow"' in html
    # 卡片描述里带上人数和截止时间，转发出去能看出是什么
    assert "og:description" in html and "应到 1 人" in html
    assert "icons/share-512.jpg" in html, "卡片图用优化过的 512 JPEG，小图或大文件微信都可能不显示"
    assert f"/share/checkin/{checkin['code']}" in html
    # 不存在的 code：和公开信息接口一样 404，不泄露「有这一场」
    assert cb.client.get("/api/checkins/share/does-not-exist").status_code == 404


def test_pause_blocks_sign_and_resume_allows_it(cb):
    """暂停期间不能签到；恢复后照常能签，重复暂停幂等"""
    checkin = _create(cb, [PEOPLE[0][0]], title="暂停测试")

    r = cb.client.post(f"/api/checkins/{checkin['id']}/pause")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paused"
    # 再点一次暂停：不报错，也不改暂停时刻
    assert cb.client.post(f"/api/checkins/{checkin['id']}/pause").json()["status"] == "paused"

    _login(cb, PEOPLE[0][0])
    data = cb.client.get(f"/api/checkins/public/{checkin['code']}").json()
    assert data["status"] == "paused"
    assert data["can_sign"] is False
    r = _sign(cb, checkin["code"])
    assert r.status_code == 400
    assert "暂停" in r.json()["detail"]

    _as_admin(cb)
    r = cb.client.post(f"/api/checkins/{checkin['id']}/resume")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ongoing"

    _login(cb, PEOPLE[0][0])
    assert _sign(cb, checkin["code"]).status_code == 200


def test_paused_checkin_still_settles_at_end(cb):
    """暂停中到了截止时间：照常结算，不会因为锁着就永远挂着"""
    checkin = _create(cb, [PEOPLE[0][0]], title="暂停到点")
    assert cb.client.post(f"/api/checkins/{checkin['id']}/pause").status_code == 200
    _force_end(cb, checkin["id"])

    data = cb.client.get(f"/api/checkins/public/{checkin['code']}").json()
    assert data["status"] == "ended"
    overview = cb.client.get("/api/attendance/overview").json()
    row = next(i for i in overview["items"] if i["type"] == "checkin")
    assert row["status"] == "ended"

    # 恢复是无条件的（和投票 unlock 一样），但状态早已是已结束
    r = cb.client.post(f"/api/checkins/{checkin['id']}/resume")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ended"


def test_pause_rejects_pending_and_ended(cb):
    pending = _create(
        cb, [PEOPLE[0][0]], title="未开始",
        start_at=_end_at(20), end_at=_end_at(40),
    )
    r = cb.client.post(f"/api/checkins/{pending['id']}/pause")
    assert r.status_code == 400
    assert "进行中" in r.json()["detail"]

    ended = _create(cb, [PEOPLE[0][0]], title="已结束")
    _force_end(cb, ended["id"])
    cb.client.get(f"/api/checkins/public/{ended['code']}")
    r = cb.client.post(f"/api/checkins/{ended['id']}/pause")
    assert r.status_code == 400


def test_share_page_works_before_and_after_end(cb):
    """未开始 / 已结束的签到，转发出去的微信卡片也要正常"""
    pending = _create(
        cb, [PEOPLE[0][0]], title="未开始签到",
        start_at=_end_at(20), end_at=_end_at(40),
    )
    r = cb.client.get(f"/api/share-meta/share/checkin/{pending['code']}")
    assert r.status_code == 200, r.text
    assert '<meta property="og:title" content="签到：未开始签到">' in r.text
    assert "未开始" in r.text

    ended = _create(cb, [PEOPLE[0][0]], title="已经结束的签到")
    _force_end(cb, ended["id"])
    r = cb.client.get(f"/api/share-meta/share/checkin/{ended['code']}")
    assert r.status_code == 200, r.text
    assert '<meta property="og:title" content="签到：已经结束的签到">' in r.text
    assert "已结束" in r.text


def test_location_radius_bounds_and_default(cb):
    """允许半径限制在 100 米～10 公里，不传时默认 500 米"""
    payload = {
        "title": "范围测试",
        "targets": [PEOPLE[0][0]],
        "end_at": _end_at().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    for radius in (99, 10001):
        r = cb.client.post("/api/checkins", json={
            **payload,
            "location": {"lat": LAT, "lng": LNG, "radius_m": radius, "name": "地点"},
        })
        assert r.status_code == 422, f"radius={radius}: {r.text}"

    r = cb.client.post("/api/checkins", json={
        **payload,
        "location": {"lat": LAT, "lng": LNG, "name": "地点"},
    })
    assert r.status_code == 200, r.text
    assert r.json()["location"]["radius_m"] == 500


def test_my_attendance_lists_only_my_checkins(cb):
    """学生端考勤情况：有自己那一行的签到才出现，结算后也不重复成两条"""
    checkin = _create(cb, [PEOPLE[0][0]])

    _login(cb, PEOPLE[0][0])
    data = cb.client.get("/api/attendance/mine").json()
    assert data["total"] == 1
    row = data["items"][0]
    assert (row["type"], row["category"], row["status_label"]) == ("checkin", "签到", "未签到")
    assert row["scope"] == "1人"

    # 签完只圈了一个人，会立即结算；仍应只有签到这一行
    assert _sign(cb, checkin["code"]).status_code == 200
    data = cb.client.get("/api/attendance/mine").json()
    assert data["total"] == 1
    assert data["items"][0]["status_label"] == "到"

    # 没被圈进范围的另一名学生看不到这次签到
    _login(cb, PEOPLE[1][0])
    assert cb.client.get("/api/attendance/mine").json()["total"] == 0


def test_scope_says_league_only_when_whole_group(cb):
    """只圈了一名团员时显示「1人」，圈了全部团员才显示「团员」"""
    cb.run(
        "UPDATE students SET political_status='共青团员' WHERE student_no IN (?,?)",
        PEOPLE[0][0], PEOPLE[1][0],
    )
    one = _create(cb, [PEOPLE[0][0]])
    both = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])

    _login(cb, PEOPLE[0][0])
    items = cb.client.get("/api/attendance/mine").json()["items"]
    by_id = {(i["type"], i["id"]): i for i in items}
    assert by_id[("checkin", one["id"])]["scope"] == "1人"
    assert by_id[("checkin", both["id"])]["scope"] == "团员"

    # 班委端合并列表的「范围」列用同一套简语
    _as_admin(cb)
    overview = {
        i["id"]: i for i in cb.client.get("/api/attendance/overview").json()["items"]
        if i["type"] == "checkin"
    }
    assert overview[one["id"]]["scope_label"] == "1人"
    assert overview[both["id"]]["scope_label"] == "团员"


def test_create_rejects_past_end_and_unknown_student(cb):
    past = datetime.now() - timedelta(minutes=1)
    r = cb.client.post("/api/checkins", json={
        "title": "迟到", "targets": [PEOPLE[0][0]],
        "end_at": past.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    assert r.status_code == 400
    assert "截止时间" in r.json()["detail"]

    r = cb.client.post("/api/checkins", json={
        "title": "幽灵", "targets": ["9999999999"],
        "end_at": _end_at().strftime("%Y-%m-%dT%H:%M:%S"),
    })
    assert r.status_code == 400
    assert "不在名单中" in r.json()["detail"]

    # 带时区的写法直接拒：naive 的 now() 和 aware 的时间没法比
    r = cb.client.post("/api/checkins", json={
        "title": "时区", "targets": [PEOPLE[0][0]],
        "end_at": "2099-01-01T10:00:00+08:00",
    })
    assert r.status_code == 400
    assert "不带时区" in r.json()["detail"]


def test_start_time_is_rejected_when_not_before_end(cb):
    end = _end_at()
    r = cb.client.post("/api/checkins", json={
        "title": "开始晚于截止", "targets": [PEOPLE[0][0]],
        "start_at": end.strftime("%Y-%m-%dT%H:%M:%S"),
        "end_at": end.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    assert r.status_code == 400
    assert "开始时间必须早于截止时间" in r.json()["detail"]


def test_checkin_stays_pending_until_start_time(cb):
    """定在以后开始的签到：公开页只显示「未开始」，签到和传照片都拒

    到点后把库里的开始时间拨到过去，同一份数据立刻变成进行中并能签 ——
    状态完全由 start_at 推出来，不需要任何定时任务去「开启」。
    """
    start = datetime.now() + timedelta(minutes=10)
    checkin = _create(
        cb, [PEOPLE[0][0]], start_at=start, end_at=start + timedelta(minutes=30)
    )
    assert checkin["status"] == "pending"
    assert checkin["start_at"] is not None

    public = cb.client.get(f"/api/checkins/public/{checkin['code']}").json()
    assert public["status"] == "pending"
    assert public["start_at"] is not None
    assert public["can_sign"] is False

    _login(cb, PEOPLE[0][0])
    public = cb.client.get(f"/api/checkins/public/{checkin['code']}").json()
    assert public["can_sign"] is False
    r = _sign(cb, checkin["code"])
    assert r.status_code == 400
    assert "还没开始" in r.json()["detail"]

    # 考勤列表也认这个状态，并带上开始时间；时间列前端据此显示「开始」
    _as_admin(cb)
    items = cb.client.get("/api/attendance/overview").json()["items"]
    row = next(x for x in items if x["type"] == "checkin" and x["id"] == checkin["id"])
    assert row["status"] == "pending"
    assert row["start_at"] is not None

    # 到点：把开始时间拨到过去再签
    past = datetime.now() - timedelta(minutes=1)
    cb.run(
        "UPDATE checkins SET start_at=? WHERE id=?",
        past.strftime("%Y-%m-%d %H:%M:%S.%f"), checkin["id"],
    )
    _login(cb, PEOPLE[0][0])
    assert cb.client.get(f"/api/checkins/public/{checkin['code']}").json()["status"] == "ongoing"
    assert _sign(cb, checkin["code"]).status_code == 200


# ---------- 站内信 ----------

def test_targets_and_creator_in_range_get_inbox_message(cb):
    checkin = _create(cb, [PEOPLE[0][0], ADMIN])
    code = checkin["code"]

    _login(cb, PEOPLE[0][0])
    r = cb.client.get("/api/inbox")
    assert r.status_code == 200, r.text
    hits = [m for m in r.json()["items"] if m["title"] == "新签到：晚点名"]
    assert len(hits) == 1, "目标学生应当收到一条站内信"
    assert hits[0]["page"] == f"/share/checkin/{code}"
    assert hits[0]["level"] == "timeSensitive"

    # 发布人自己在范围内时同样要签到，也该收到这条信
    _as_admin(cb)
    r = cb.client.get("/api/inbox")
    assert r.status_code == 200, r.text
    hits = [m for m in r.json()["items"] if m["title"] == "新签到：晚点名"]
    assert len(hits) == 1, "发布人在范围内时应当收到站内信"

    # 不在范围内就不发（再发一次，范围只有别人）
    _create(cb, [PEOPLE[1][0]], title="晚点名二")
    r = cb.client.get("/api/inbox")
    hits = [m for m in r.json()["items"] if m["title"] == "新签到：晚点名二"]
    assert not hits, "不在范围内的发布人不该收到"


def _tick(b, now=None):
    """在测试进程里对测试库跑一轮开始提醒（后台线程被关掉了）"""
    from app.services import start_notify_service as sns

    engine = create_engine(f"sqlite:///{b.db}")
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        return sns.tick(now=now or datetime.now(), db=db)
    finally:
        db.close()


def test_future_checkin_reminds_at_start_time(cb):
    """未来开始的签到：创建时不发，到点发一次，重复巡检不补发"""
    start = datetime.now() + timedelta(minutes=10)
    checkin = _create(
        cb, [PEOPLE[0][0]], start_at=start,
        end_at=start + timedelta(minutes=30), title="未来签到",
    )
    assert checkin["notify_on_start"] is True
    assert checkin["start_notified_at"] is None

    _login(cb, PEOPLE[0][0])
    assert not [m for m in cb.client.get("/api/inbox").json()["items"]
                if m["title"] == "签到开始：未来签到"]

    _as_admin(cb)
    assert _tick(cb, now=start - timedelta(seconds=1)) == 0
    assert _tick(cb, now=start + timedelta(seconds=1)) == 1
    assert _tick(cb, now=start + timedelta(seconds=2)) == 0, "不能重复发"

    _login(cb, PEOPLE[0][0])
    hits = [m for m in cb.client.get("/api/inbox").json()["items"]
            if m["title"] == "签到开始：未来签到"]
    assert len(hits) == 1
    assert hits[0]["page"] == f"/share/checkin/{checkin['code']}"
    assert cb.rows("SELECT start_notified_at FROM checkins WHERE id = ?",
                   checkin["id"])[0][0] is not None


def test_checkin_can_skip_start_reminder(cb):
    """把「开始提醒」关掉：现在发布不发，到点也不发"""
    checkin = _create(cb, [PEOPLE[0][0]], title="不提醒签到", notify_on_start=False)
    assert checkin["notify_on_start"] is False

    _login(cb, PEOPLE[0][0])
    assert not [m for m in cb.client.get("/api/inbox").json()["items"]
                if m["title"].endswith("不提醒签到")]

    _as_admin(cb)
    _tick(cb)
    _login(cb, PEOPLE[0][0])
    assert not [m for m in cb.client.get("/api/inbox").json()["items"]
                if m["title"].endswith("不提醒签到")]


def test_future_checkin_without_reminder_stays_silent(cb):
    start = datetime.now() + timedelta(minutes=10)
    _create(cb, [PEOPLE[0][0]], start_at=start,
            end_at=start + timedelta(minutes=30), title="安静签到",
            notify_on_start=False)

    _as_admin(cb)
    assert _tick(cb, now=start + timedelta(seconds=1)) == 0
    _login(cb, PEOPLE[0][0])
    assert not [m for m in cb.client.get("/api/inbox").json()["items"]
                if m["title"].endswith("安静签到")]


# ---------- 签到结果通知 ----------

def _result_tick(b, now=None):
    """在测试进程里跑一轮签到结果通知（后台线程在测试里关掉了）"""
    from app.services import checkin_result_notify_service as crs

    engine = create_engine(f"sqlite:///{b.db}")
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        return crs.tick(now=now or datetime.now(), db=db)
    finally:
        db.close()


def _inbox_titles(b, title):
    return b.rows("SELECT student_no, body FROM inbox_messages WHERE title = ?", title)


def test_natural_end_notifies_initiator_with_attendance_and_absent_names(cb):
    """宽限和迟到期都结束后通知发起人：实到人数 + 无应答名单（只写名字），不发起人无需重复。"""
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0], PEOPLE[2][0]], title="自然结束通知",
                      grace_minutes=5, late_minutes=5)
    cid = checkin["id"]
    now = datetime.now()
    close = datetime.fromisoformat(checkin["close_at"])
    _add_leave(cb, PEOPLE[1][0], now - timedelta(hours=1), close + timedelta(hours=1))
    _login(cb, PEOPLE[0][0])
    assert _sign(cb, checkin["code"]).status_code == 200
    _as_admin(cb)

    # 宽限期/迟到期尚未走完不通知
    assert _result_tick(cb, now=now) == 0
    assert not _inbox_titles(cb, "签到结束：自然结束通知")

    # 结束通知只读数据：不触发结算（该签到仍未结算）
    assert _result_tick(cb, now=close + timedelta(seconds=1)) == 1
    rows = _inbox_titles(cb, "签到结束：自然结束通知")
    assert len(rows) == 1 and rows[0][0] == ADMIN
    assert "实到 1 人" in rows[0][1]
    assert "无应答：学生04" in rows[0][1]
    assert PEOPLE[2][0] not in rows[0][1], "名单只写名字，不写学号"
    assert cb.rows("SELECT finalized_at FROM checkins WHERE id = ?", cid)[0][0] is None
    assert _result_tick(cb, now=close + timedelta(seconds=2)) == 0, "不能重复通知"


def test_manual_end_does_not_notify(cb):
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]], title="手动结束不通知")
    assert cb.client.post(f"/api/checkins/{checkin['id']}/close").status_code == 200
    close = datetime.fromisoformat(checkin["close_at"])
    _result_tick(cb, now=close + timedelta(minutes=1))
    assert not _inbox_titles(cb, "签到结束：手动结束不通知")


def test_all_arrived_notifies_with_leave_names_and_keeps_settlement(cb):
    """应到人员（排除有效请假）到齐立即通知，正文写请假名单，但不提前结算。"""
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0], PEOPLE[2][0]], title="到齐通知",
                      grace_minutes=5, late_minutes=5)
    cid = checkin["id"]
    now = datetime.now()
    close = datetime.fromisoformat(checkin["close_at"])
    _add_leave(cb, PEOPLE[2][0], now - timedelta(hours=1), close + timedelta(hours=1))

    _login(cb, PEOPLE[0][0])
    assert _sign(cb, checkin["code"]).status_code == 200
    assert not _inbox_titles(cb, "签到到齐：到齐通知")
    _login(cb, PEOPLE[1][0])
    assert _sign(cb, checkin["code"]).status_code == 200

    rows = _inbox_titles(cb, "签到到齐：到齐通知")
    assert len(rows) == 1 and rows[0][0] == ADMIN
    assert "请假：学生04" in rows[0][1]
    assert PEOPLE[2][0] not in rows[0][1]
    assert cb.rows("SELECT finalized_at FROM checkins WHERE id = ?", cid)[0][0] is None, "通知不提前结算"
    assert _result_tick(cb, now=datetime.now()) == 0, "到齐通知不能重复"


def test_all_arrived_without_leave_still_notifies_once(cb):
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]], title="全员到齐")
    for no in (PEOPLE[0][0], PEOPLE[1][0]):
        _login(cb, no)
        assert _sign(cb, checkin["code"]).status_code == 200
    rows = _inbox_titles(cb, "签到到齐：全员到齐")
    assert len(rows) == 1 and rows[0][0] == ADMIN
    assert "请假：" not in rows[0][1]
    # 全员到齐后现有逻辑会提前结束；手动/提前结束都不再补发自然结束通知
    assert cb.rows("SELECT finalized_at FROM checkins WHERE id = ?", checkin["id"])[0][0] is not None
    _result_tick(cb, now=datetime.now() + timedelta(hours=1))
    assert not _inbox_titles(cb, "签到结束：全员到齐")


# ---------- 公开信息 ----------

def test_public_info_works_anonymously(cb):
    checkin = _create(cb, [PEOPLE[0][0]])
    code = checkin["code"]
    cb.logout()

    # 未登录可看（这条同时兜住路由顺序：撞上 /{checkin_id} 会是 422 而不是 200）
    r = cb.client.get(f"/api/checkins/public/{code}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["title"] == "晚点名"
    assert data["is_login"] is False
    assert data["is_target"] is False
    assert data["can_sign"] is False

    assert cb.client.get("/api/checkins/public/notthere").status_code == 404

    _login(cb, PEOPLE[0][0])
    data = cb.client.get(f"/api/checkins/public/{code}").json()
    assert data["is_login"] is True
    assert data["is_target"] is True
    assert data["can_sign"] is True

    _login(cb, PEOPLE[4][0])   # 不在范围内
    data = cb.client.get(f"/api/checkins/public/{code}").json()
    assert data["is_target"] is False
    assert data["can_sign"] is False


def test_public_info_still_readable_after_end(cb):
    """截止之后链接照样能打开：地点、地图和要求的字段都还在，只是不能再签"""
    loc = {"lat": LAT, "lng": LNG, "radius_m": 100, "name": "一公寓门口"}
    checkin = _create(cb, [PEOPLE[0][0]], require_photo=True, location=loc)
    _force_end(cb, checkin["id"])
    cb.logout()

    r = cb.client.get(f"/api/checkins/public/{checkin['code']}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "ended"
    assert data["title"] == "晚点名"
    assert data["require_photo"] is True
    assert data["location"] == {
        "lat": LAT, "lng": LNG, "radius_m": 100, "name": "一公寓门口",
    }
    assert data["can_sign"] is False


def test_photo_camera_only_defaults_on_and_can_be_turned_off(cb):
    """照片默认「只能现场拍」：不传就是开启，显式传 False 才是普通选图。

    不要求照片时这个开关没有意义，后端一律归零，免得库里留着
    「不要求照片，但照片必须现场拍」这种自相矛盾的组合。
    """
    default = _create(cb, [PEOPLE[0][0]], require_photo=True)
    assert default["require_photo"] is True
    assert default["camera_only"] is True

    off = _create(cb, [PEOPLE[0][0]], require_photo=True, camera_only=False)
    assert off["camera_only"] is False
    # 公开页（学生端真正读的那份）要和详情同一个值，否则前端白改
    public = cb.client.get(f"/api/checkins/public/{off['code']}")
    assert public.status_code == 200, public.text
    assert public.json()["camera_only"] is False

    no_photo = _create(cb, [PEOPLE[0][0]], require_photo=False, camera_only=True)
    assert no_photo["require_photo"] is False
    assert no_photo["camera_only"] is False


# ---------- 签到 ----------

def test_sign_success_repeat_and_outsider(cb):
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])
    code = checkin["code"]

    cb.logout()
    assert _sign(cb, code).status_code == 401, "未登录不能签到"

    _login(cb, PEOPLE[0][0])
    r = _sign(cb, code)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["signed_at"] is not None
    assert data["can_sign"] is False

    r = _sign(cb, code)
    assert r.status_code == 400
    assert "已签到" in r.json()["detail"]

    _login(cb, PEOPLE[4][0])
    r = _sign(cb, code)
    assert r.status_code == 400
    assert "不在本次签到范围内" in r.json()["detail"]


def test_location_radius_and_distance(cb):
    loc = {"lat": LAT, "lng": LNG, "radius_m": 100, "name": "宿舍楼下"}
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]], location=loc)
    code = checkin["code"]
    assert checkin["location"]["radius_m"] == 100

    # 考勤列表也要带上分享弹窗重新打开时需要的备注与要求
    overview = cb.client.get("/api/attendance/overview").json()
    row = next(i for i in overview["items"] if i["type"] == "checkin")
    assert row["remark"] == "宿舍区集合"
    assert row["require_photo"] is False
    assert row["location"]["radius_m"] == 100

    _login(cb, PEOPLE[0][0])
    # 没带坐标直接拒
    r = _sign(cb, code)
    assert r.status_code == 400
    assert "需要获取你的位置" in r.json()["detail"]

    # 半径外（纬度差 0.01° ≈ 1.1 公里）
    r = _sign(cb, code, lat=LAT + 0.01, lng=LNG)
    assert r.status_code == 400
    assert "超出允许范围" in r.json()["detail"]

    # 半径内（约 55 米）
    r = _sign(cb, code, lat=LAT + 0.0005, lng=LNG)
    assert r.status_code == 200, r.text
    distance = r.json()["my_distance_m"]
    assert 30 <= distance <= 80, distance

    _login(cb, PEOPLE[1][0])
    r = cb.client.get(f"/api/checkins/public/{code}")
    assert r.json()["my_distance_m"] is None


def test_photo_required_and_photo_access(cb):
    checkin = _create(cb, [PEOPLE[0][0]], require_photo=True)
    code = checkin["code"]

    _login(cb, PEOPLE[0][0])
    r = _sign(cb, code)
    assert r.status_code == 400
    assert "需要上传一张照片" in r.json()["detail"]

    token = _upload_photo(cb, code)
    r = _sign(cb, code, photo_token=token)
    assert r.status_code == 200, r.text

    # 照片确实落进了 CHECKIN_DIR（conftest 把它指到临时目录的 checkins 下）
    rows = cb.rows(
        "SELECT photo_file FROM checkin_targets WHERE student_no=?", PEOPLE[0][0]
    )
    assert rows and rows[0][0]
    path = cb.db.parent / "checkins" / rows[0][0]
    assert path.is_file() and path.read_bytes() == PNG

    # 班委能看，普通学生不能
    _as_admin(cb)
    r = cb.client.get(f"/api/checkins/{checkin['id']}/targets/{PEOPLE[0][0]}/photo")
    assert r.status_code == 200
    assert r.content == PNG
    assert r.headers.get("cache-control") == "no-store"

    # 打包下载：一张一份，文件名是「学号_姓名 + 原后缀」
    packed = cb.client.get(f"/api/checkins/{checkin['id']}/photos/export")
    assert packed.status_code == 200, packed.text
    assert packed.headers["content-type"] == "application/zip"
    bundle = ZipFile(BytesIO(packed.content))
    names = bundle.namelist()
    assert names == [f"{PEOPLE[0][0]}_学生02.png"], names
    assert bundle.read(names[0]) == PNG

    _login(cb, PEOPLE[1][0])
    r = cb.client.get(f"/api/checkins/{checkin['id']}/targets/{PEOPLE[0][0]}/photo")
    assert r.status_code == 403
    # 整包下载同样只给班委及以上
    assert cb.client.get(f"/api/checkins/{checkin['id']}/photos/export").status_code == 403


def test_photo_export_without_photos_is_404(cb):
    """没人传照片时明说「没有可下载的照片」，不给一个空 zip"""
    checkin = _create(cb, [PEOPLE[0][0]])
    _as_admin(cb)
    r = cb.client.get(f"/api/checkins/{checkin['id']}/photos/export")
    assert r.status_code == 404
    assert "没有可下载的照片" in r.json()["detail"]


def test_photo_uploaded_before_deadline_still_signs_after(cb):
    """照片选中就先传；截止前开始传的，传完过点也能签上，并改回「到」

    真实场景：19:59 开始传一张大照片，20:00 才传完、点签到。服务端收到
    「签到」时已经过点，但照片令牌签着 19:59 的上传开始时间，应当接受。
    """
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]], require_photo=True)
    code = checkin["code"]

    _login(cb, PEOPLE[0][0])
    token = _upload_photo(cb, code)

    # 别人的照片令牌不能用（学号对不上）
    _login(cb, PEOPLE[1][0])
    r = _sign(cb, code, photo_token=token)
    assert r.status_code == 400
    assert "照片凭证无效" in r.json()["detail"]

    # 改过令牌的签名也不行
    _login(cb, PEOPLE[0][0])
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    assert _sign(cb, code, photo_token=tampered).status_code == 400

    # 把截止时间挪到「上传开始之后、现在之前」，再读一次考勤触发结算：
    # 这一刻本人还没签，结算会把他记成「无应答」
    end_at = datetime.now() + timedelta(seconds=1)
    cb.run(
        "UPDATE checkins SET end_at=? WHERE id=?",
        end_at.strftime("%Y-%m-%d %H:%M:%S.%f"),
        checkin["id"],
    )
    time.sleep(1.2)
    _as_admin(cb)
    assert _attendance_of(cb, "签到·2人") is not None
    # 列表里签到行的 id 不是考勤记录 id，明细要用 checkins 表里记的那个
    record_id = cb.rows(
        "SELECT attendance_record_id FROM checkins WHERE id=?", checkin["id"]
    )[0][0]
    assert record_id

    # 过了点，但照片是截止前开始传的：仍可签到，状态是「到」
    _login(cb, PEOPLE[0][0])
    r = _sign(cb, code, photo_token=token)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "ended"
    assert data["signed_at"] is not None

    # 结算生成的考勤明细跟着改回来，不能签到页说到、明细里却还是无应答
    _as_admin(cb)
    detail = cb.client.get(f"/api/attendance/{record_id}").json()
    items = {i["student_no"]: i["status"] for i in detail["items"]}
    assert items[PEOPLE[0][0]] == "present"
    assert items[PEOPLE[1][0]] == "absent"

    # 没带照片令牌的人，过了点就是不能签
    _login(cb, PEOPLE[1][0])
    r = _sign(cb, code)
    assert r.status_code == 400
    assert "已经结束" in r.json()["detail"]

    # 截止后才开始选照片上传，同样拒绝
    _as_admin(cb)
    ended = _create(cb, [PEOPLE[2][0]], require_photo=True)
    _force_end(cb, ended["id"])
    _login(cb, PEOPLE[2][0])
    r = cb.client.post(
        f"/api/checkins/public/{ended['code']}/photo",
        files={"photo": ("签到.png", PNG, "image/png")},
    )
    assert r.status_code == 400
    assert "已经结束" in r.json()["detail"]


def test_page_opened_before_deadline_signs_after_login(cb):
    """打开链接时还没登录：登录花掉的时间不该让人白跑一趟

    真实路径：群里发链接 → 学生点开（没登录，只看到标题和地点）→ 找学号、
    输密码 → 回来时截止时间已经过了。只要页面是截止前打开的，截止后 5 分钟内
    仍能签上，并且要求照片的也能在这段时间里传照片。
    """
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]], require_photo=True)
    code, cid = checkin["code"], checkin["id"]
    cookie_name = f"checkin_open_{cid}"

    # 游客点开链接：信息照常可读，同时拿到一张开页凭证
    cb.logout()
    assert cb.client.get(f"/api/checkins/public/{code}").status_code == 200
    assert cb.client.cookies.get(cookie_name), "进行中的页面打开时就该发凭证"

    # 登录期间截止时间到了
    end_at = datetime.now() + timedelta(seconds=1)
    cb.run(
        "UPDATE checkins SET end_at=? WHERE id=?",
        end_at.strftime("%Y-%m-%d %H:%M:%S.%f"), cid,
    )
    time.sleep(1.2)

    # 登录回来：页面已结束，但公开信息明说还在补签宽限内
    _login(cb, PEOPLE[0][0])
    data = cb.client.get(f"/api/checkins/public/{code}").json()
    assert data["status"] == "ended"
    assert data["grace_until"] is not None
    assert data["can_sign"] is True

    # 要求照片的签到：宽限内照片照样能传，传完再签
    token = _upload_photo(cb, code)
    r = _sign(cb, code, photo_token=token)
    assert r.status_code == 200, r.text
    assert r.json()["signed_at"] is not None
    # 结算已经跑过（这个人本来是「无应答」），签到后明细要改回「到」
    _as_admin(cb)
    record_id = cb.rows(
        "SELECT attendance_record_id FROM checkins WHERE id=?", cid
    )[0][0]
    detail = cb.client.get(f"/api/attendance/{record_id}").json()
    items = {i["student_no"]: i["status"] for i in detail["items"]}
    assert items[PEOPLE[0][0]] == "present"

    # 同浏览器里没打开过页面的人：清掉凭证后过了点就是签不上
    cb.client.cookies.delete(cookie_name)
    _login(cb, PEOPLE[1][0])
    data = cb.client.get(f"/api/checkins/public/{code}").json()
    assert data["grace_until"] is None
    assert data["can_sign"] is False
    r = _sign(cb, code)
    assert r.status_code == 400
    assert "已经结束" in r.json()["detail"]


def test_open_grace_is_bounded_and_forged_token_rejected(backend):
    """补签宽限有线：开页早于截止，但过了 5 分钟照样签不上；伪造凭证不算数

    服务端密钥在这里钉死，测试进程才签得出合法凭证 —— 正常部署时它是启动
    时随机生成的，外部拿不到，这正是伪造不了的原因。
    """
    secret = "checkins-grace-test-secret"
    cb = _world(backend, "checkin_grace.db", SESSION_SECRET_KEY=secret)
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])
    code, cid = checkin["code"], checkin["id"]
    cookie_name = f"checkin_open_{cid}"

    def set_end_and_cookie(reference, *, student_no=""):
        cb.run(
            "UPDATE checkins SET end_at=? WHERE id=?",
            reference.strftime("%Y-%m-%d %H:%M:%S.%f"), cid,
        )
        token = _open_token(secret, cid, reference - timedelta(minutes=1), student_no)
        cb.client.cookies.set(cookie_name, token, path="/api/checkins")
        return token

    # 40 分钟前截止：开页凭证是真的，但 5 分钟宽限早过了
    set_end_and_cookie(datetime.now() - timedelta(minutes=40))
    _login(cb, PEOPLE[0][0])
    data = cb.client.get(f"/api/checkins/public/{code}").json()
    assert data["status"] == "ended"
    assert data["grace_until"] is None
    assert data["can_sign"] is False
    r = _sign(cb, code)
    assert r.status_code == 400
    assert "已经结束" in r.json()["detail"]

    # 截止刚过 2 分钟：凭证本身合法，但故意改坏最后一个字符就不认了
    token = set_end_and_cookie(datetime.now() - timedelta(minutes=2))
    cb.client.cookies.set(
        cookie_name, token[:-1] + ("A" if token[-1] != "A" else "B"),
        path="/api/checkins",
    )
    r = _sign(cb, code)
    assert r.status_code == 400, "篡改过的凭证不能放行"
    assert "已经结束" in r.json()["detail"]

    # 换回真凭证：同一个截止时刻、同一个人，就签得上 —— 差别只在凭证
    cb.client.cookies.set(cookie_name, token, path="/api/checkins")
    data = cb.client.get(f"/api/checkins/public/{code}").json()
    assert data["grace_until"] is not None
    assert data["can_sign"] is True
    r = _sign(cb, code)
    assert r.status_code == 200, r.text


# ---------- 结算 ----------

def test_settlement_three_states(cb):
    # 02 签到；03、04 有已批准请假但不签；05 没假也不签
    checkin = _create(cb, [no for no, _ in PEOPLE[:4]])
    code, cid = checkin["code"], checkin["id"]

    now = datetime.now()
    _add_leave(cb, PEOPLE[1][0], now - timedelta(hours=1), now + timedelta(hours=2))
    _add_leave(cb, PEOPLE[2][0], now - timedelta(hours=1), now + timedelta(hours=2))

    _login(cb, PEOPLE[0][0])
    assert _sign(cb, code).status_code == 200

    _force_end(cb, cid)
    _as_admin(cb)

    record = _attendance_of(cb, "签到·4人")
    assert record is not None, "到点后应自动生成一条签到考勤"
    assert record["total"] == 4

    detail = cb.client.get(f"/api/attendance/{record['id']}").json()
    status = {i["student_no"]: i["status"] for i in detail["items"]}
    assert status == {
        PEOPLE[0][0]: "present",
        PEOPLE[1][0]: "leave",
        PEOPLE[2][0]: "leave",
        PEOPLE[3][0]: "absent",
    }

    # 签到本身也翻成已结束，详情里请假标记对得上
    data = cb.client.get(f"/api/checkins/{cid}").json()
    assert data["status"] == "ended"
    assert data["finalized_at"] is not None
    by_no = {t["student_no"]: t for t in data["targets"]}
    assert by_no[PEOPLE[0][0]]["signed_at"] is not None
    assert by_no[PEOPLE[1][0]]["on_leave"] is True
    assert by_no[PEOPLE[3][0]]["on_leave"] is False


def test_student_on_leave_can_sign_and_counts_present(cb):
    checkin = _create(cb, [PEOPLE[0][0]])
    now = datetime.now()
    _add_leave(cb, PEOPLE[0][0], now - timedelta(hours=1), now + timedelta(hours=2))

    _login(cb, PEOPLE[0][0])
    r = cb.client.get(f"/api/checkins/public/{checkin['code']}")
    assert r.json()["on_leave"] is True, "有效请假不影响签到资格"

    r = _sign(cb, checkin["code"])
    assert r.status_code == 200, r.text

    _force_end(cb, checkin["id"])
    _as_admin(cb)
    record = _attendance_of(cb, "签到·1人")
    detail = cb.client.get(f"/api/attendance/{record['id']}").json()
    assert detail["items"][0]["status"] == "present", "签了就是到"


def test_close_ends_immediately_and_blocks_late_sign(cb):
    checkin = _create(cb, [PEOPLE[0][0]])
    cid = checkin["id"]

    r = cb.client.post(f"/api/checkins/{cid}/close")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "ended"
    assert data["finalized_at"] is not None

    # 提前结束也当场结算
    record = _attendance_of(cb, "签到·1人")
    assert record is not None
    detail = cb.client.get(f"/api/attendance/{record['id']}").json()
    assert detail["items"][0]["status"] == "absent"

    _login(cb, PEOPLE[0][0])
    r = _sign(cb, checkin["code"])
    assert r.status_code == 400
    assert "已经结束" in r.json()["detail"]

    # 再结束一次是 400，不是又生成一条考勤
    _as_admin(cb)
    assert cb.client.post(f"/api/checkins/{cid}/close").status_code == 400


def test_extend_deadline_by_five_minutes(cb):
    """截止前可以反复延 5 分钟；到点或结束后就不行了"""
    checkin = _create(cb, [PEOPLE[0][0]])
    cid = checkin["id"]
    old = datetime.fromisoformat(checkin["end_at"])

    r = cb.client.post(f"/api/checkins/{cid}/extend")
    assert r.status_code == 200, r.text
    new = datetime.fromisoformat(r.json()["end_at"])
    assert new - old == timedelta(minutes=5)

    # 无限续杯：再点一次还是 +5 分钟
    r = cb.client.post(f"/api/checkins/{cid}/extend")
    assert r.status_code == 200, r.text
    assert datetime.fromisoformat(r.json()["end_at"]) - new == timedelta(minutes=5)

    # 已经过了截止时间（哪怕还没懒结算）就不能再延长
    _force_end(cb, cid)
    r = cb.client.post(f"/api/checkins/{cid}/extend")
    assert r.status_code == 400
    assert "不能再延长" in r.json()["detail"]

    # 已结束的签到同样拒绝
    closed = _create(cb, [PEOPLE[1][0]], title="另一场")
    assert cb.client.post(f"/api/checkins/{closed['id']}/close").status_code == 200
    r = cb.client.post(f"/api/checkins/{closed['id']}/extend")
    assert r.status_code == 400
    assert "已经结束" in r.json()["detail"]

    # 普通学生没有这个权限
    _login(cb, PEOPLE[1][0])
    assert cb.client.post(f"/api/checkins/{closed['id']}/extend").status_code == 403


def test_extend_only_in_normal_period_and_shifts_all_phases(cb):
    """正常时段延长会把记到、迟到和关闭边界一起顺延；宽限期和迟到期内不允许。"""
    checkin = _create(cb, [PEOPLE[0][0]], grace_minutes=10, late_minutes=10)
    cid = checkin["id"]
    old_end = datetime.fromisoformat(checkin["end_at"])
    old_present = datetime.fromisoformat(checkin["present_until"])
    old_close = datetime.fromisoformat(checkin["close_at"])

    r = cb.client.post(f"/api/checkins/{cid}/extend")
    assert r.status_code == 200, r.text
    data = r.json()
    assert datetime.fromisoformat(data["end_at"]) - old_end == timedelta(minutes=5)
    assert datetime.fromisoformat(data["present_until"]) - old_present == timedelta(minutes=5)
    assert datetime.fromisoformat(data["close_at"]) - old_close == timedelta(minutes=5)
    assert data["can_extend"] is True

    # 拨进宽限期（宽限 10 分钟）：不能延长
    _force_end(cb, cid, past_minutes=2)
    assert cb.client.get(f"/api/checkins/{cid}").json()["can_extend"] is False
    r = cb.client.post(f"/api/checkins/{cid}/extend")
    assert r.status_code == 400
    assert "不能再延长" in r.json()["detail"]

    # 拨进迟到期（宽限 10 + 迟到 10，截止在 15 分钟前）：仍不能延长
    _force_end(cb, cid, past_minutes=15)
    r = cb.client.post(f"/api/checkins/{cid}/extend")
    assert r.status_code == 400
    assert "不能再延长" in r.json()["detail"]


def test_remind_only_unsigned_targets(cb):
    """提醒只发给还没签到的人，可以反复提醒；结束后不能提醒"""
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])
    cid = checkin["id"]

    _login(cb, PEOPLE[0][0])
    assert _sign(cb, checkin["code"]).status_code == 200
    _as_admin(cb)

    r = cb.client.post(f"/api/checkins/{cid}/remind")
    assert r.status_code == 200, r.text
    assert r.json()["reminded"] == 1

    # 没签到的那位收到提醒，已签到的那位不再被打扰
    _login(cb, PEOPLE[1][0])
    inbox = cb.client.get("/api/inbox").json()["items"]
    hits = [m for m in inbox if m["title"] == "提醒签到：晚点名"]
    assert len(hits) == 1
    assert hits[0]["page"] == f"/share/checkin/{checkin['code']}"

    _login(cb, PEOPLE[0][0])
    inbox = cb.client.get("/api/inbox").json()["items"]
    assert not [m for m in inbox if m["title"] == "提醒签到：晚点名"]

    # 反复提醒仍然只找没签的人
    _as_admin(cb)
    r = cb.client.post(f"/api/checkins/{cid}/remind")
    assert r.status_code == 200, r.text
    assert r.json()["reminded"] == 1

    # 结束后不能提醒
    closed = _create(cb, [PEOPLE[2][0]], title="即将结束")
    assert cb.client.post(f"/api/checkins/{closed['id']}/close").status_code == 200
    assert cb.client.post(f"/api/checkins/{closed['id']}/remind").status_code == 400

    # 普通学生没有这个权限
    _login(cb, PEOPLE[1][0])
    assert cb.client.post(f"/api/checkins/{cid}/remind").status_code == 403


def test_last_signature_ends_and_settles_immediately(cb):
    """应到的人都签完 → 不用等截止，立即结束并结算"""
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])

    _login(cb, PEOPLE[0][0])
    r = _sign(cb, checkin["code"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ongoing", "还有一个人没签，继续进行"

    _login(cb, PEOPLE[1][0])
    r = _sign(cb, checkin["code"])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "ended", "最后一个人签完应立即结束"
    assert data["signed_at"] is not None

    # 结算当场生成，所有人都算「到」
    _as_admin(cb)
    record = _attendance_of(cb, "签到·2人")
    detail = cb.client.get(f"/api/attendance/{record['id']}").json()
    assert {i["status"] for i in detail["items"]} == {"present"}

    # 已结束的签到不能再手动结束
    assert cb.client.post(f"/api/checkins/{checkin['id']}/close").status_code == 400


def test_deleting_generated_attendance_also_removes_checkin(cb):
    """删签到生成的那条考勤 = 删那次签到：链接、照片、考勤一起走

    统一列表里两种记录挨着排，用户分不清也不该关心谁是谁生成的。
    """
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]], require_photo=True)
    _login(cb, PEOPLE[0][0])
    token = _upload_photo(cb, checkin["code"])
    assert _sign(cb, checkin["code"], photo_token=token).status_code == 200
    _as_admin(cb)
    assert cb.client.post(f"/api/checkins/{checkin['id']}/close").status_code == 200
    record = _attendance_of(cb, "签到·2人")

    photo = cb.rows("SELECT photo_file FROM checkin_targets WHERE checkin_id=?",
                    checkin["id"])[0][0]
    photo_path = cb.db.parent / "checkins" / photo
    assert photo_path.is_file()

    r = cb.client.delete(f"/api/attendance/{record['id']}")
    assert r.status_code == 200, r.text
    assert cb.client.get(f"/api/checkins/{checkin['id']}").status_code == 404
    assert cb.client.get(f"/api/checkins/public/{checkin['code']}").status_code == 404
    assert _attendance_of(cb, "签到·2人") is None
    assert not photo_path.exists()

    # 普通点名生成的记录仍然单独删（别把级联做成一刀切）
    r = cb.client.post("/api/attendance", json={
        "scope": "临时集合",
        "records": [{"student_no": PEOPLE[0][0], "name": "学生02", "status": "present"}],
    })
    assert r.status_code == 200, r.text
    assert cb.client.delete(f"/api/attendance/{r.json()['id']}").status_code == 200


def test_batch_delete_selected_records(cb):
    """复选框批量删除：签到连带照片和结算考勤，普通点名只删自己

    签到生成的那条考勤即使没勾签到，也要把身后的签到一起删掉 ——
    否则会留下指空的历史签到。
    """
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]], require_photo=True)
    _login(cb, PEOPLE[0][0])
    token = _upload_photo(cb, checkin["code"])
    assert _sign(cb, checkin["code"], photo_token=token).status_code == 200
    _as_admin(cb)
    assert cb.client.post(f"/api/checkins/{checkin['id']}/close").status_code == 200
    generated = _attendance_of(cb, "签到·2人")
    photo = cb.rows("SELECT photo_file FROM checkin_targets WHERE checkin_id=?",
                    checkin["id"])[0][0]
    photo_path = cb.db.parent / "checkins" / photo

    ids = {}
    for scope in ("要删的", "留着的"):
        r = cb.client.post("/api/attendance", json={
            "scope": scope,
            "records": [{"student_no": PEOPLE[0][0], "name": "学生02", "status": "present"}],
        })
        assert r.status_code == 200, r.text
        ids[scope] = r.json()["id"]

    # 只勾「签到生成的考勤」和一条普通点名，不勾签到本身
    r = cb.client.post("/api/attendance/batch-delete", json={
        "record_ids": [generated["id"], ids["要删的"]],
    })
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] == 2

    assert _attendance_of(cb, "签到·2人") is None
    assert _attendance_of(cb, "要删的") is None
    assert _attendance_of(cb, "留着的") is not None
    assert cb.client.get(f"/api/checkins/{checkin['id']}").status_code == 404
    assert cb.client.get(f"/api/checkins/public/{checkin['code']}").status_code == 404
    assert not photo_path.exists()

    # 什么都不勾：前端按钮是禁用的，接口自己也要拦住
    r = cb.client.post("/api/attendance/batch-delete", json={})
    assert r.status_code == 400


def test_settlement_uses_deadline_not_trigger_moment(cb):
    """截止时刻之后才开始的请假，不能算进这次签到

    这正是「按 closed_at or end_at 结算」的意义：班委隔天才打开页面时，
    懒结算发生在请假开始之后，用「现在」当参考时刻会把无应答洗成请假。
    """
    checkin = _create(cb, [PEOPLE[0][0]])
    # 截止拨到 2 小时前；请假从 1 小时前开始 —— 截止那一刻这个人并不在假期里
    _force_end(cb, checkin["id"], past_minutes=120)
    now = datetime.now()
    _add_leave(cb, PEOPLE[0][0], now - timedelta(hours=1), now + timedelta(hours=2))

    record = _attendance_of(cb, "签到·1人")
    detail = cb.client.get(f"/api/attendance/{record['id']}").json()
    assert detail["items"][0]["status"] == "absent"


def test_settled_status_can_be_edited_like_rollcall(cb):
    """结算后和点名一样，能逐人改状态；签到详情读的是同一份考勤明细"""
    checkin = _create(cb, [PEOPLE[0][0]])
    assert cb.client.post(f"/api/checkins/{checkin['id']}/close").status_code == 200

    data = cb.client.get(f"/api/checkins/{checkin['id']}").json()
    assert data["attendance_record_id"]
    assert data["targets"][0]["status"] == "absent"

    r = cb.client.patch(
        f"/api/attendance/{data['attendance_record_id']}/items/{PEOPLE[0][0]}",
        json={"status": "present"},
    )
    assert r.status_code == 200, r.text

    # 签到详情跟着变，不会一边说「无应答」一边说「到」
    data = cb.client.get(f"/api/checkins/{checkin['id']}").json()
    assert data["targets"][0]["status"] == "present"


def test_export_contains_rollcall_and_checkin_sheets(cb):
    """一个文件两个页签：点名/签到结算的考勤明细 + 签到本人的签到情况"""
    checkin = _create(cb, [PEOPLE[0][0]])
    _login(cb, PEOPLE[0][0])
    assert _sign(cb, checkin["code"]).status_code == 200
    # 唯一的应到人签完即自动结算，不用再手动结束
    _as_admin(cb)

    r = cb.client.post("/api/attendance", json={
        "scope": "临时集合",
        "records": [{"student_no": PEOPLE[1][0], "name": "学生03", "status": "present"}],
    })
    assert r.status_code == 200, r.text

    r = cb.client.get("/api/attendance/export")
    assert r.status_code == 200, r.text
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames == ["考勤记录", "签到记录"]

    # 第一张表里两种记录都在
    scopes = {row[1] for row in wb["考勤记录"].iter_rows(min_row=2, values_only=True)}
    assert {"签到·1人", "1人"} <= scopes

    # 第二张表带签到本人的时间与最终状态
    header = [c.value for c in wb["签到记录"][1]]
    assert header[:5] == ["截止日期", "标题", "发布人", "截止时间", "签到状态"]
    assert header[-2:] == ["说明", "记录编号"] and "备注" not in header
    rows = list(wb["签到记录"].iter_rows(min_row=2, values_only=True))
    assert len(rows) == 1, rows
    row = dict(zip(header, rows[0]))
    assert row["标题"] == "晚点名"
    assert row["签到情况"] == "已签到"
    assert row["签到时间"]
    assert row["出勤状态"] == "到"
    assert row["记录编号"] == f"checkin:{checkin['id']}"


# ---------- 合并列表与按勾选导出 ----------

def _export(b, **params):
    r = b.client.get("/api/attendance/export", params=params)
    assert r.status_code == 200, r.text
    return load_workbook(BytesIO(r.content))


def test_overview_merges_rollcall_and_checkin(cb):
    """一张列表里同时有点名和签到；签到结算后本行换成标准格式，不再多出一条"""
    checkin = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])
    _login(cb, PEOPLE[0][0])
    assert _sign(cb, checkin["code"]).status_code == 200
    _as_admin(cb)
    assert cb.client.post(f"/api/checkins/{checkin['id']}/close").status_code == 200

    r = cb.client.post("/api/attendance", json={
        "scope": "全班",
        "records": [
            {"student_no": PEOPLE[0][0], "name": "学生02", "status": "present"},
            {"student_no": PEOPLE[1][0], "name": "学生03", "status": "absent"},
        ],
    })
    assert r.status_code == 200, r.text

    data = cb.client.get("/api/attendance/overview").json()
    # 签到行 + 手动点名，一共两条：结算生成的那条考勤不再单独占一行
    assert data["total"] == 2
    assert len(data["items"]) == 2
    assert not any(
        i["type"] == "attendance" and i["title"] == "签到·2人"
        for i in data["items"]
    )

    chk = next(i for i in data["items"] if i["type"] == "checkin")
    assert chk["title"] == "晚点名"
    assert chk["status"] == "ended"
    assert chk["scope_label"] == "2人"
    assert chk["time"] is not None
    assert chk["link"].endswith(f"/share/checkin/{checkin['code']}")
    # 结算后人数就是标准四计数：签到的算到，没签的算无应答
    assert (chk["total"], chk["present"], chk["leave"], chk["absent"]) == (2, 1, 0, 1)

    rollcall = next(
        i for i in data["items"]
        if i["type"] == "attendance" and i["title"] == "全班"
    )
    assert rollcall["scope_label"] == "全班"
    assert (rollcall["total"], rollcall["present"], rollcall["leave"], rollcall["absent"]) \
        == (2, 1, 0, 1)

    # 分页后 total 仍是全部条数
    page = cb.client.get(
        "/api/attendance/overview", params={"page": 1, "page_size": 1}
    ).json()
    assert page["total"] == 2 and len(page["items"]) == 1


def test_overview_keyword_matches_rollcall_remark_or_checkin_title(cb):
    """搜索口径固定：点名查备注、签到查标题（签到的补充说明不参与）"""
    checkin = _create(cb, [PEOPLE[0][0]], title="周六晚点名", remark="宿舍区集合")
    r = cb.client.post("/api/attendance", json={
        "scope": "全班",
        "records": [{"student_no": PEOPLE[0][0], "name": "学生02", "status": "present"}],
    })
    assert r.status_code == 200, r.text
    assert cb.client.patch(
        f"/api/attendance/{r.json()['id']}", json={"remark": "学院临时集合"}
    ).status_code == 200

    def types_of(keyword):
        data = cb.client.get(
            "/api/attendance/overview", params={"keyword": keyword}
        ).json()
        return sorted(i["type"] for i in data["items"])

    assert types_of("学院") == ["attendance"]
    assert types_of("周六晚") == ["checkin"]
    assert types_of("宿舍区") == []
    assert types_of("") == ["attendance", "checkin"]

    # 结算后也不多出一条：生成的那条考勤备注里带着标题和说明，
    # 但它归签到那一行管，搜索不会把它翻出来
    assert cb.client.post(f"/api/checkins/{checkin['id']}/close").status_code == 200
    assert types_of("学院") == ["attendance"]
    assert types_of("周六晚") == ["checkin"]
    assert types_of("宿舍区") == []
    assert types_of("") == ["attendance", "checkin"]


def test_export_only_selected_records(cb):
    """勾选导出：点名和签到各按 id 取，没勾的不进文件"""
    c1 = _create(cb, [PEOPLE[0][0]], title="签到一")
    c2 = _create(cb, [PEOPLE[1][0]], title="签到二")
    ids = []
    for no, name, scope in (
        (PEOPLE[0][0], "学生02", "第一次"),
        (PEOPLE[1][0], "学生03", "第二次"),
    ):
        r = cb.client.post("/api/attendance", json={
            "scope": scope,
            "records": [{"student_no": no, "name": name, "status": "present"}],
        })
        assert r.status_code == 200, r.text
        ids.append(r.json()["id"])

    wb = _export(cb, record_ids=[ids[0]], checkin_ids=[c2["id"]])
    rows = list(wb["考勤记录"].iter_rows(min_row=2, values_only=True))
    assert len(rows) == 1
    assert rows[0][1] == "1人"                 # 自定义范围按标准简语导出
    assert rows[0][4] == PEOPLE[0][0]          # 且确实只导了勾选的那一条
    titles = {row[1] for row in wb["签到记录"].iter_rows(min_row=2, values_only=True)}
    assert titles == {"签到二"}
    assert c1["title"] == "签到一"  # 没被选中的那条确实存在


def test_export_filtered_by_keyword(cb):
    """不勾选时导出当前筛选结果，关键词口径与列表一致"""
    _create(cb, [PEOPLE[0][0]], title="周六晚点名")
    r = cb.client.post("/api/attendance", json={
        "scope": "全班",
        "records": [{"student_no": PEOPLE[0][0], "name": "学生02", "status": "present"}],
    })
    assert r.status_code == 200, r.text
    assert cb.client.patch(
        f"/api/attendance/{r.json()['id']}", json={"remark": "学院临时集合"}
    ).status_code == 200

    wb = _export(cb, keyword="周六晚")
    assert list(wb["考勤记录"].iter_rows(min_row=2, values_only=True)) == []
    titles = [row[1] for row in wb["签到记录"].iter_rows(min_row=2, values_only=True)]
    assert titles == ["周六晚点名"]

    wb = _export(cb, keyword="学院")
    scopes = [row[1] for row in wb["考勤记录"].iter_rows(min_row=2, values_only=True)]
    assert scopes == ["全班"]
    assert list(wb["签到记录"].iter_rows(min_row=2, values_only=True)) == []


# ---------- 签到自身的备注与删除 ----------

def test_checkin_title_can_be_edited_and_is_searchable(cb):
    """列表里的「备注」列就是标题：改完搜索跟着变，标题不能清空"""
    checkin = _create(cb, [PEOPLE[0][0]], title="晚点名", remark="宿舍区集合")

    r = cb.client.patch(
        f"/api/checkins/{checkin['id']}", json={"title": " 补点名 "}
    )
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "补点名"
    # 发布时那句补充说明是另一回事，不会被标题接口改掉
    assert r.json()["remark"] == "宿舍区集合"

    def checkins_of(keyword):
        data = cb.client.get(
            "/api/attendance/overview", params={"keyword": keyword}
        ).json()
        return [i for i in data["items"] if i["type"] == "checkin"]

    assert checkins_of("补点名")[0]["title"] == "补点名"
    assert checkins_of("晚点名") == []
    assert checkins_of("宿舍区") == []

    r = cb.client.patch(f"/api/checkins/{checkin['id']}", json={"title": "  "})
    assert r.status_code == 400
    assert "标题不能为空" in r.json()["detail"]

    _login(cb, PEOPLE[0][0])
    assert cb.client.patch(
        f"/api/checkins/{checkin['id']}", json={"title": "学生改不了"}
    ).status_code == 403


def test_delete_checkin_also_removes_generated_attendance(cb):
    """删除签到连同它结算出的考勤：否则那条记录会永远删不掉"""
    checkin = _create(cb, [PEOPLE[0][0]])
    assert cb.client.post(f"/api/checkins/{checkin['id']}/close").status_code == 200
    assert _attendance_of(cb, "签到·1人")

    r = cb.client.delete(f"/api/checkins/{checkin['id']}")
    assert r.status_code == 200, r.text
    assert cb.client.get(f"/api/checkins/{checkin['id']}").status_code == 404
    assert _attendance_of(cb, "签到·1人") is None

    # 链接也失效了，公开页拿到的是一句能直接给用户看的话
    r = cb.client.get(f"/api/checkins/public/{checkin['code']}")
    assert r.status_code == 404
    assert "已被删除" in r.json()["detail"]


def test_selected_checkin_export_can_be_reimported(cb):
    event=_create(cb,[PEOPLE[0][0]],title='晚自习现场考勤')
    _login(cb,PEOPLE[0][0])
    assert _sign(cb,event['code']).status_code==200
    _as_admin(cb)
    exported=cb.client.get('/api/attendance/export',params={'checkin_ids':str(event['id'])})
    assert exported.status_code==200,exported.text
    result=cb.client.post('/api/attendance/import/preview',files={
        'file':('签到导出.xlsx',exported.content,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    })
    assert result.status_code==200,result.text
    data=result.json()
    assert len(data['sessions'])==1
    assert data['sessions'][0]['title']=='晚自习现场考勤'
    assert data['rows'][0]['values']=={data['sessions'][0]['key']:'present'}
    # 同时导出两个页签也只应解析为一场签到，不重复导入。
    both=cb.client.get('/api/attendance/export')
    result=cb.client.post('/api/attendance/import/preview',files={
        'file':('全部导出.xlsx',both.content,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    })
    assert result.status_code==200,result.text
    assert len(result.json()['sessions'])==1


def test_scope_snapshot_survives_roster_identity_and_role_changes(cb):
    all_event=_create(cb,[ADMIN,*[no for no,_ in PEOPLE]])
    for no,_ in PEOPLE[:2]:
        cb.run("UPDATE students SET political_status='共青团员' WHERE student_no=?",no)
    league_event=_create(cb,[no for no,_ in PEOPLE[:2]])
    cb.run("UPDATE users SET role='committee' WHERE student_no=?",PEOPLE[2][0])
    committee_event=_create(cb,[ADMIN,PEOPLE[2][0]])
    assert cb.client.post('/api/students',json={'student_no':'2024999999','name':'新同学'}).status_code==200
    cb.run("UPDATE students SET political_status='群众'")
    cb.run("UPDATE users SET role='student' WHERE student_no=?",PEOPLE[2][0])
    items={row['id']:row for row in cb.client.get('/api/attendance/overview').json()['items'] if row['type']=='checkin'}
    assert items[all_event['id']]['scope_label']=='全班'
    assert items[league_event['id']]['scope_label']=='团员'
    assert items[committee_event['id']]['scope_label']=='班委'
    detail=cb.client.post(f"/api/checkins/{all_event['id']}/close").json()
    record=cb.client.get(f"/api/attendance/{detail['attendance_record_id']}").json()
    assert record['scope_label']=='全班'
