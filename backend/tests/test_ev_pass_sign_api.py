"""电动车通行证：经办班委签字（批准时定 / 事后补签）、两份 PDF 的权限与水印

    cd backend && python -m pytest tests/test_ev_pass_sign_api.py -q

签字这套机件跟请假的班导师签字共用（services/signer_service.py），所以这个文件不重测
「候选人口径」本身，盯的是电动车**自己**那几处一漏就静默的地方：

- 批准时选的那位，签字图要**复制一份**进 EV_PASS_DIR —— 原图后来换了或删了，
  历史单据不许掉签字（快照语义的全部价值就在这一条）；
- 批准**只允许 pending**、补签**不覆盖已签过的**：这两条一起才守得住快照 ——
  已批准的单子能再点一次「通过」，就会按新选的人**重新快照并覆盖**当初那张；
- 两份 PDF 的水印 source 必须**是两个值**（evpa / evpc）：它们的 file_id 是同一个
  申请 id，光看 id 分不出学生下到的是申请表还是承诺书；
- 申请表与承诺书写 file_access_logs（预览记 view、下载记 download），水印和访问日志
  都能核对取件人；行驶证复印件仍按设计不写日志。

版式在 tests/test_ev_pass_pdf.py，这里只管接口与落库。
EV_PASS_DIR 与照片目录都被 conftest 隔离到 tmp_path 了（见 conftest 里的注释），
所以这里能直接数盘上有什么 —— 「有没有留下孤儿」只有看盘才作数。
"""
from app import pdf_archive
import httpx
import pytest
from types import SimpleNamespace

from conftest import pdf_bytes, png_bytes

PW = "initpass123"

# (登录名, 姓名, 身份证后 6 位 —— 也就是这个学生的默认密码)
ADMIN = "2024000001"      # 管理员，在册学生：签字图走 students.sign_photo
NOSIGN = "2024000002"     # 管理员但没上传签字图：不该出现在候选人里
CM = "2024000003"         # 班委：能下载，不能批准
MATE = "2024000004"       # 普通学生：同班同学，403 那一位
APPLICANT = "2024000005"  # 申请人
ROSTER = [
    (ADMIN, "甲", "010001"),
    (NOSIGN, "乙", "010002"),
    (CM, "丙", "010003"),
    (MATE, "丁", "010004"),
    (APPLICANT, "戊", "010005"),
]
TAIL = {no: tail for no, _, tail in ROSTER}
NAME = {no: name for no, name, _ in ROSTER}

# 域外管理员。登录名故意带个 `-`：水印的令牌是 `OA-WM:evpa:1:T-001:175…`，
# 账号那一段要是写死成 \w+，这种登录名就会被当成「没水印」
EXTERNAL = "T-001"
EXTERNAL_PW = "extinit123"
EXTERNAL_NAME = "外域管理员"

PNG = png_bytes()
PDF_REAL = pdf_bytes("Sample License")
# 另一张真 PNG（只差一个字节，用来断言「换图之后拿到的是不是原来那张」）
PNG2 = PNG[:-20] + bytes([PNG[-20] ^ 0xFF]) + PNG[-19:]


# ---------- 小工具 ----------

def as_student(b, no) -> httpx.Client:
    """另开一个客户端以某个学生身份登录 —— 会话是按 client 存的"""
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = c.post("/api/auth/login", json={"student_no": no, "password": TAIL[no]})
    assert r.status_code == 200, r.text
    return c


def sid_of(b, no) -> int:
    return b.rows("SELECT id FROM students WHERE student_no = ?", no)[0][0]


def upload_sign(b, sid, data=PNG):
    """给某个学生传签字图（仅管理员）"""
    return b.client.post(f"/api/sign-photos/image/{sid}",
                         files={"file": ("sign.png", data, "image/png")})


def submit(client, brand="雅迪", plate="京A1234567") -> int:
    """以某个学生身份提交一条申请，返回申请 id"""
    r = client.post("/api/ev-passes", data={"brand": brand, "plate_number": plate},
                    files={"license_file": ("license.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def accept(b, req_id):
    """受理。审批的前置动作（没受理过一律 400），所以 approve 里先替所有用例做掉"""
    return b.client.post(f"/api/ev-passes/{req_id}/accept")


def approve(b, req_id, sign_no=None):
    """先受理再批（审批的硬前置，见 review_flow.require_accepted）

    sign_no=None 就是**整个不 body**（老前端那句 approveEvPass(id)）
    """
    accept(b, req_id)
    url = f"/api/ev-passes/{req_id}/approve"
    return b.client.post(url) if sign_no is None else b.client.post(url, json={"sign_no": sign_no})


def sign(b, req_id, sign_no):
    return b.client.post(f"/api/ev-passes/{req_id}/sign", json={"sign_no": sign_no})


def req_row(b, req_id):
    """库里那一行的三列签字快照"""
    return b.rows(
        "SELECT sign_no, sign_name, sign_file FROM ev_pass_requests WHERE id = ?", req_id
    )[0]


def names_in(ev_dir) -> list[str]:
    """EV_PASS_DIR 里的文件名（行驶证与签字副本同目录）"""
    return sorted(p.name for p in ev_dir.glob("*"))


def pdf_images(pdf: bytes) -> list[bytes]:
    """PDF 里嵌入图的原始字节

    用 get_image_info(xrefs=True) 而不是 get_images()：前者按**绘制次数**算。
    这里要的是「表上到底印了几张图」，同一张图印两次也该算两张
    """
    doc = pdf_archive.open(stream=pdf, filetype="pdf")
    return [doc.extract_image(i["xref"])["image"] for i in doc[0].get_image_info(xrefs=True)]


def access_log_rows(b) -> int:
    return b.rows("SELECT COUNT(*) FROM file_access_logs")[0][0]


def last_log(b):
    """最近一条操作日志（action, detail）"""
    return b.rows("SELECT action, detail FROM operation_logs ORDER BY id DESC LIMIT 1")[0]


@pytest.fixture
def ep(backend, tmp_path):
    """一个装好的班：管理员（有图 / 没图各一）+ 域外管理员 + 班委 + 同学 + 申请人

    tmp_path 与 conftest 里指给后端的是同一个（同一个测试函数内 fixture 只实例化一次），
    所以 ep.ev_dir / ep.photos 就是后端真正在写的那个目录。
    """
    b = backend(db="ev.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200      # 初始化临时账号

    for no, name, tail in ROSTER:
        r = b.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120000101{tail}",
        })
        assert r.status_code < 300, r.text

    # 指认管理员：这一步之后临时账号当场废止，得用他本人重新登录
    assert b.client.post("/api/setup/finish",
                         json={"admin_student_no": ADMIN}).status_code == 200
    b.logout()
    assert b.login(student_no=ADMIN, password=TAIL[ADMIN]).status_code == 200

    assert b.client.put(f"/api/admin/users/{CM}/role",
                        json={"role": "committee"}).status_code == 200
    assert b.client.put(f"/api/admin/users/{NOSIGN}/role",
                        json={"role": "admin"}).status_code == 200

    # 签字图：甲（管理员）、丙（班委）与戊（申请人的那张，印在承诺书上）
    assert upload_sign(b, sid_of(b, ADMIN)).status_code == 200
    assert upload_sign(b, sid_of(b, CM)).status_code == 200
    assert upload_sign(b, sid_of(b, APPLICANT)).status_code == 200

    # 域外管理员，创建时就带上签字图
    r = b.client.post("/api/admin/external-users", data={
        "login_name": EXTERNAL, "display_name": EXTERNAL_NAME,
        "password": EXTERNAL_PW, "role": "admin",
    }, files={"sign_photo": ("sign.png", PNG, "image/png")})
    assert r.status_code < 300, r.text
    ext = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    assert ext.post("/api/auth/login",
                    json={"student_no": EXTERNAL, "password": EXTERNAL_PW}).status_code == 200

    return SimpleNamespace(
        b=b,
        ev_dir=tmp_path / "ev_passes",
        photos=tmp_path / "photos",
        applicant_sid=sid_of(b, APPLICANT),
        admin_sid=sid_of(b, ADMIN),
        applicant=as_student(b, APPLICANT),
        cm=as_student(b, CM),
        mate=as_student(b, MATE),
        external=ext,
    )


def client_of(ep, who) -> httpx.Client:
    """按名字取一个已登录的客户端；admin 就是主客户端"""
    return {"admin": ep.b.client, "applicant": ep.applicant,
            "cm": ep.cm, "mate": ep.mate, "external": ep.external}[who]


def test_the_pdf_license_carries_a_watermark(ep):
    """行驶证是学生传上来的 PDF，下载时一样要留痕（来源码 evl）

    evl 和申请表/承诺书共用 ev_pass_requests.id，不分开就会溯成「通行证申请表」
    """
    from app.services import extract_watermark, parse_watermark_token

    r = ep.applicant.post(
        "/api/ev-passes",
        data={"brand": "雅迪", "plate_number": "京A7654321"},
        files={"license_file": ("license.pdf", PDF_REAL, "application/pdf")},
    )
    assert r.status_code == 200, r.text
    rid = r.json()["id"]

    pdf = ep.applicant.get(f"/api/ev-passes/{rid}/license").content
    parsed = parse_watermark_token(extract_watermark(pdf))
    assert parsed, "行驶证里没找到水印"
    assert parsed["source"] == "evl" and parsed["file_id"] == rid
    assert parsed["user_no"] == APPLICANT

    # 班委看到的是同一份，但令牌记的是他
    cm_pdf = ep.cm.get(f"/api/ev-passes/{rid}/license/admin").content
    cm_parsed = parse_watermark_token(extract_watermark(cm_pdf))
    assert cm_parsed["source"] == "evl" and cm_parsed["user_no"] == CM


def test_license_preview_and_download_are_logged_apart(ep):
    """行驶证预览记「查看」，带 download=1 才记「下载」——本人和班委两条口一致"""
    rid = submit(ep.applicant)

    preview = ep.applicant.get(f"/api/ev-passes/{rid}/license")
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-disposition"].startswith("inline")

    saved = ep.applicant.get(f"/api/ev-passes/{rid}/license?download=1")
    assert saved.status_code == 200, saved.text
    assert saved.headers["content-disposition"].startswith("attachment")

    cm_preview = ep.cm.get(f"/api/ev-passes/{rid}/license/admin")
    assert cm_preview.status_code == 200, cm_preview.text
    assert cm_preview.headers["content-disposition"].startswith("inline")

    cm_saved = ep.cm.get(f"/api/ev-passes/{rid}/license/admin?download=1")
    assert cm_saved.status_code == 200, cm_saved.text
    assert cm_saved.headers["content-disposition"].startswith("attachment")

    actions = [
        a for (a,) in ep.b.rows(
            "SELECT action FROM file_access_logs WHERE source = 'evpass_license' ORDER BY id"
        )
    ]
    assert actions == ["view", "download", "view", "download"]


# ---------- 批准时定签字 ----------

def test_approve_snapshots_the_signature_into_the_ev_pass_dir(ep):
    """选了签字人：三列落库、图复制一份进 EV_PASS_DIR、响应告诉前端「已签」"""
    rid = submit(ep.applicant)
    r = approve(ep.b, rid, sign_no=ADMIN)
    assert r.status_code == 200, r.text

    assert r.json()["has_sign"] is True
    assert r.json()["sign_name"] == NAME[ADMIN]

    sign_no, sign_name, sign_file = req_row(ep.b, rid)
    assert (sign_no, sign_name) == (ADMIN, NAME[ADMIN])
    assert sign_file and f"sign_{rid}" in sign_file, "副本按申请 id 起名"
    # 副本是**逐字节的复制**（不是记个原图名）
    assert (ep.ev_dir / sign_file).read_bytes() == PNG


def test_approve_without_a_body_skips_the_committee_line(ep):
    """不带 body（老前端）就是「暂不签署」：三列全空、盘上不留签字副本"""
    rid = submit(ep.applicant)
    assert approve(ep.b, rid).status_code == 200

    assert req_row(ep.b, rid) == ("", "", "")
    before = names_in(ep.ev_dir)
    assert not [n for n in before if n.startswith("sign_")], f"凭空多出签字副本：{before}"


def test_empty_sign_no_is_the_same_as_not_signing(ep):
    """前端下拉首项「暂不签署」发的是空串，和「不带 body」得是一回事"""
    rid = submit(ep.applicant)
    r = approve(ep.b, rid, sign_no="   ")

    assert r.status_code == 200, r.text
    assert r.json()["has_sign"] is False and r.json()["sign_name"] == ""
    assert req_row(ep.b, rid) == ("", "", "")


def test_a_signer_without_a_photo_on_disk_is_refused(ep):
    """选了没有签字图的账号 → 400（库里留着文件名、图却没了的那种）"""
    rid = submit(ep.applicant)
    accept(ep.b, rid)                       # 受理是审批的前置动作，先成功
    r = approve(ep.b, rid, sign_no=NOSIGN)

    assert r.status_code == 400 and "签字图" in r.json()["detail"]
    # 校验失败要挡在改状态**之前**，否则会留下一条「已通过、没签字」的单子
    # （停在受理后的 accepted 是对的：受理没有被这次失败推翻）
    assert ep.b.rows("SELECT status FROM ev_pass_requests WHERE id = ?", rid)[0][0] == "accepted"


def test_an_unknown_signer_is_refused(ep):
    rid = submit(ep.applicant)
    assert approve(ep.b, rid, sign_no="查无此人").status_code == 400


def test_approving_twice_is_refused(ep):
    """已批准的单子不许再批 —— 那会按新选的人重新快照，把当初那张覆盖掉"""
    rid = submit(ep.applicant)
    approve(ep.b, rid, sign_no=ADMIN)
    snapshot = req_row(ep.b, rid)

    r = approve(ep.b, rid, sign_no=NOSIGN)      # 换个人重批
    assert r.status_code == 400 and "已处理" in r.json()["detail"]
    assert req_row(ep.b, rid) == snapshot, "当初那张快照被改写了"


def test_rejecting_an_approved_request_is_refused(ep):
    """撤销/重驳会把 reject_reason 覆盖掉、状态跟着翻（和请假对齐的那条守卫）"""
    rid = submit(ep.applicant)
    approve(ep.b, rid)
    r = ep.b.client.post(f"/api/ev-passes/{rid}/reject", json={"reason": "改主意了"})

    assert r.status_code == 400 and "已处理" in r.json()["detail"]
    assert ep.b.rows("SELECT status FROM ev_pass_requests WHERE id = ?", rid)[0][0] == "approved"


# ---------- 候选人 ----------

def test_signers_lists_committee_and_admins_with_a_photo(ep):
    """候选人 = 班委及以上 + 签字图真在盘上；域外与在册同等对待

    丙（班委，有图）现在应该出现 —— 经办班委那一栏可以落班委本人的签字；
    乙（管理员但没图）与丁（普通学生）仍然不在。
    """
    r = ep.b.client.get("/api/ev-passes/signers")
    assert r.status_code == 200, r.text

    rows = {row["student_no"]: row for row in r.json()}
    assert set(rows) == {ADMIN, CM, EXTERNAL}, f"候选人口径不对：{sorted(rows)}"
    assert rows[ADMIN]["name"] == NAME[ADMIN]
    assert rows[CM] == {"student_no": CM, "name": NAME[CM], "is_external": False}
    assert rows[EXTERNAL] == {"student_no": EXTERNAL, "name": EXTERNAL_NAME,
                              "is_external": True}, "域外账号要标出来，前端好区分"


def test_a_committee_can_be_the_signer(ep):
    """班委本人也能当经办班委签字人：三列落库，快照的是他的图"""
    rid = submit(ep.applicant)
    assert approve(ep.b, rid, sign_no=CM).status_code == 200
    assert req_row(ep.b, rid)[:2] == (CM, NAME[CM])


def test_signers_is_admin_only(ep):
    """学生与班委都取不到候选人名单（那是账号清单）"""
    for who in ("applicant", "mate", "cm"):
        assert client_of(ep, who).get("/api/ev-passes/signers").status_code == 403


def test_an_external_admin_can_be_the_signer(ep):
    """域外管理员选的图也照落 —— 顺带把「登录名带 - 能不能写进水印」验了"""
    from app.services import extract_watermark, parse_watermark_token

    rid = submit(ep.applicant)
    assert approve(ep.b, rid, sign_no=EXTERNAL).status_code == 200
    assert req_row(ep.b, rid)[1] == EXTERNAL_NAME

    pdf = ep.external.get(f"/api/ev-passes/{rid}/pass-pdf").content
    parsed = parse_watermark_token(extract_watermark(pdf))
    assert parsed and parsed["user_no"] == EXTERNAL, "带 - 的登录名被水印吃掉了"


# ---------- 事后补签字 ----------

def test_sign_after_approval_adds_the_signature(ep):
    """批准时没签，事后补上：签字落库、图落盘，但**审批信息一律不动**"""
    rid = submit(ep.applicant)
    approve(ep.b, rid)
    reviewed_before = ep.b.rows("SELECT reviewed_at, reviewer_no FROM ev_pass_requests WHERE id = ?",
                                rid)[0]

    r = sign(ep.b, rid, ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["has_sign"] is True and r.json()["sign_name"] == NAME[ADMIN]

    sign_no, _, sign_file = req_row(ep.b, rid)
    assert sign_no == ADMIN and (ep.ev_dir / sign_file).read_bytes() == PNG
    assert ep.b.rows("SELECT reviewed_at, reviewer_no FROM ev_pass_requests WHERE id = ?",
                     rid)[0] == reviewed_before, "补的是签字，不是重新审一遍"


def test_signing_twice_is_refused(ep):
    """已经签过的一律拒 —— 快照语义下静默改写等于篡改已经发出去的那张表"""
    rid = submit(ep.applicant)
    approve(ep.b, rid, sign_no=ADMIN)

    r = sign(ep.b, rid, NOSIGN)
    assert r.status_code == 400 and "已有" in r.json()["detail"]
    assert req_row(ep.b, rid)[0] == ADMIN


def test_signing_a_pending_request_is_refused(ep):
    rid = submit(ep.applicant)
    r = sign(ep.b, rid, ADMIN)

    assert r.status_code == 400 and "审核通过" in r.json()["detail"]
    assert req_row(ep.b, rid) == ("", "", "")


def test_sign_without_a_signer_is_refused(ep):
    """补签是明确动作，空签字人不能当「暂不签署」糊过去（那属于批准那一步）"""
    rid = submit(ep.applicant)
    approve(ep.b, rid)

    r = sign(ep.b, rid, "  ")
    assert r.status_code == 400 and "请选择签字人" in r.json()["detail"]
    assert req_row(ep.b, rid) == ("", "", "")


def test_sign_and_approve_are_admin_only(ep):
    rid = submit(ep.applicant)
    approve(ep.b, rid)
    assert ep.cm.post(f"/api/ev-passes/{rid}/sign", json={"sign_no": ADMIN}).status_code == 403

    rid2 = submit(ep.applicant)
    assert ep.cm.post(f"/api/ev-passes/{rid2}/approve").status_code == 403


# ---------- 两份 PDF 的下载权限 ----------

@pytest.mark.parametrize("who, expected", [
    ("applicant", 200),     # 本人：拿去打印签字
    ("cm", 200),            # 班委：留档、报学院盖章
    ("external", 200),      # 域外管理员权限同在册的**管理员**，不是「域外」就另算一档
    ("mate", 403),          # 同班同学不行 —— 表上全是本人的个人信息
])
def test_pass_pdf_download_permissions(ep, who, expected):
    rid = submit(ep.applicant)
    approve(ep.b, rid)
    assert client_of(ep, who).get(f"/api/ev-passes/{rid}/pass-pdf").status_code == expected


def test_admin_can_download_both_pdfs(ep):
    rid = submit(ep.applicant)
    approve(ep.b, rid)

    for kind in ("pass", "promise"):
        r = ep.b.client.get(f"/api/ev-passes/{rid}/{kind}-pdf")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/pdf"
        assert r.headers["cache-control"] == "no-store", "表里是个人信息，不许中间层缓存"
        assert r.content.startswith(b"%PDF")


def test_download_name_carries_the_application_day(ep):
    """文件名里的日期取**申请当天**（和前端拼的是同一个日子，跨天不会两边对不上）"""
    from datetime import datetime
    from urllib.parse import quote

    rid = submit(ep.applicant)
    approve(ep.b, rid)
    day = ep.b.rows("SELECT created_at FROM ev_pass_requests WHERE id = ?", rid)[0][0]

    r = ep.b.client.get(f"/api/ev-passes/{rid}/pass-pdf")
    want = quote(f"{NAME[APPLICANT]}_电动车通行证申请表_{datetime.fromisoformat(day):%Y%m%d}.pdf")
    assert want in r.headers["content-disposition"], r.headers["content-disposition"]


def test_download_before_approval_is_refused(ep):
    """还没批就没表可下（批了才有落款和经办班委那一行）"""
    rid = submit(ep.applicant)
    for kind in ("pass", "promise"):
        r = ep.applicant.get(f"/api/ev-passes/{rid}/{kind}-pdf")
        assert r.status_code == 400 and "未通过" in r.json()["detail"]


def test_download_of_a_missing_request_is_404(ep):
    assert ep.b.client.get("/api/ev-passes/9999/pass-pdf").status_code == 404


# ---------- 两份 PDF 上的签字 ----------

def test_the_pass_pdf_carries_the_committee_signature(ep):
    rid = submit(ep.applicant)
    approve(ep.b, rid, sign_no=ADMIN)
    assert len(pdf_images(ep.applicant.get(f"/api/ev-passes/{rid}/pass-pdf").content)) == 1

    rid2 = submit(ep.applicant)
    approve(ep.b, rid2)                       # 暂不签署
    assert pdf_images(ep.applicant.get(f"/api/ev-passes/{rid2}/pass-pdf").content) == []


def test_the_promise_pdf_carries_the_applicants_own_signature(ep):
    """承诺书落的是**学生本人**那张（和申请表那位管理员是两个人）"""
    rid = submit(ep.applicant)
    approve(ep.b, rid, sign_no=ADMIN)
    pdf = ep.applicant.get(f"/api/ev-passes/{rid}/promise-pdf").content

    assert pdf_images(pdf), "申请人传过签字图，承诺书上该有"


def test_a_snapshot_survives_replacing_or_deleting_the_original(ep):
    """原图换了、删了，历史单据上还是批准当时那张 —— 存副本的全部意义

    比对的是**两次下载里嵌的图字节完全相同**，而不是「有没有图」：后者在原图被换掉时
    照样会过，只是悄悄换成了新签字
    """
    rid = submit(ep.applicant)
    approve(ep.b, rid, sign_no=ADMIN)
    before = pdf_images(ep.b.client.get(f"/api/ev-passes/{rid}/pass-pdf").content)
    # 没有这句，下面两条「两次字节相同」在两边都是空的时候也会过（接口要是压根没把
    # 签字带上，这条用例就白测了）；顺便把「删了原图图就没了」这个真回归钉死
    assert len(before) == 1, "前提：批准并签字之后，申请表上该正好有一张签字图"

    # 换一张，再把原图整个删掉
    assert upload_sign(ep.b, ep.admin_sid, data=PNG2).status_code == 200
    after_replace = pdf_images(ep.b.client.get(f"/api/ev-passes/{rid}/pass-pdf").content)
    assert after_replace == before, "换了原图，历史单据跟着变了"

    assert ep.b.client.delete(f"/api/sign-photos/image/{ep.admin_sid}").status_code == 200
    after_delete = pdf_images(ep.b.client.get(f"/api/ev-passes/{rid}/pass-pdf").content)
    assert after_delete == before, "原图删了，历史单据上的签字跟着没了"


def test_deleting_the_student_takes_the_signature_copy_too(ep):
    """删学生要把签字副本一并收走（student_files）

    申请记录会被级联删掉，sig_<id>.png 就成了没人引用的孤儿 —— 只收行驶证不收副本，
    data/ev_passes/ 里会一年年堆下去
    """
    rid = submit(ep.applicant)
    approve(ep.b, rid, sign_no=ADMIN)
    copy_name = req_row(ep.b, rid)[2]
    assert (ep.ev_dir / copy_name).exists()

    assert ep.b.client.delete(f"/api/students/{ep.applicant_sid}").status_code == 200
    assert not (ep.ev_dir / copy_name).exists(), "删了学生，签字副本还留在盘上"
    assert names_in(ep.ev_dir) == [], f"这个学生名下的文件没清干净：{names_in(ep.ev_dir)}"


# ---------- 水印与访问日志 ----------

def test_each_pdf_carries_its_own_watermark_source(ep):
    """申请表 evpa、承诺书 evpc —— 两份的 file_id 是同一个数，只靠 source 分得出是哪份"""
    from app.services import extract_watermark, parse_watermark_token

    rid = submit(ep.applicant)
    approve(ep.b, rid)

    for kind, source in (("pass", "evpa"), ("promise", "evpc")):
        pdf = ep.applicant.get(f"/api/ev-passes/{rid}/{kind}-pdf").content
        parsed = parse_watermark_token(extract_watermark(pdf))
        assert parsed, f"{kind}-pdf 里没有水印"
        assert parsed["source"] == source, f"{kind}-pdf 的来源码不对"
        assert parsed["file_id"] == rid
        assert parsed["user_no"] == APPLICANT, "水印要认得出是谁下的"


def test_preview_and_download_are_logged_apart(ep):
    """申请表/承诺书：预览记 view、带 download=1 记 download，水印和日志动作对得上"""
    from app.services import extract_watermark, parse_watermark_token

    rid = submit(ep.applicant)
    approve(ep.b, rid)

    preview = ep.applicant.get(f"/api/ev-passes/{rid}/pass-pdf")
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-disposition"].startswith("inline")
    saved = ep.applicant.get(f"/api/ev-passes/{rid}/promise-pdf", params={"download": True})
    assert saved.status_code == 200, saved.text
    assert saved.headers["content-disposition"].startswith("attachment")
    cm_saved = ep.cm.get(f"/api/ev-passes/{rid}/pass-pdf", params={"download": True})
    assert cm_saved.status_code == 200, cm_saved.text

    rows = ep.b.rows(
        "SELECT user_no, source, file_id, action, file_title FROM file_access_logs"
        " WHERE source IN ('evpass_apply', 'evpass_promise') ORDER BY id"
    )
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [
        (APPLICANT, "evpass_apply", rid, "view"),
        (APPLICANT, "evpass_promise", rid, "download"),
        (CM, "evpass_apply", rid, "download"),
    ]
    assert NAME[APPLICANT] in rows[0][4] and "申请表" in rows[0][4]
    assert NAME[APPLICANT] in rows[1][4] and "承诺书" in rows[1][4]

    # 预览那份也盖了水印，溯源能核到 view；下载那份核到 download
    parsed = parse_watermark_token(extract_watermark(preview.content))
    assert parsed and parsed["source"] == "evpa" and parsed["user_no"] == APPLICANT
    data = ep.b.client.post(
        "/api/admin/file-access-logs/extract",
        files={"file": ("preview.pdf", preview.content, "application/pdf")},
    ).json()
    assert data["log_matched"] is True and data["action"] == "view"
    data = ep.b.client.post(
        "/api/admin/file-access-logs/extract",
        files={"file": ("saved.pdf", saved.content, "application/pdf")},
    ).json()
    assert data["log_matched"] is True and data["action"] == "download"


def test_the_watermark_points_at_this_application_not_a_same_numbered_notice(ep):
    """电动车 1 号申请不许溯到公告 1 号 —— 每张表的 id 各自从 1 编号，必然撞号

    两份的 file_id 又是**同一个数**，所以这条把两份都喂进去：只加 source 常量、
    忘了并进 TOKEN_PATTERN 那条枚举式正则，或者漏掉 admin.py 里任何一处 guard，
    都会指着一份八竿子打不着的公告说「是它」
    """
    assert ep.b.client.post("/api/announcements", data={
        "title": "一号公告", "publish_date": "2026-10-01",
    }, files={"file": ("notice.pdf", b"%PDF-1.4\n", "application/pdf")}).status_code == 200

    rid = submit(ep.applicant)
    approve(ep.b, rid, sign_no=ADMIN)
    assert rid == ep.b.rows("SELECT id FROM announcements")[0][0] == 1, "没撞号，这条在空转"

    for kind, what in (("pass", "电动车通行证申请表"), ("promise", "电动车使用承诺书")):
        pdf = ep.applicant.get(
            f"/api/ev-passes/{rid}/{kind}-pdf", params={"download": True},
        ).content
        r = ep.b.client.post("/api/admin/file-access-logs/extract",
                             files={"file": ("x.pdf", pdf, "application/pdf")})
        assert r.status_code == 200, r.text
        data = r.json()

        assert data["found"] is True
        assert data["source_type"] == "evpass"
        assert data["file_id"] == rid
        assert data["user_no"] == APPLICANT, "水印要认得出是谁下的"
        # 两份共用一个 source_type，取的是哪一份全靠后端写好的标题
        assert NAME[APPLICANT] in data["file_title"] and what in data["file_title"], \
            f"标题分不出是哪一份：{data['file_title']}"
        assert data["log_matched"] is True
        assert data["action"] == "download"
        assert "已核对到这次下发记录" in data["message"]


# ---------- 操作日志 ----------

def test_approve_and_sign_leave_a_trace(ep):
    """审批日志里要能看出签字是「谁签的」还是「暂不签署」"""
    rid = submit(ep.applicant)
    approve(ep.b, rid, sign_no=ADMIN)
    action, detail = last_log(ep.b)
    assert action == "通过电动车通行证" and f"经办班委签字：{NAME[ADMIN]}" in detail

    rid2 = submit(ep.applicant)
    approve(ep.b, rid2)
    assert "经办班委签字：暂不签署" in last_log(ep.b)[1]

    sign(ep.b, rid2, EXTERNAL)
    action, detail = last_log(ep.b)
    assert action == "补签经办班委签字" and EXTERNAL_NAME in detail


# ---------- 列表筛选的四档 ----------

def _at(ep, status) -> int:
    """提交一条，再把库里的状态直接改成目标值（理由见 test_leave_sign_api.py 同名帮手）"""
    req_id = submit(ep.applicant)
    ep.b.run("UPDATE ev_pass_requests SET status = ? WHERE id = ?", status, req_id)
    return req_id


def test_the_status_filter_has_a_closed_bucket(ep):
    """筛选器就四档：待处理 / 待补正 / 已办结 / 全部（默认「全部」）

    「已办结」要把通过和驳回都收进来，漏一个就永远筛不全 —— 三个办件的列表接口
    各写了一遍这个分支，所以三个文件里各有一条同样的用例
    """
    made = {s: _at(ep, s) for s in
            ("pending", "accepted", "correcting", "approved", "rejected")}

    def ids(status):
        url = f"/api/ev-passes?status={status}" if status else "/api/ev-passes"
        r = ep.b.client.get(url)
        assert r.status_code == 200, r.text
        return {row["id"] for row in r.json()}

    assert ids("open") == {made["pending"], made["accepted"]}, "待处理 = 待受理 + 已受理"
    assert ids("correcting") == {made["correcting"]}
    assert ids("closed") == {made["approved"], made["rejected"]}, "已办结 = 已通过 + 已驳回"
    assert ids("") == set(made.values()), "不传 status 就是全部"


# ---------- 校验码（补签字后旧码仍认可，但提示过时）----------

def _pdf_flat(data: bytes) -> str:
    return "".join("".join(page.get_text().split())
                   for page in pdf_archive.open(stream=data, filetype="pdf"))


def _pdf_code(data: bytes) -> str:
    import re
    match = re.search(r"[0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4}", _pdf_flat(data))
    assert match, "PDF 里没找到校验码"
    return match.group(0)


def test_pass_and_promise_check_codes_follow_versions(ep):
    rid = submit(ep.applicant)
    approve(ep.b, rid)          # 先「暂不签署」

    pass_pdf1 = ep.applicant.get(f"/api/ev-passes/{rid}/pass-pdf").content
    pass_flat1 = _pdf_flat(pass_pdf1)
    assert "校验码" not in pass_flat1, "号码旁边不该带任何字样或说明"
    pass_code1 = _pdf_code(pass_pdf1)
    promise_pdf = ep.applicant.get(f"/api/ev-passes/{rid}/promise-pdf").content
    promise_flat = _pdf_flat(promise_pdf)
    assert "校验码" not in promise_flat
    promise_code = _pdf_code(promise_pdf)
    assert promise_code != pass_code1

    body = ep.b.client.get("/api/admin/code-lookup", params={"code": pass_code1}).json()
    assert body["kind"] == "ev_pass_form" and body["record_id"] == rid
    assert body["label"] == "电动车通行证申请表" and body["pdf_label"] == "申请表"
    assert body["outdated"] is False and body["current_code"] == pass_code1
    assert body["changes"] == []

    body = ep.b.client.get("/api/admin/code-lookup", params={"code": promise_code}).json()
    assert body["kind"] == "ev_promise" and body["record_id"] == rid
    assert body["label"] == "电动车使用承诺书" and body["pdf_label"] == "承诺书"
    assert body["outdated"] is False and body["current_code"] == promise_code

    # 补签经办班委签字：申请表出新版，旧码仍认可但提示过时；承诺书版本不变
    assert ep.b.client.post(
        f"/api/ev-passes/{rid}/sign", json={"sign_no": ADMIN},
    ).status_code == 200
    pass_pdf2 = ep.applicant.get(f"/api/ev-passes/{rid}/pass-pdf").content
    pass_flat2 = _pdf_flat(pass_pdf2)
    assert "经办班委：" in pass_flat2 and "校验码" not in pass_flat2
    pass_code2 = _pdf_code(pass_pdf2)
    assert pass_code2 != pass_code1

    old = ep.b.client.get("/api/admin/code-lookup", params={"code": pass_code1}).json()
    assert old["outdated"] is True and old["current_code"] == pass_code2
    assert old["changes"] == ["补签经办班委签字：甲"]
    new = ep.b.client.get("/api/admin/code-lookup", params={"code": pass_code2}).json()
    assert new["outdated"] is False
    same = ep.b.client.get("/api/admin/code-lookup", params={"code": promise_code}).json()
    assert same["outdated"] is False and same["current_code"] == promise_code

    # 旧码取「应有材料」给当前版本：有签字行、印的是新码
    r = ep.b.client.get("/api/admin/code-lookup/pdf", params={"code": pass_code1})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    copy_flat = _pdf_flat(r.content)
    assert "经办班委：" in copy_flat and pass_code2 in copy_flat and pass_code1 not in copy_flat
