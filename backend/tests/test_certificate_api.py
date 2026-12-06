"""证明开具：提交、受理、审批、成品上传与下载

    cd backend && python -m pytest tests/test_certificate_api.py -q

三个办件里只有这份是从零补的接口测试（请假和通行证各有一份，证明此前一个用例都没有）。
受理环节的**通用语义**（幂等、撤回、补正、待办口径）在 test_review_flow.py 里对着
三个办件一起跑，这里只写证明自己的东西：

1. 附件是**选填**的（`File(default=[])`）—— 一条不带附件的申请没有「打开材料」这个
   动作，只靠「打开即受理」会永久卡死。所以受理必须有一个显式的按钮能按，
   这条在这里钉住（这正是 POST /{id}/accept 存在的理由）。
2. approve / reject 原先那两个漏洞：只挡「已通过」的 approve、一句检查都没有的 reject。
   现在两者共用 require_accepted，回归断言在这里（通用语义那侧也有）。
3. 成品的下载口子：学生本人、且**已通过**才能下；班委连申请附件都看不到
   （附件与成品都走 admin_required），列表里标题/收文单位也是脱敏的。
"""
import io
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote
from zipfile import ZipFile

import httpx
import pytest

from conftest import pdf_bytes, png_bytes

PW = "initpass123"
ADMIN = "2024000001"
CM = "2024000002"         # 班委：只能看脱敏列表，附件/成品/审批都轮不到他
APPLICANT = "2024000003"
CLASSMATE = "2024000004"  # 同班同学：别人的证明附件绝不该看得到
ROSTER = [
    (ADMIN, "甲", "010001"),
    (CM, "乙", "010002"),
    (APPLICANT, "丙", "010003"),
    (CLASSMATE, "丁", "010004"),
]
TAILS = {no: tail for no, _name, tail in ROSTER}

PNG = png_bytes()
# 后端只看后缀、不解析内容，成品那份要逐字节比对，所以内容随便造但要固定
PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< >>\n%%EOF\n"


# 真的 PDF（PDF 解析器 打得开的那种）：上面那个 stub 打不开，走的是「打水印失败就
# 原样下发」的兜底，验不到水印本身
PDF_REAL = pdf_bytes("Sample Result")

FORM = {
    "title": "在读证明",
    "recipient": "某某公司人力资源部",
    "content": "兹证明该同学系我校在读学生",
    "extra_request": "需要两份",
    "confirmed": "true",
}


# ---------- 装置与小工具 ----------

def as_student(b, no) -> httpx.Client:
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = c.post("/api/auth/login", json={"student_no": no, "password": TAILS[no]})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def cp(backend):
    """初始化完毕：管理员（登录态）、班委、申请人（登录态）、同班同学（登录态）"""
    b = backend(db="cert.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200      # 初始化临时账号

    for no, name, tail in ROSTER:
        r = b.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120000101{tail}",
        })
        assert r.status_code < 300, r.text

    r = b.client.post("/api/setup/finish", json={"admin_student_no": ADMIN})
    assert r.status_code == 200, r.text
    b.logout()
    assert b.login(student_no=ADMIN, password=TAILS[ADMIN]).status_code == 200

    r = b.client.put(f"/api/admin/users/{CM}/role", json={"role": "committee"})
    assert r.status_code == 200, r.text

    return SimpleNamespace(
        b=b,
        applicant=as_student(b, APPLICANT),
        classmate=as_student(b, CLASSMATE),
        cm=as_student(b, CM),
        attach_dir=b.db.parent / "cert_attachments",
        result_dir=b.db.parent / "cert_results",
    )


def submit(cp, files=(("basis.png", PNG, "image/png"),), **overrides) -> int:
    """交一份申请。files 是若干个 (文件名, 字节, 类型)，传 None 就是不带附件"""
    parts = [("attachments", f) for f in files] if files else None
    r = cp.applicant.post("/api/certificates", data={**FORM, **overrides}, files=parts)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def accept(cp, rid):
    return cp.b.client.post(f"/api/certificates/{rid}/accept")


def approve(cp, rid):
    assert accept(cp, rid).status_code == 200
    r = cp.b.client.post(f"/api/certificates/{rid}/approve")
    assert r.status_code == 200, r.text
    return r


def upload_results(cp, rid, items=(("证明.pdf", PDF),)):
    """一次传多份成品：字段名统一 files，后端按列表收"""
    files = [("files", (name, data, "application/octet-stream")) for name, data in items]
    return cp.b.client.post(f"/api/certificates/{rid}/results", files=files)


def upload_result(cp, rid, name="证明.pdf", data=PDF):
    """单份的简写，老用例不用全改"""
    return upload_results(cp, rid, [(name, data)])


def status_of(cp, rid) -> str:
    return cp.b.rows("SELECT status FROM certificate_requests WHERE id = ?", rid)[0][0]


def inbox_total(b) -> int:
    """全库的站内信条数。比「某人收件箱没变」结实：提交时那条待办提醒已经写在管理员
    名下，受理若发通知，这里一定会多出来"""
    return b.rows("SELECT COUNT(*) FROM inbox_messages")[0][0]


def attachments_of(cp, rid) -> list[dict]:
    import json
    raw = cp.b.rows("SELECT attachments FROM certificate_requests WHERE id = ?", rid)[0][0]
    return json.loads(raw)


# ---------- 提交 ----------

def test_submit_needs_the_confirmation_but_not_the_attachments(cp):
    r = cp.applicant.post("/api/certificates", data={**FORM, "confirmed": "false"})
    assert r.status_code == 400 and "确认" in r.json()["detail"]

    r = cp.applicant.post("/api/certificates", data={k: v for k, v in FORM.items() if k != "title"})
    assert r.status_code == 422, "标题是必填的"

    # 附件选填：不带任何附件也要能交上（受理靠显式按钮，见下面那条用例）
    rid = submit(cp, files=None)
    assert status_of(cp, rid) == "pending"
    assert attachments_of(cp, rid) == []
    assert cp.applicant.get("/api/certificates/my").json()[0]["id"] == rid


def test_attachments_are_capped_and_type_checked(cp):
    # 上限是 5 个：第 6 个就过线了
    six = [(f"f{i}.png", PNG, "image/png") for i in range(6)]
    r = cp.applicant.post("/api/certificates", data=FORM, files=[("attachments", f) for f in six])
    assert r.status_code == 400 and "最多" in r.json()["detail"]

    r = cp.applicant.post("/api/certificates", data=FORM,
                          files={"attachments": ("木马.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400 and "不支持" in r.json()["detail"]

    # 校验没过的那一趟不能留下孤儿文件：盘上还是空的
    assert list(cp.attach_dir.iterdir()) == []

    # 五个以内、后缀合法就收，响应里带回原始文件名与字节数。
    # 压缩包也算合法依据 —— 一包扫描件不用拆成一个个文件传
    rid = submit(cp, files=[("a.png", PNG, "image/png"), ("b.pdf", PDF, "application/pdf"),
                            ("扫描件.zip", b"PK\x03\x04stub", "application/zip")])
    items = attachments_of(cp, rid)
    assert [item["name"] for item in items] == ["a.png", "b.pdf", "扫描件.zip"]
    assert items[0]["size"] == len(PNG)
    assert len(list(cp.attach_dir.iterdir())) == 3


# ---------- 谁能看附件 ----------

def test_attachment_access_is_by_owner_and_by_admin(cp):
    rid = submit(cp)
    assert cp.applicant.get(f"/api/certificates/{rid}/attachment/0").status_code == 200
    assert cp.applicant.get(f"/api/certificates/{rid}/attachment/9").status_code == 404

    assert cp.classmate.get(f"/api/certificates/{rid}/attachment/0").status_code == 403
    assert cp.classmate.get(f"/api/certificates/{rid}/attachment/0/admin").status_code == 403
    assert cp.classmate.get("/api/certificates").status_code == 403, "普通学生看不到列表"

    # 班委在这张表上什么都做不了，那附件也不该给他看
    assert cp.cm.get(f"/api/certificates/{rid}/attachment/0/admin").status_code == 403
    assert cp.b.client.get(f"/api/certificates/{rid}/attachment/0/admin").status_code == 200


def test_committee_only_sees_a_masked_list(cp):
    """班委只看得到「谁、什么时候、办到哪一步」；标题与收文单位留首尾，其余遮掉"""
    rid = submit(cp)
    rows = cp.cm.get("/api/certificates").json()
    assert [x["id"] for x in rows] == [rid]
    assert rows[0]["student_name"] == "丙"
    # 不全码：留首尾各一个字，连起来还看得出大概办的什么
    assert rows[0]["title"] == "在＊＊明"
    assert rows[0]["recipient"] == "某＊＊＊＊＊＊＊部"
    assert rows[0]["content"] is None and rows[0]["extra_request"] is None
    assert rows[0]["attachments"] == [] and rows[0]["result_original_name"] is None

    # 两字以内的没中间可留，整串打掉
    submit(cp, title="证明")
    assert cp.cm.get("/api/certificates").json()[0]["title"] == "＊＊"

    # 管理员看到的还是原样
    row = [x for x in cp.b.client.get("/api/certificates").json() if x["id"] == rid][0]
    assert row["title"] == "在读证明" and row["recipient"] == FORM["recipient"]
    assert len(row["attachments"]) == 1


def test_committee_sees_their_own_application_unmasked(cp):
    """自己交的单子不用遮 —— 本来就是他自己的申请"""
    r = cp.cm.post("/api/certificates", data=FORM,
                   files={"attachments": ("basis.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    mine = r.json()["id"]

    row = [x for x in cp.cm.get("/api/certificates").json() if x["id"] == mine][0]
    assert row["title"] == FORM["title"] and row["recipient"] == FORM["recipient"]
    assert row["content"] == FORM["content"]
    assert len(row["attachments"]) == 1


def test_multiple_attachments_come_down_as_one_zip(cp):
    """学生一次交五个附件，审核的人不想一个个另存 —— 打包成 zip 一次带走"""
    rid = submit(cp, files=[("一.png", PNG, "image/png"), ("二.png", PNG, "image/png"),
                            ("三.pdf", PDF, "application/pdf")])
    assert len(attachments_of(cp, rid)) == 3

    r = cp.b.client.get(f"/api/certificates/{rid}/attachments/zip")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    with ZipFile(io.BytesIO(r.content)) as bundle:
        assert bundle.namelist() == ["一.png", "二.png", "三.pdf"]
        assert bundle.read("三.pdf") == PDF
    assert ".zip" in unquote(r.headers["content-disposition"])

    # 包里是申请材料：班委拿不到（与列表脱敏同一口径），申请人本人可以打一份留底
    assert cp.cm.get(f"/api/certificates/{rid}/attachments/zip").status_code == 403
    mine = cp.applicant.get(f"/api/certificates/{rid}/attachments/zip")
    assert mine.status_code == 200, mine.text
    with ZipFile(io.BytesIO(mine.content)) as bundle:
        assert bundle.namelist() == ["一.png", "二.png", "三.pdf"]
    # 同班同学看别人的证明附件同样不行
    other = as_student(cp.b, CLASSMATE)
    assert other.get(f"/api/certificates/{rid}/attachments/zip").status_code == 403
    other.close()


def test_zip_keeps_same_named_files_apart(cp):
    """两个都叫「扫描件.jpg」时不能互相覆盖"""
    rid = submit(cp, files=[("扫描件.jpg", PNG, "image/png"), ("扫描件.jpg", PNG, "image/png")])
    r = cp.b.client.get(f"/api/certificates/{rid}/attachments/zip")
    with ZipFile(io.BytesIO(r.content)) as bundle:
        assert bundle.namelist() == ["扫描件.jpg", "扫描件(2).jpg"]


# ---------- 受理到成品 ----------

def test_the_whole_flow_from_submit_to_download(cp):
    rid = submit(cp)

    # 未受理时审批点不动（证明原先那两个漏洞的回归）
    r = cp.b.client.post(f"/api/certificates/{rid}/approve")
    assert r.status_code == 400 and "受理" in r.json()["detail"]
    r = cp.b.client.post(f"/api/certificates/{rid}/reject", json={"reason": "材料不对"})
    assert r.status_code == 400 and "受理" in r.json()["detail"]
    assert status_of(cp, rid) == "pending"

    # 审批轮不到班委
    assert cp.cm.post(f"/api/certificates/{rid}/approve").status_code == 403
    assert cp.cm.post(f"/api/certificates/{rid}/accept").status_code == 403

    assert accept(cp, rid).status_code == 200
    assert cp.b.client.post(f"/api/certificates/{rid}/approve").status_code == 200
    assert status_of(cp, rid) == "approved"

    # 通过之后：说明学生那侧也看得到审核人
    assert cp.applicant.get("/api/certificates/my").json()[0]["reviewer_name"]

    r = upload_result(cp, rid)
    assert r.status_code == 200, r.text

    r = cp.applicant.get(f"/api/certificates/{rid}/result/0")
    assert r.status_code == 200, r.text
    assert r.content == PDF, "下载到的就是上传的那份"
    # 文件名按 RFC 5987 编码（中文名要 percent-encode），解回来再比
    assert "证明.pdf" in unquote(r.headers["content-disposition"])

    assert cp.b.client.get(f"/api/certificates/{rid}/result/0").status_code == 200
    assert cp.classmate.get(f"/api/certificates/{rid}/result/0").status_code == 403
    assert cp.cm.get(f"/api/certificates/{rid}/result/0").status_code == 403, "班委既不是本人也不是管理员，成品不给下"


def test_the_pdf_result_carries_a_watermark(cp):
    """成品是真 PDF 时，谁下走的必须带水印（系统直接发出去的裸 PDF 一律留痕）"""
    from app.services import extract_watermark, parse_watermark_token

    rid = submit(cp)
    approve(cp, rid)
    assert upload_result(cp, rid, name="成品证明.pdf", data=PDF_REAL).status_code == 200

    r = cp.applicant.get(f"/api/certificates/{rid}/result/0")
    assert r.status_code == 200, r.text
    parsed = parse_watermark_token(extract_watermark(r.content) or "")
    assert parsed is not None, "下载到的成品里没找到水印"
    # 来源段是 crt：溯源要落到「证明申请」这张表，不能按公告/请假那张同号的去查
    assert parsed["source"] == "crt" and parsed["file_id"] == rid
    assert parsed["user_no"] == APPLICANT
    # 水印是不可见文本，正文照旧读得出来
    from app import pdf_archive

    doc = pdf_archive.open(stream=r.content, filetype="pdf")
    assert "Sample Result" in doc[0].get_text()

    # 管理员走同一个 /result/{index}，下到的也是打了水印的一份，令牌记的是他
    admin_r = cp.b.client.get(f"/api/certificates/{rid}/result/0")
    admin_parsed = parse_watermark_token(extract_watermark(admin_r.content) or "")
    assert admin_parsed["source"] == "crt" and admin_parsed["user_no"] == ADMIN

    # 拿这份 PDF 去溯源，要认出是「谁的证明申请」
    traced = cp.b.client.post(
        "/api/admin/file-access-logs/extract",
        files={"file": ("成品证明.pdf", r.content, "application/pdf")},
    )
    assert traced.status_code == 200, traced.text
    assert traced.json()["source_type"] == "certificate"


def test_the_pdf_attachment_carries_a_watermark(cp):
    """依据/范本是学生自己传的，系统只是转手 —— 一样盖水印"""
    from app.services import extract_watermark, parse_watermark_token

    rid = submit(cp, files=[("依据.pdf", PDF_REAL, "application/pdf")])

    r = cp.applicant.get(f"/api/certificates/{rid}/attachment/0")
    assert r.status_code == 200, r.text
    parsed = parse_watermark_token(extract_watermark(r.content) or "")
    assert parsed is not None, "附件下载里没找到水印"
    assert parsed["source"] == "crt" and parsed["file_id"] == rid
    assert parsed["user_no"] == APPLICANT

    # 图片不是 PDF，一个字节都不该动（水印只盖在 PDF 上）
    pid = submit(cp, files=[("依据.png", PNG, "image/png")])
    assert cp.applicant.get(f"/api/certificates/{pid}/attachment/0").content == PNG


def test_the_result_can_only_be_uploaded_after_approval(cp):
    rid = submit(cp)
    r = upload_result(cp, rid)
    assert r.status_code == 400 and "未通过" in r.json()["detail"]

    accept(cp, rid)
    assert upload_result(cp, rid).status_code == 400, "受理了也还没通过"

    assert cp.b.client.post(f"/api/certificates/{rid}/approve").status_code == 200
    r = upload_result(cp, rid, name="证明.docx", data=b"PK\x03\x04")
    assert r.status_code == 400 and "PDF" in r.json()["detail"]

    assert cp.b.client.get(f"/api/certificates/{rid}/result/0").status_code == 404, "还没传"
    assert cp.applicant.get(f"/api/certificates/{rid}/result/0").status_code == 404


def test_the_result_must_be_pdf_or_an_archive(cp):
    """成品只收 PDF 与压缩包：整包扫描件压成 zip 是常事，裸图片和 Word 都不收"""
    rid = submit(cp)
    approve(cp, rid)

    r = upload_result(cp, rid, name="拍照.jpg", data=PNG)
    assert r.status_code == 400 and "PDF" in r.json()["detail"], r.text

    packed = b"PK\x03\x04stub"
    assert upload_result(cp, rid, name="成品.zip", data=packed).status_code == 200
    got = cp.applicant.get(f"/api/certificates/{rid}/result/0")
    assert got.content == packed, "压缩包按原字节下发"

    r = upload_result(cp, rid, name="成品.docx", data=b"PK\x03\x04")
    assert r.status_code == 400 and "PDF" in r.json()["detail"]


def test_result_preview_and_download_are_logged_apart(cp):
    """成品默认 inline 预览（记「查看」），带 download=true 才真下载（记「下载」）

    学生点成品想先看一眼是不是这张 —— 预览不该被记成「下载」，日志里要能分开。
    """
    rid = submit(cp)
    approve(cp, rid)
    assert upload_result(cp, rid, name="成品.pdf").status_code == 200

    preview = cp.applicant.get(f"/api/certificates/{rid}/result/0")
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-disposition"].startswith("inline")

    saved = cp.applicant.get(f"/api/certificates/{rid}/result/0?download=true")
    assert saved.status_code == 200, saved.text
    assert saved.headers["content-disposition"].startswith("attachment")

    actions = [
        a for (a,) in cp.b.rows(
            "SELECT action FROM file_access_logs WHERE source = 'certificate' ORDER BY id"
        )
    ]
    assert actions == ["view", "download"]


def test_attachment_preview_and_download_are_logged_apart(cp):
    """依据/范本默认 inline 预览（记「查看」），带 download=1 才真下载（记「下载」）

    本人和管理员两条口都要分开记：以前本人那条一律记成「下载」，
    打开材料看一眼就被当成下载走了。
    """
    rid = submit(cp)  # 默认带一张 basis.png

    preview = cp.applicant.get(f"/api/certificates/{rid}/attachment/0")
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-disposition"].startswith("inline")

    saved = cp.applicant.get(f"/api/certificates/{rid}/attachment/0?download=1")
    assert saved.status_code == 200, saved.text
    assert saved.headers["content-disposition"].startswith("attachment")

    admin_preview = cp.b.client.get(f"/api/certificates/{rid}/attachment/0/admin")
    assert admin_preview.status_code == 200, admin_preview.text
    assert admin_preview.headers["content-disposition"].startswith("inline")

    admin_saved = cp.b.client.get(f"/api/certificates/{rid}/attachment/0/admin?download=1")
    assert admin_saved.status_code == 200, admin_saved.text
    assert admin_saved.headers["content-disposition"].startswith("attachment")

    actions = [
        a for (a,) in cp.b.rows(
            "SELECT action FROM file_access_logs WHERE source = 'certificate' ORDER BY id"
        )
    ]
    assert actions == ["view", "download", "view", "download"]


def test_a_second_result_is_appended_not_replaced(cp):
    """再传一份是追加：正本 + 副本各留一份，不是把上一份冲掉"""
    rid = submit(cp)
    approve(cp, rid)
    assert upload_result(cp, rid, name="旧.pdf").status_code == 200
    first = cp.b.rows("SELECT result_file FROM certificate_requests WHERE id = ?", rid)[0][0]

    second = b"%PDF-1.4\nsecond\n%%EOF\n"
    assert upload_result(cp, rid, name="新.pdf", data=second).status_code == 200
    assert cp.applicant.get(f"/api/certificates/{rid}/result/1").content == second
    assert (cp.result_dir / first).exists(), "追加不该删掉前一份"


def test_downloading_a_result_leaves_a_trace_the_watermark_can_be_checked_against(cp):
    """下载成品要留一条下发记录 —— 水印上的「谁、何时」靠它验真

    水印是 PDF 里的一行文本，谁都能照抄；日志是服务端写的。核得上才说明这份水印
    确实是本实例签发的那一份（伪造的、或者别实例出的，核不上）。
    """
    from app.services import extract_watermark, make_watermark_token, parse_watermark_token
    from app.utils.pdf_download import watermark_pdf_bytes

    rid = submit(cp)
    approve(cp, rid)
    assert upload_result(cp, rid, name="成品证明.pdf", data=PDF_REAL).status_code == 200

    r = cp.applicant.get(f"/api/certificates/{rid}/result/0?download=true")
    assert r.status_code == 200, r.text
    rows = cp.b.rows(
        "SELECT user_no, source, file_id FROM file_access_logs WHERE source = 'certificate' AND file_id = ?",
        rid,
    )
    assert rows and rows[-1][0] == APPLICANT, rows

    # 拿下载到的这一份去溯源：日志核得上，动作是下载
    traced = cp.b.client.post(
        "/api/admin/file-access-logs/extract",
        files={"file": ("成品证明.pdf", r.content, "application/pdf")},
    )
    assert traced.status_code == 200, traced.text
    data = traced.json()
    assert data["log_matched"] is True, data
    assert data["source_type"] == "certificate"
    assert data["action"] == "download"

    # 把水印抄到「没下载过这份」的人名下：核不上，界面据此提示可能不是本系统签发
    fake = make_watermark_token(rid, CLASSMATE, source="crt")
    forged = watermark_pdf_bytes(PDF_REAL, fake)
    assert parse_watermark_token(extract_watermark(forged) or "")["user_no"] == CLASSMATE
    traced_fake = cp.b.client.post(
        "/api/admin/file-access-logs/extract",
        files={"file": ("伪造.pdf", forged, "application/pdf")},
    )
    assert traced_fake.status_code == 200, traced_fake.text
    assert traced_fake.json()["log_matched"] is False
    assert "没找到对应的下发记录" in traced_fake.json()["message"]


def test_results_can_be_multiple_and_zip_keeps_watermarks(cp):
    """成品可以多份；打包下载时包里的 PDF 逐份盖水印，不能靠打包绕过去"""
    from app.services import extract_watermark, parse_watermark_token

    rid = submit(cp)
    approve(cp, rid)
    r = upload_results(cp, rid, [("一本.pdf", PDF_REAL), ("二本.pdf", PDF_REAL)])
    assert r.status_code == 200, r.text

    row = [x for x in cp.b.client.get("/api/certificates").json() if x["id"] == rid][0]
    assert [item["name"] for item in row["results"]] == ["一本.pdf", "二本.pdf"]

    # 单份下载：裸 PDF 带水印
    single = cp.applicant.get(f"/api/certificates/{rid}/result/1")
    assert single.status_code == 200, single.text
    assert parse_watermark_token(extract_watermark(single.content) or "")

    # 打包：包里每一份 PDF 都带水印（同一个令牌）
    bundle = cp.applicant.get(f"/api/certificates/{rid}/results/zip")
    assert bundle.status_code == 200, bundle.text
    with ZipFile(io.BytesIO(bundle.content)) as zf:
        assert sorted(zf.namelist()) == ["一本.pdf", "二本.pdf"]
        for name in zf.namelist():
            parsed = parse_watermark_token(extract_watermark(zf.read(name)) or "")
            assert parsed and parsed["file_id"] == rid, f"{name} 在包里没带水印"

    # 最多 5 份：已有 2 份，再传 4 份就超了
    over = upload_results(cp, rid, [(f"第{i}.pdf", PDF) for i in range(4)])
    assert over.status_code == 400 and "最多 5 份" in over.json()["detail"]

    # 删掉一份，剩下的照样能下
    assert cp.b.client.delete(f"/api/certificates/{rid}/result/0").status_code == 200
    row = [x for x in cp.b.client.get("/api/certificates").json() if x["id"] == rid][0]
    assert [item["name"] for item in row["results"]] == ["二本.pdf"]


def test_an_empty_attachment_application_can_still_be_accepted(cp):
    """附件选填，所以必须有一个不依赖「打开材料」的受理入口 —— 否则这种单子永久卡死"""
    rid = submit(cp, files=None)
    assert attachments_of(cp, rid) == []

    before = inbox_total(cp.b)
    r = accept(cp, rid)
    assert r.status_code == 200, r.text
    assert status_of(cp, rid) == "accepted"
    assert inbox_total(cp.b) == before, "受理不发通知"

    # 受理也不记审核人/审核时间：记上去的话，这条还没批的申请会提前出现在「我审批的」里
    assert cp.b.rows(
        "SELECT reviewer_no, reviewed_at FROM certificate_requests WHERE id = ?", rid,
    )[0] == (None, None)

    assert cp.b.client.post(f"/api/certificates/{rid}/approve").status_code == 200


# ---------- 迁移后老库里的这一列 ----------

def test_a_legacy_row_has_an_empty_correction_reason(cp):
    """补列补出来的是空串（= 没被打回过），不是 NULL —— 前端拿它判真假值"""
    rid = submit(cp)
    assert cp.b.rows(
        "SELECT correction_reason FROM certificate_requests WHERE id = ?", rid)[0][0] == ""
    assert Path(cp.attach_dir).exists()


# ---------- 列表筛选的四档 ----------

def _at(cp, status) -> int:
    """提交一条，再把库里的状态直接改成目标值（理由见 test_leave_sign_api.py 同名帮手）"""
    rid = submit(cp)
    cp.b.run("UPDATE certificate_requests SET status = ? WHERE id = ?", status, rid)
    return rid


def test_the_status_filter_has_a_closed_bucket(cp):
    """筛选器就四档：待处理 / 待补正 / 已办结 / 全部（默认「全部」）

    「已办结」要把通过和驳回都收进来，漏一个就永远筛不全 —— 三个办件的列表接口
    各写了一遍这个分支，所以三个文件里各有一条同样的用例
    """
    made = {s: _at(cp, s) for s in
            ("pending", "accepted", "correcting", "approved", "rejected")}

    def ids(status):
        url = f"/api/certificates?status={status}" if status else "/api/certificates"
        r = cp.b.client.get(url)
        assert r.status_code == 200, r.text
        return {row["id"] for row in r.json()}

    assert ids("open") == {made["pending"], made["accepted"]}, "待处理 = 待受理 + 已受理"
    assert ids("correcting") == {made["correcting"]}
    assert ids("closed") == {made["approved"], made["rejected"]}, "已办结 = 已通过 + 已驳回"
    assert ids("") == set(made.values()), "不传 status 就是全部"


# ---------- 管理员补录申请依据 ----------

def test_admin_can_append_the_missing_attachment(cp):
    """依据是选填的：学生一份都不带也能交，缺的由管理员后补

    补的语义是「追加」不是「替换」—— 补一个把原来那批冲掉，等于让学生重交。
    """
    rid = submit(cp, files=None)
    assert attachments_of(cp, rid) == []

    r = cp.b.client.post(f"/api/certificates/{rid}/attachments",
                         files={"files": ("依据.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    assert [a["name"] for a in attachments_of(cp, rid)] == ["依据.pdf"]

    r = cp.b.client.post(f"/api/certificates/{rid}/attachments",
                         files={"files": ("补充.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    assert [a["name"] for a in attachments_of(cp, rid)] == ["依据.pdf", "补充.png"]

    # 补材料不动审核状态，也不该把人从「已受理」推回去
    assert status_of(cp, rid) == "pending"
    assert cp.b.client.post(f"/api/certificates/{rid}/accept").status_code == 200
    r = cp.b.client.post(f"/api/certificates/{rid}/attachments",
                         files={"files": ("再补.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    assert status_of(cp, rid) == "accepted"


def test_append_is_capped_by_the_five_in_total(cp):
    rid = submit(cp, files=(("a.png", PNG, "image/png"), ("b.png", PNG, "image/png")))
    r = cp.b.client.post(
        f"/api/certificates/{rid}/attachments",
        files=[("files", (f"c{i}.png", PNG, "image/png")) for i in range(4)],
    )
    assert r.status_code == 400 and "最多还能补 3" in r.json()["detail"]
    assert len(attachments_of(cp, rid)) == 2, "拒了就不许留下半个文件"

    # 正好填满可以
    r = cp.b.client.post(
        f"/api/certificates/{rid}/attachments",
        files=[("files", (f"c{i}.png", PNG, "image/png")) for i in range(3)],
    )
    assert r.status_code == 200, r.text
    assert len(attachments_of(cp, rid)) == 5

    # 满了就再没有补的入口，后端也不能松
    r = cp.b.client.post(f"/api/certificates/{rid}/attachments",
                         files={"files": ("d.png", PNG, "image/png")})
    assert r.status_code == 400 and "上限" in r.json()["detail"]


def test_only_an_admin_can_append_and_not_after_revoked(cp):
    rid = submit(cp, files=None)
    files = {"files": ("依据.pdf", PDF, "application/pdf")}

    # 班委和学生本人都不是这个口子的主人：这是管理员补材料的入口
    assert cp.cm.post(f"/api/certificates/{rid}/attachments", files=files).status_code == 403
    assert cp.applicant.post(f"/api/certificates/{rid}/attachments", files=files).status_code == 403

    # 撤销后只剩归档的意义，不再给补
    approve(cp, rid)
    assert cp.b.client.post(f"/api/certificates/{rid}/revoke").status_code == 200
    r = cp.b.client.post(f"/api/certificates/{rid}/attachments", files=files)
    assert r.status_code == 400 and "撤销" in r.json()["detail"]
