"""选票模式：创建、填写、有效性、记名/不记名查看与 PDF 导出"""
from datetime import datetime, timedelta
import io
import re
import zipfile

import httpx
import pytest

from conftest import png_bytes
from test_polls import ADMIN, ADMIN_PW, PEOPLE, _world

PW = "initpass123"
PNG = png_bytes()


@pytest.fixture
def b(backend):
    return _world(backend, "poll_ballot.db")


def _client(b, no):
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    password = ADMIN_PW if no == ADMIN else f"0100{no[-2:]}"
    r = c.post("/api/auth/login", json={"student_no": no, "password": password})
    assert r.status_code == 200, r.text
    return c


def _create(b, anonymous=False):
    now = datetime.now()
    targets = [ADMIN] + [no for no, _ps in PEOPLE]
    r = b.client.post("/api/polls", json={
        "title": "支部委员选举",
        "anonymous": anonymous,
        "mode": "ballot",
        "start_at": (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        "end_at": (now + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        "targets": targets,
        "ballot": {
            "org_name": "测试单位机关委员会",
            "ballot_title": "测试党支部委员会委员选票",
            "subtitle": "候选人按姓氏笔画为序排列",
            "instructions": "1.应选 2 名。\\n2.同意的画○。",
            "max_winners": 2,
            "columns_per_row": 8,
            "candidates": [
                {"name": "候选人甲"},
                {"name": "候选人乙"},
                {"name": "候选人丙"},
            ],
        },
    })
    assert r.status_code == 200, r.text
    return r.json()


def _submit(client, pid, marks):
    return client.post(f"/api/polls/{pid}/ballot", json={"marks": marks})


def _has_underline_below(page, needle: str) -> bool:
    """文字下面有没有一条横线

    `<u>` 在 PDF 里不是字体自带的装饰，是 reportlab 单独画的一笔 line，
    所以只能翻 drawings 找：横着、贴着字底、并且盖住这段字。
    """
    hits = page.search_for(needle)
    if not hits:
        return False
    box = hits[0]
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            p1, p2 = item[1], item[2]
            if abs(p1.y - p2.y) > 0.6:
                continue
            left, right = sorted((p1.x, p2.x))
            if (box.y1 - 3 <= p1.y <= box.y1 + 8
                    and left <= box.x0 + 2 and right >= box.x1 - 2):
                return True
    return False


def test_ballot_poll_can_grant_managers(b):
    """选票模式也能指定他人共同管理：被授权的人能看、能管这场投票"""
    poll = _create(b)
    no = PEOPLE[0][0]
    assert b.client.put(f"/api/admin/users/{no}/role", json={"role": "committee"}).status_code == 200

    r = b.client.put(f"/api/polls/{poll['id']}/managers", json={"manager_nos": [no]})
    assert r.status_code == 200, r.text
    assert r.json()["manager_nos"] == [no]

    manager = _client(b, no)
    detail = manager.get(f"/api/polls/{poll['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["can_manage"] is True
    # 被授权的人可以按管理动作收尾这场选票
    assert manager.post(f"/api/polls/{poll['id']}/close").status_code == 200
    manager.close()


def test_ballot_create_and_valid_invalid_submission(b):
    poll = _create(b)
    assert poll["mode"] == "ballot"
    assert poll["candidate_count"] == 3
    assert poll["question_count"] == 0
    assert [c["name"] for c in poll["ballot"]["candidates"]] == [
        "候选人甲", "候选人乙", "候选人丙",
    ]

    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    c2 = _client(b, PEOPLE[0][0])
    r = _submit(c2, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
        {"candidate_id": candidates["候选人乙"], "mark": "agree"},
        {"candidate_id": candidates["候选人丙"], "mark": "disagree"},
    ])
    assert r.status_code == 200, r.text
    assert r.json()["my_ballot"]["is_valid"] is True
    assert r.json()["my_ballot"]["agree_count"] == 2
    c2.close()

    c4 = _client(b, PEOPLE[2][0])
    r = _submit(c4, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
        {"candidate_id": candidates["候选人乙"], "mark": "agree"},
        {"candidate_id": candidates["候选人丙"], "mark": "disagree"},
        {"candidate_id": None, "candidate_name": "另选人", "writein_order": 3},
    ])
    assert r.status_code == 200, r.text
    assert r.json()["my_ballot"]["is_valid"] is False
    assert "超过应选人数" in r.json()["my_ballot"]["invalid_reason"]
    c4.close()

    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200
    stats = b.client.get(f"/api/polls/{poll['id']}/ballot-result").json()
    assert stats["total_submissions"] == 2
    assert stats["valid_count"] == 1
    assert stats["invalid_count"] == 1
    # 同意率的分母是表决范围人数（管理员 + 5 人），不是有效票数
    assert stats["target_count"] == 6
    assert {row["name"]: row for row in stats["candidates"]}["候选人甲"]["percent"] == 17
    # 整张无效的那票不进统计：它的另选人也不算
    assert stats["writeins"] == []
    by_name = {row["name"]: row for row in stats["candidates"]}
    assert by_name["候选人甲"]["agree"] == 1
    assert by_name["候选人丙"]["agree"] == 0
    assert by_name["候选人丙"]["disagree"] == 1
    assert "另选人" not in by_name


def test_writein_requires_opposing_candidate_above(b):
    poll = _create(b)
    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[1][0])
    r = _submit(voter, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
        {"candidate_id": candidates["候选人乙"], "mark": "agree"},
        {"candidate_id": candidates["候选人丙"], "mark": "disagree"},
        # 栏位 1 对应候选人甲；他不是“不同意”，这个另选要被忽略
        {"candidate_id": None, "candidate_name": "无效另选人", "writein_order": 1},
    ])
    assert r.status_code == 200, r.text
    assert r.json()["my_ballot"]["agree_count"] == 2
    assert r.json()["my_ballot"]["is_valid"] is True
    marks = r.json()["my_ballot"]["marks"]
    assert not any(m["candidate_name"] == "无效另选人" for m in marks)
    voter.close()


def test_agree_rate_is_against_whole_scope(b):
    """同意率 = 同意票数 / 有权表决人数：只来一两个人投票时不会显示成 100%"""
    poll = _create(b)
    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
        {"candidate_id": candidates["候选人乙"], "mark": "agree"},
        {"candidate_id": candidates["候选人丙"], "mark": "abstain"},
    ]).status_code == 200
    voter.close()

    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200
    stats = b.client.get(f"/api/polls/{poll['id']}/ballot-result").json()
    assert stats["valid_count"] == 1
    assert stats["target_count"] == 6, "分母是表决范围人数（管理员 + 5 人）"
    rows = {row["name"]: row for row in stats["candidates"]}
    assert rows["候选人甲"]["agree"] == 1
    assert rows["候选人甲"]["percent"] == 17  # 1 / 6 = 16.7%
    assert rows["候选人丙"]["percent"] == 0


def test_writein_joins_result_table_with_mark(b):
    """有效另选人计入统计，并作为 [另选] 行出现在结果表格里"""
    poll = _create(b)
    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[1][0])
    r = _submit(voter, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
        {"candidate_id": candidates["候选人乙"], "mark": "disagree"},
        {"candidate_id": candidates["候选人丙"], "mark": "disagree"},
        {"candidate_id": None, "candidate_name": "张三", "writein_order": 3},
    ])
    assert r.status_code == 200, r.text
    assert r.json()["my_ballot"]["is_valid"] is True
    voter.close()

    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200
    stats = b.client.get(f"/api/polls/{poll['id']}/ballot-result").json()
    assert stats["writeins"] == [{"name": "张三", "count": 1}]
    rows = {row["name"]: row for row in stats["candidates"]}
    assert rows["张三"]["is_writein"] is True
    assert rows["张三"]["agree"] == 1
    assert rows["张三"]["disagree"] == 0
    # 1 票 / 6 个有权表决的人
    assert rows["张三"]["percent"] == 17
    assert rows["候选人甲"]["is_writein"] is False
    # 另选行排在候选人之后
    assert [row["name"] for row in stats["candidates"]][-1] == "张三"


def test_tally_report_pdf(b, tmp_path):
    """计票报告：进行中不给生成、人数自洽、监票人限本场、每场只生成一次、之后只能下载"""
    # 报告是落盘存档的（目录由 conftest 的 TALLY_REPORT_DIR 指到 tmp_path）
    report_path = tmp_path / "tally_reports"

    poll = _create(b)
    ids = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": ids["候选人甲"], "mark": "agree"},
        {"candidate_id": ids["候选人乙"], "mark": "agree"},
        {"candidate_id": ids["候选人丙"], "mark": "disagree"},
    ]).status_code == 200
    voter.close()

    url = f"/api/polls/{poll['id']}/ballot-report"
    body = {"title": "支部委员会选举计票报告", "attendees_expected": 6, "attendees_present": 5}

    # 还在收票：报告里的数字还会变，不许生成
    r = b.client.post(url, json=body)
    assert r.status_code == 400 and "结束" in r.json()["detail"]
    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200

    # 实到会多于应到会：多半是填反了
    r = b.client.post(url, json={**body, "attendees_expected": 4})
    assert r.status_code == 400 and "应到" in r.json()["detail"]
    # 实到会少于已收回的票数：报告会自相矛盾
    r = b.client.post(url, json={**body, "attendees_present": 0})
    assert r.status_code == 400 and "实到" in r.json()["detail"]
    # 监票人不在本场名单里
    r = b.client.post(url, json={**body, "supervisor_no": "2099000001"})
    assert r.status_code == 400 and "监票人" in r.json()["detail"]
    # 计票人同样被这份名单卡住
    r = b.client.post(url, json={**body, "counter_no": "2099000001"})
    assert r.status_code == 400 and "计票人" in r.json()["detail"]

    # 对这场投票没有管理权的人：生成和下载都不给（越权一律 404，不说「有这场投票」）
    outsider = _client(b, PEOPLE[0][0])
    assert outsider.post(url, json=body).status_code == 404
    assert outsider.get(url).status_code == 404
    outsider.close()

    # 没生成过就想下载：400 说清楚
    r = b.client.get(url)
    assert r.status_code == 400 and "还没生成" in r.json()["detail"]

    # 上传监票人的签字，让落款处真印上图
    sid = b.rows("SELECT id FROM students WHERE student_no = ?", PEOPLE[1][0])[0][0]
    up = b.client.post(
        f"/api/sign-photos/image/{sid}",
        files={"file": ("sign.png", PNG, "image/png")},
    )
    assert up.status_code < 300, up.text

    r = b.client.post(url, json={
        **body, "supervisor_no": PEOPLE[1][0], "counter_no": PEOPLE[2][0],
    })
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"
    generated = r.content
    # 落盘的是**没打水印的母本**，下发的那份是现打的：母本里不能再有令牌，
    # 否则每次下载再叠一条，文件里就会出现两组水印（自己跟自己冲突）
    saved = (report_path / f"{poll['id']}.pdf").read_bytes()
    assert saved[:4] == b"%PDF"
    from app.services import extract_watermark
    assert extract_watermark(saved) is None, "母本不该带水印"

    # 报告只有标题用思源宋体 SemiBold，正文仍是朱雀仿宋（标题纯中文，换字体不挪位置；
    # 正文含 ASCII，思源宋体的 ASCII 比朱雀仿宋宽三成，换过去会重新折行 ——
    # 见 pdf_kit.TITLE_FONT_NAME）
    from app import pdf_archive

    page = pdf_archive.open(stream=generated, filetype="pdf")[0]
    spans = [s for bl in page.get_text("dict")["blocks"]
             for line in bl.get("lines", []) for s in line["spans"]]
    titles = [s for s in spans if round(s["size"], 1) == 22.0]  # 标题是全篇唯一的 22pt
    assert titles and all(s["font"] == "NotoSerifSC-SemiBold" for s in titles), \
        "计票报告标题该是思源宋体 SemiBold"
    # 正文里不许再出现标题字体（标题以外的字体集合里没有它）；不钉死「只有仿宋」——
    # 报告里本来就有 reportlab 默认字体留下的片段（水印层空文本之类）
    assert "NotoSerifSC-SemiBold" not in {s["font"] for s in spans if s not in titles}

    # 正文文案与数字排版：去掉所有空白再比对（PDF 折行处会有换行符）
    flat = "".join(page.get_text().split())
    assert "受大会委托，我作为监票人，现在向各位报告计票情况。" in flat
    assert "根据相关规定，监票人、计票人在会议主持人的组织下" in flat
    # 应到 6 / 实到 5 / 发出 5 / 收回 1：到会率 83.3%，占发出总数 20%
    assert "本次应到会6人，实到会5人" in flat
    assert "到会率83.3%" in flat
    assert "共发出选票5张，收回选票1张" in flat
    assert "收回选票数占发出总数的20%" in flat
    assert "符合规定" not in flat, "结论句已改成「本次选举有效」，别再带回旧措辞"
    # 3 名候选人应选 2 名 → 差额，差额率 = 1/2 = 50%
    assert "本次应选2名，为差额选举（差额率50%）。" in flat
    # 同意率按一位小数（报告里 1 位同意 / 6 位表决范围 = 16.7%）
    assert "16.7%" in flat

    # 落款处带校验码：码就是这一场在库里的号，印在签字下面、日期上面
    from app.services.ballot_pdf_service import parse_check_code

    code = re.search(r"校验码：([0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4})", flat).group(1)
    assert parse_check_code(code)[:3] == ("tally", poll["id"], 0), "报告的码要指向场次 id"
    code_at = flat.index("校验码：")
    assert flat.index("监票人：") < code_at, "码在签字下面"
    assert code_at < flat.rindex("日"), "码在落款日期上面"

    # 水印来源段必须和选票分开：两者 file_id 都是 polls.id，共用 pvb 的话
    # 管理员把计票报告传去溯源，会被认成「选票」
    from app.services.pdf_watermark_service import (
        TOKEN_SOURCE_POLL_TALLY, extract_watermark, parse_watermark_token,
    )
    parsed = parse_watermark_token(extract_watermark(generated) or "")
    assert parsed and parsed["source"] == TOKEN_SOURCE_POLL_TALLY

    # 第二个人再点生成：被挡下，不能出「同一场投票的第二份报告」
    r = b.client.post(url, json={**body, "title": "重新生成试试"})
    assert r.status_code == 400 and "只能生成一次" in r.json()["detail"]

    # 下载拿到的还是当初生成的那一份（不是重新排版出来的），但水印是**下载时**
    # 现打的：字节必然和生成那一刻不同，内容和页面结构必须一致
    r = b.client.get(url, params={"download": 1})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:5] == b"%PDF-"
    from app import pdf_archive
    doc_dl = pdf_archive.open(stream=r.content, filetype="pdf")
    text_dl = "".join(page.get_text() for page in doc_dl)
    assert "计票报告" in text_dl and "监票人" in text_dl
    assert f"校验码：{code}" in text_dl
    # 下载这一份上的水印是下载人（还是这个管理员）的、且来源仍是 pvt
    dl_parsed = parse_watermark_token(extract_watermark(r.content) or "")
    assert dl_parsed and dl_parsed["source"] == TOKEN_SOURCE_POLL_TALLY
    assert dl_parsed["file_id"] == poll["id"]

    # 结果接口带上生成记录，前端靠它把按钮切成「下载」
    stats = b.client.get(f"/api/polls/{poll['id']}/ballot-result").json()
    assert stats["report_generated_at"]
    assert stats["report_generated_by"] == "甲"  # 管理员账号的姓名，不是学号

    # 谁被印上了签字、谁下载过，都要留痕
    actions = {a for (a,) in b.rows(
        "SELECT action FROM operation_logs WHERE action LIKE '%计票报告'"
    )}
    assert {"生成计票报告", "下载计票报告"} <= actions
    detail = b.rows(
        "SELECT detail FROM operation_logs WHERE action = '生成计票报告' ORDER BY id DESC LIMIT 1"
    )[0][0]
    assert "监票人" in detail and "计票人" in detail


def test_tally_report_store_only_for_native_download(b, tmp_path):
    """deliver=0 只生成落盘；预览记查看、带 download=1 下载记下载"""
    poll = _create(b)
    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200
    url = f"/api/polls/{poll['id']}/ballot-report"
    body = {"title": "计票报告", "attendees_expected": 6, "attendees_present": 5}
    r = b.client.post(url, params={"deliver": 0}, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["message"] == "计票报告已生成"
    assert (tmp_path / "tally_reports" / f"{poll['id']}.pdf").is_file()
    preview = b.client.get(url)
    assert preview.status_code == 200
    assert preview.content[:4] == b"%PDF"
    assert preview.headers["content-disposition"].startswith("inline")
    r = b.client.get(url, params={"download": 1})
    assert r.status_code == 200
    assert r.content[:4] == b"%PDF"
    assert r.headers["content-disposition"].startswith("attachment")
    logs = b.rows(
        "SELECT action FROM file_access_logs WHERE source = 'poll_tally' AND file_id = ? ORDER BY id",
        poll["id"],
    )
    assert [row[0] for row in logs] == ["view", "download"]
    ops = {a for (a,) in b.rows(
        "SELECT action FROM operation_logs WHERE action LIKE '%计票报告'"
    )}
    assert {"生成计票报告", "查看计票报告", "下载计票报告"} <= ops


def test_tally_report_paginates():
    """候选人多到要换页时：续页带「续表」和表头、数据一行不丢、落款不拆行

    跨页只重复表头的话，翻过去看不出这是续表；签字表以前还允许按行拆，
    「监票人」和「计票人」会分到两页。这里拿 200 名候选人逼出多页，逐页核对。
    """
    from datetime import datetime
    from types import SimpleNamespace

    from app import pdf_archive

    from app.services.ballot_pdf_service import generate_tally_report_pdf

    rows = [
        {"name": f"候选人{i:03d}", "agree": 30, "disagree": 1, "abstain": 0, "percent": 96}
        for i in range(200)
    ]
    pdf = generate_tally_report_pdf(
        SimpleNamespace(id=1, title="全体代表选举", created_at=datetime(2026, 3, 1, 9, 30)),
        {"total_submissions": 33, "valid_count": 32, "invalid_count": 1, "candidates": rows},
        attendees_expected=35, attendees_present=33,
        candidate_total=200, seats=10,
        supervisor_name="张三", counter_name="李四",
        exported_at=datetime(2026, 11, 29, 14, 30),
        watermark_token="pvt.testtoken",
    )
    doc = pdf_archive.open(stream=pdf, filetype="pdf")
    assert doc.page_count > 2, "200 名候选人不该只排得一两页"

    seen = 0
    for i, page in enumerate(doc):
        text = page.get_text()
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        # 水印是交错拆段的碎片，完整令牌不会出现在页面文本里；按 1pt 文本判断
        tiny = [
            span["text"] for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", []) for span in line.get("spans", [])
            if span.get("size", 99) <= 1.2 and span["text"].strip()
        ]
        assert len(tiny) >= 3, f"第{i + 1}页没有水印碎片"
        assert any("导出时间" in line for line in lines), f"第{i + 1}页没有页脚"
        assert f"第{i + 1}页，共{doc.page_count}页" in text, f"第{i + 1}页页码不对"
        data = [line for line in lines if line.startswith("候选人") and line != "候选人"]
        seen += len(data)
        if not data:
            continue  # 收尾页：表格已排完，只剩结语和落款
        # 这一页接着排表格行 → 表头（repeatRows）要跟过来，还要写明这是续表
        assert "候选人" in lines, f"第{i + 1}页表格跨页丢了表头"
        assert ("续表" in lines) == (i > 0), f"第{i + 1}页的「续表」标记不对"

    assert seen == 200, f"表格跨页丢行：只排出 {seen} 行"
    assert any(
        "监票人" in page.get_text() and "计票人" in page.get_text() for page in doc
    ), "监票人与计票人落款被拆到了两页"


def test_tally_report_title_fit():
    """标题太长：先缩字号求一行，实在要折行也不能让末行只剩一个字

    22pt 放不下就依次试 20/18/16；16pt 也放不下才折行，并从 22pt 往下退一档
    挑末行不止一个字的字号 —— 41 个字用 22pt 会折成「20+20+1」，最后一行孤零零
    一个「某」，退到 21pt 就是「21+20」。
    """
    from datetime import datetime
    from types import SimpleNamespace

    from app import pdf_archive

    from app.services.ballot_pdf_service import generate_tally_report_pdf

    base = "中共某某大学某某学院委员会选举计票报告"
    rows = [{"name": "甲", "agree": 5, "disagree": 0, "abstain": 0, "percent": 100}]

    def title_metrics(title):
        pdf = generate_tally_report_pdf(
            SimpleNamespace(id=1, title="测试", created_at=datetime(2026, 3, 1, 9, 30)),
            {"total_submissions": 5, "valid_count": 5, "invalid_count": 0, "candidates": rows},
            title=title, attendees_expected=5, attendees_present=5,
            candidate_total=1, seats=1,
            supervisor_name="张三", counter_name="李四",
            exported_at=datetime(2026, 11, 29, 14, 30), watermark_token="pvt.tk",
        )
        page = pdf_archive.open(stream=pdf, filetype="pdf")[0]
        spans = [
            s for bl in page.get_text("dict")["blocks"]
            for line in bl.get("lines", []) for s in line["spans"]
        ]
        big = [s for s in spans if s["size"] >= 15]  # 标题 22pt，缩字号后最小 16pt
        ys = sorted({round(s["bbox"][1], 1) for s in big})
        last = "".join(s["text"] for s in big if round(s["bbox"][1], 1) == ys[-1])
        return {round(s["size"], 1) for s in big}, len(ys), len(last)

    # 26 字：22pt 一行放不下，缩到 16pt 正好一行 —— 比折成两行体面
    sizes, lines, _ = title_metrics((base * 3)[:26])
    assert lines == 1 and sizes == {16.0}, f"26 字该缩到 16pt 排一行，实际 {sizes} / {lines} 行"

    # 41 字：怎么缩都放不下一行，折行时别让末行只剩一个字
    sizes, lines, tail = title_metrics((base * 3)[:41])
    assert lines == 2, f"41 字该折两行，实际 {lines} 行"
    assert tail >= 2, f"末行只剩 {tail} 个字，成孤字了"
    assert all(14 <= s <= 22 for s in sizes), f"字号跑出合理区间：{sizes}"


def test_tally_report_file_missing(b, tmp_path):
    """报告文件被人删了：下载直接报错，不偷偷重生成（「一次」不能这么绕过去）"""
    report_path = tmp_path / "tally_reports"

    poll = _create(b)
    ids = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": ids["候选人甲"], "mark": "agree"},
        {"candidate_id": ids["候选人乙"], "mark": "abstain"},
        {"candidate_id": ids["候选人丙"], "mark": "disagree"},
    ]).status_code == 200
    voter.close()
    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200

    url = f"/api/polls/{poll['id']}/ballot-report"
    body = {"attendees_expected": 6, "attendees_present": 5}
    assert b.client.post(url, json=body).status_code == 200
    (report_path / f"{poll['id']}.pdf").unlink()

    r = b.client.get(url)
    assert r.status_code == 400 and "丢失" in r.json()["detail"]
    # 也不能靠「再生成一次」把文件补回来
    assert b.client.post(url, json=body).status_code == 400


def test_tally_report_external_signer(b, tmp_path):
    """监票人/计票人可以是域外账号（老师等协助人员）

    域外账号没有 Student 行、也不在表决名单里，但监票人常是他们，所以：
    - 名单接口单独列他们，并标出有没有签字图；
    - 有签字图就印在落款，且**图与姓名同一行、整块靠右**；
    - 没签字图也照样能选，落款留手写横线。
    """
    from app import pdf_archive

    report_path = tmp_path / "tally_reports"
    ext, ext2 = "demo_teacher", "demo_teacher2"
    name, name2 = "示例老师", "示例老师二"

    poll = _create(b)
    ids = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": ids["候选人甲"], "mark": "agree"},
        {"candidate_id": ids["候选人乙"], "mark": "abstain"},
        {"candidate_id": ids["候选人丙"], "mark": "disagree"},
    ]).status_code == 200
    voter.close()
    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200

    # 一个有签字图，一个没有
    r = b.client.post("/api/admin/external-users", data={
        "login_name": ext, "display_name": name, "password": "extpass123", "role": "admin",
    }, files={"sign_photo": ("sign.png", PNG, "image/png")})
    assert r.status_code < 300, r.text
    r = b.client.post("/api/admin/external-users", data={
        "login_name": ext2, "display_name": name2, "password": "extpass123", "role": "committee",
    })
    assert r.status_code < 300, r.text

    signers_url = f"/api/polls/{poll['id']}/ballot-report/signers"
    rows = b.client.get(signers_url).json()
    assert {row["student_no"] for row in rows} == {ext, ext2}
    by_no = {row["student_no"]: row for row in rows}
    assert by_no[ext]["has_sign_photo"] is True
    assert by_no[ext2]["has_sign_photo"] is False
    assert by_no[ext]["name"] == name and by_no[ext]["is_external"] is True

    # 对这场没有管理权的人拿不到名单（越权一律 404）
    outsider = _client(b, PEOPLE[0][0])
    assert outsider.get(signers_url).status_code == 404
    outsider.close()

    url = f"/api/polls/{poll['id']}/ballot-report"
    body = {"attendees_expected": 6, "attendees_present": 5}
    r = b.client.post(url, json={
        **body, "supervisor_no": ext, "counter_no": ext2,
    })
    assert r.status_code == 200, r.text
    assert (report_path / f"{poll['id']}.pdf").read_bytes()[:4] == b"%PDF"

    page = pdf_archive.open(stream=r.content, filetype="pdf")[0]
    text = "".join(page.get_text().split())
    # 两个域外账号都印上了姓名（一个带图、一个只有手写横线）
    assert f"监票人：{name}" in text
    assert f"计票人：{name2}" in text

    # 图与姓名同一行：两块的垂直区间有重叠，且都落在页面右半边
    blocks = page.get_text("dict")["blocks"]
    images = [bl for bl in blocks if bl["type"] == 1]
    names = [
        bl for bl in blocks
        if bl["type"] == 0 and name in "".join(
            span["text"] for line in bl["lines"] for span in line["spans"]
        )
    ]
    assert images and names
    img_box, name_box = images[0]["bbox"], names[0]["bbox"]
    assert min(img_box[3], name_box[3]) - max(img_box[1], name_box[1]) > 0, "图与姓名不在同一行"
    assert img_box[0] > page.rect.width / 2, "落款没有靠右"

    # 选了没签字的域外账号也要在日志里说明「未上传签字」
    detail = b.rows(
        "SELECT detail FROM operation_logs WHERE action = '生成计票报告' ORDER BY id DESC LIMIT 1"
    )[0][0]
    assert f"监票人 {name}（印签字）" in detail
    assert f"计票人 {name2}（未上传签字）" in detail


def test_percent_rounds_half_up(b):
    """同意率正好 .5 个百分点时要四舍五入向上

    8 个有权表决的人、1 张同意票 = 12.5%：显示 13，不是 Python round() 的 12
    （问卷那边前端是 Math.round，两处口径得一致）。
    """
    for no in ("2024000007", "2024000008"):
        r = b.client.post("/api/students", json={
            "student_no": no,
            "name": f"学生{no[-2:]}",
            "id_card": f"11010120050101{no[-4:]}",
        })
        assert r.status_code < 300, r.text
    now = datetime.now()
    r = b.client.post("/api/polls", json={
        "title": "取整",
        "anonymous": False,
        "mode": "ballot",
        "start_at": (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        "end_at": (now + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        "targets": [ADMIN] + [no for no, _ps in PEOPLE] + ["2024000007", "2024000008"],
        "ballot": {
            "org_name": "测试单位", "ballot_title": "取整选票", "subtitle": "",
            "instructions": "1.应选 1 名。", "max_winners": 1, "columns_per_row": 4,
            "candidates": [{"name": "甲"}, {"name": "乙"}],
        },
    })
    assert r.status_code == 200, r.text
    poll = r.json()
    ids = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": ids["甲"], "mark": "agree"},
        {"candidate_id": ids["乙"], "mark": "disagree"},
    ]).status_code == 200
    voter.close()

    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200
    assert b.client.post(f"/api/polls/{poll['id']}/publish-results").status_code == 200
    stats = b.client.get(f"/api/polls/{poll['id']}/ballot-result").json()
    assert stats["target_count"] == 8
    rows = {row["name"]: row for row in stats["candidates"]}
    assert rows["甲"]["agree"] == 1 and rows["甲"]["percent"] == 13


def test_deleted_candidate_marks_do_not_become_writeins(b):
    """候选人被删掉（手改库）后，他那些旧符号不能被当成「另选他人」记一票"""
    poll = _create(b)
    ids = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[2][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": ids["候选人甲"], "mark": "agree"},
        {"candidate_id": ids["候选人乙"], "mark": "disagree"},
    ]).status_code == 200
    voter.close()
    b.run("delete from poll_ballot_candidates where id = ?", ids["候选人甲"])

    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200
    assert b.client.post(f"/api/polls/{poll['id']}/publish-results").status_code == 200
    stats = b.client.get(f"/api/polls/{poll['id']}/ballot-result").json()
    assert stats["writeins"] == []
    assert "候选人甲" not in [row["name"] for row in stats["candidates"]]


def test_named_ballot_can_be_viewed_but_anonymous_cannot(b):
    named = _create(b, anonymous=False)
    candidates = {c["name"]: c["id"] for c in named["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, named["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    detail = voter.get(f"/api/polls/{named['id']}").json()
    assert detail["my_ballot"]["marks"][0]["candidate_name"] == "候选人甲"
    rows = b.client.get(f"/api/polls/{named['id']}/ballots").json()["rows"]
    voted = next(row for row in rows if row["voted"])
    assert voted["ballot"]["student_no"] == PEOPLE[0][0]
    voter.close()

    anonymous = _create(b, anonymous=True)
    ac = {c["name"]: c["id"] for c in anonymous["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[1][0])
    assert _submit(voter, anonymous["id"], [
        {"candidate_id": ac["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    detail = voter.get(f"/api/polls/{anonymous['id']}").json()
    assert detail["my_ballot"] is None
    rows = b.client.get(f"/api/polls/{anonymous['id']}/ballots").json()["rows"]
    voted = next(row for row in rows if row["voted"])
    assert voted["ballot"] is None
    voter.close()


def test_ballot_pdf_zip_named_and_anonymous(b):
    poll = _create(b, anonymous=False)
    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    voter.close()
    r = b.client.get(f"/api/polls/{poll['id']}/ballots/pdf")
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        names = zf.namelist()
        assert names == [f"{PEOPLE[0][0]}_学生02_选票.pdf"]
        pdf = zf.read(names[0])
        assert pdf.startswith(b"%PDF")
        from app import pdf_archive
        doc = pdf_archive.open(stream=pdf, filetype="pdf")
        # 一张票 = 一页封面 + 一页票面；封面不占页数，所以票面是「第1页，共1页」
        assert doc.page_count == 2, "选票 PDF 应该是封面加票面两页"
        cover = doc[0].get_text()
        assert "测试党支部委员会委员选票" in cover, "封面要印票名"
        assert "导出自" not in cover, "封面不写页脚"
        page = doc[1]
        text = page.get_text()
        assert "测试党支部委员会委员选票" in text
        assert "候选人甲" in text
        assert "○" in text
        assert page.rect.width > page.rect.height, "选票 PDF 应为横版"
        end = datetime.fromisoformat(poll["end_at"])
        assert f"{end.year}年{end.month}月{end.day}日" in text
        from app.config import settings as _settings
        site = _settings.site_name.strip() or _settings.app_name
        assert f"导出自“{site}”" in text
        assert "导出自投票" not in text, "页脚只写站点大标题，不再写投票名"
        assert "第1张/共1张" in text
        assert "第1页，共1页" in text, "票面页脚要有页码，封面不计入页数"
        # 名字压在横线上，取文本时「投票人姓名：」与名字可能被表格分到两个
        # 格子里，所以先去掉所有空白（含换行）再比
        flat = re.sub(r"\s+", "", text)
        assert "投票人姓名：学生02" in flat
        assert _has_underline_below(page, "学生02"), "记名票的姓名下面要有一条横线"
        # 封面左下角那枚戳：说清这张票算进了统计、是第几张、什么时候计的票
        cover_flat = cover.replace("　", "").replace(" ", "")
        assert "本张选票数据已计入统计" in cover_flat
        assert "本张选票为第1张，共收到1张" in cover_flat
        assert "计票时间：" in cover_flat
        assert "经核验本张为有效票" in cover_flat
        from app.services.pdf_watermark_service import (
            TOKEN_SOURCE_POLL_BALLOT, extract_watermark, parse_watermark_token,
        )
        token = extract_watermark(pdf)
        parsed = parse_watermark_token(token or "")
        assert parsed and parsed["source"] == TOKEN_SOURCE_POLL_BALLOT
        assert parsed["user_no"] == ADMIN

    anonymous = _create(b, anonymous=True)
    ac = {c["name"]: c["id"] for c in anonymous["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[1][0])
    assert _submit(voter, anonymous["id"], [
        {"candidate_id": ac["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    voter.close()
    r = b.client.get(f"/api/polls/{anonymous['id']}/ballots/pdf")
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        assert zf.namelist() == ["选票_0001.pdf"]
        from app import pdf_archive
        anonymous_doc = pdf_archive.open(stream=zf.read("选票_0001.pdf"), filetype="pdf")
        anonymous_text = anonymous_doc[1].get_text()  # 第 1 页是封面
        assert "投票人姓名" not in anonymous_text
        assert "第1页，共1页" in anonymous_text


def test_ballot_blank_pdf_download(b):
    """空白票：不带「导出自…第x张/共y张」那行，但页码、水印、访问日志照旧

    空白票是拿去现场印、现场发的，不是某一摞导出成品里的一张 —— 印上
    「第x张/共y张」反倒让人以为是投过的票。
    """
    poll = _create(b)
    # 一张票都没投也能下：会前印空白票是最常见的用法
    blank_url = f"/api/polls/{poll['id']}/ballots/blank.pdf"
    preview = b.client.get(blank_url)
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-disposition"].startswith("inline")
    r = b.client.get(blank_url, params={"download": 1})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.headers["content-disposition"].startswith("attachment")

    from app import pdf_archive
    doc = pdf_archive.open(stream=r.content, filetype="pdf")
    assert doc.page_count == 2, "空白票也是封面加票面两页"
    page = doc[1].get_text()
    assert "测试党支部委员会委员选票" in page
    assert "候选人甲" in page
    # 记名场次的空白票留名字位：拿去现场手填的，不印名字、只印横线
    assert "投票人姓名：" in page.replace("　", "").replace(" ", "")
    assert "投票人姓名：学生" not in page
    assert "导出自" not in page, "空白票去掉导出信息那行"
    assert "导出时间" not in page
    assert "张/共" not in page, "空白票不带「第x张/共y张」"
    assert "第1页，共1页" in page, "页码照旧"
    # 那枚「已计入统计」的戳只盖在已投的票上，空白票光板一张
    assert "本张选票数据已计入统计" not in doc[0].get_text().replace(" ", "")

    from app.services.pdf_watermark_service import (
        TOKEN_SOURCE_POLL_BALLOT, extract_watermark, parse_watermark_token,
    )
    parsed = parse_watermark_token(extract_watermark(r.content) or "")
    assert parsed and parsed["source"] == TOKEN_SOURCE_POLL_BALLOT
    assert parsed["user_no"] == ADMIN

    # 一样记文件访问日志：预览记查看、下载记下载；靠标题里的「空白选票」区分
    rows = b.rows(
        "SELECT source, file_title, action FROM file_access_logs WHERE file_id = ?", poll["id"],
    )
    assert ("poll_ballot", "支部委员选举_空白选票.pdf", "view") in rows
    assert ("poll_ballot", "支部委员选举_空白选票.pdf", "download") in rows

    # 不记名场次的空白票连名字位都不印：印了就是要求署名
    anonymous = _create(b, anonymous=True)
    blank = b.client.get(f"/api/polls/{anonymous['id']}/ballots/blank.pdf").content
    assert "投票人姓名" not in pdf_archive.open(stream=blank, filetype="pdf")[1].get_text()

    # 非选举模式的投票没有空白票
    now = datetime.now()
    plain = b.client.post("/api/polls", json={
        "title": "普通投票",
        "mode": "questionnaire",
        "start_at": (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        "end_at": (now + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        "targets": [ADMIN],
        "questions": [{"title": "选一个", "options": ["A", "B"]}],
    })
    assert plain.status_code == 200, plain.text
    r = b.client.get(f"/api/polls/{plain.json()['id']}/ballots/blank.pdf")
    assert r.status_code == 400


def test_check_code_roundtrip():
    """码是记录的坐标：场次号 + 记录号 + 校验位，往返一致，抄错一位就查不出来"""
    from datetime import datetime

    from app.services.ballot_pdf_service import (
        check_code_matches,
        parse_check_code,
        poll_check_code,
    )

    created = datetime(2026, 3, 1, 9, 30)
    for kind, poll_id, record_id in (
        ("ballot", 1, 1), ("ballot", 1234, 98765), ("tally", 1234, 0),
    ):
        code = poll_check_code(kind, poll_id, record_id, created)
        assert len(code) == 14 and code.count("-") == 2, f"应形如 XXXX-XXXX-XXXX：{code}"
        parsed = parse_check_code(code)
        assert parsed[:3] == (kind, poll_id, record_id)
        assert check_code_matches(parsed, created) is True
        # 同一批号、差一分钟的另一个场次：校验位立刻对不上，这正是要防的
        assert check_code_matches(parsed, datetime(2026, 3, 1, 9, 31)) is False
        # 小写、空格、少连字符都认得出
        assert parse_check_code(code.lower().replace("-", " ")) == parsed

    code = poll_check_code("ballot", 7, 123, created)
    for i, char in enumerate(code):
        if char == "-":
            continue
        # 抄错一位：形状可能还在，但校验位过不了 —— 绝不查到另一张票
        wrong = code[:i] + ("A" if char != "A" else "B") + code[i + 1:]
        parsed = parse_check_code(wrong)
        assert parsed is None or not check_code_matches(parsed, created), wrong
    # 选票的码换个种类位当报告查，校验位对不上
    swapped = parse_check_code("T" + code[1:])
    assert swapped is None or not check_code_matches(swapped, created)
    assert parse_check_code("") is None
    assert parse_check_code("B12345") is None


def _flat_text(pdf: bytes) -> str:
    from app import pdf_archive

    return "".join(
        "".join(page.get_text().split())
        for page in pdf_archive.open(stream=pdf, filetype="pdf")
    )


def test_check_code_rejects_recycled_ids(b):
    """删掉一场再建一场：场次号和票号都会被 SQLite 重新发出去，旧纸的码不能对上新票"""
    poll = _create(b, anonymous=False)
    # 先把发起时刻挪到一天前再导票：重建的场次在同一分钟内创建，
    # 只有把旧场次的时刻拉开，才能确认「差一分钟就认不出」真的生效
    b.run(
        "update polls set created_at = datetime(created_at, '-1 day') where id = ?",
        poll["id"],
    )
    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    voter.close()

    r = b.client.get(f"/api/polls/{poll['id']}/ballots/pdf")
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        old_pdf = zf.read(zf.namelist()[0])
    old_code = re.search(
        r"校验码：([0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4})", _flat_text(old_pdf),
    ).group(1)
    assert b.client.delete(f"/api/polls/{poll['id']}").status_code == 200

    again = _create(b, anonymous=False)
    assert again["id"] == poll["id"], "SQLite 会把删掉的场次号重新发出去，这正是要防的"
    ac = {c["name"]: c["id"] for c in again["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[1][0])
    assert _submit(voter, again["id"], [
        {"candidate_id": ac["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    voter.close()
    assert b.rows("select count(*) from poll_ballot_submissions")[0][0] == 1

    # 号指得到东西、形状也合法，但校验位对不上 —— 不给票面，也不解释是哪一种错。
    # 注意这里**不是**「本场选举已被删除」：那句话说在「号在库里根本查不到」时，
    # 而这里号还在（被新场次用掉了），只是码不对
    r = b.client.get("/api/admin/code-lookup", params={"code": old_code})
    assert r.status_code == 404, r.json()
    assert r.json()["detail"] == "校验码无效", r.json()["detail"]
    assert b.client.get(
        "/api/admin/code-lookup/pdf", params={"code": old_code},
    ).status_code == 404


def test_code_lookup_endpoint(b, tmp_path):
    """输码查记录：纸质件对着屏幕核，选票重排、报告取存档"""
    from app.services.ballot_pdf_service import parse_check_code, poll_check_code

    poll = _create(b, anonymous=False)
    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
        {"candidate_id": candidates["候选人乙"], "mark": "disagree"},
    ]).status_code == 200
    voter.close()

    r = b.client.get(f"/api/polls/{poll['id']}/ballots/pdf")
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        pdf = zf.read(zf.namelist()[0])

    from app import pdf_archive
    flat = "".join("".join(p.get_text().split()) for p in pdf_archive.open(stream=pdf, filetype="pdf"))
    code = re.search(r"校验码：([0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4})", flat).group(1)
    kind, poll_id, record_id, _digest = parse_check_code(code)
    assert kind == "ballot" and poll_id == poll["id"]

    body = b.client.get("/api/admin/code-lookup", params={"code": code}).json()
    assert body["kind"] == "ballot"
    # 界面上的名字由后端给：前端不按 kind 写死，以后加新材料只改这里
    assert body["label"] == "选票"
    assert body["pdf_label"] == "票面"
    assert body["title"] == poll["title"]
    assert body["index"] == 1 and body["total"] == 1
    assert body["owner"]["name"].startswith("学生"), "记名票要显示是谁投的"
    marks = {row["name"]: row["mark"] for row in body["marks"]}
    assert marks["候选人甲"] == "agree" and marks["候选人乙"] == "disagree"
    assert marks["候选人丙"] == "abstain", body["marks"]

    # 「应有的样子」：勾选和章上四数跟原件一致，但不印导出人那行
    r = b.client.get("/api/admin/code-lookup/pdf", params={"code": code})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    copy_flat = "".join(
        "".join(p.get_text().split()) for p in pdf_archive.open(stream=r.content, filetype="pdf")
    )
    assert "候选人甲" in copy_flat and "○" in copy_flat and "×" in copy_flat
    assert f"校验码：{code}" in copy_flat
    assert "导出自" not in copy_flat, "副本不印当时导出人的信息"
    assert "本张选票为第1张，共收到1张" in copy_flat

    # 抄错一位：直接报错，绝不拿另一张票糊弄
    wrong = code[:-1] + ("A" if code[-1] != "A" else "B")
    assert b.client.get("/api/admin/code-lookup", params={"code": wrong}).status_code == 404
    assert b.client.get("/api/admin/code-lookup/pdf", params={"code": wrong}).status_code == 404
    # 码对但库里没这条记录
    assert b.client.get(
        "/api/admin/code-lookup", params={"code": "B0000000-XX"},
    ).status_code == 400

    # 不记名场次：码能查票面，但不给「谁投的」
    anonymous = _create(b, anonymous=True)
    ac = {c["name"]: c["id"] for c in anonymous["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[1][0])
    assert _submit(voter, anonymous["id"], [
        {"candidate_id": ac["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    voter.close()
    r = b.client.get(f"/api/polls/{anonymous['id']}/ballots/pdf")
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        anon_pdf = zf.read(zf.namelist()[0])
    anon_code = re.search(
        r"校验码：([0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4})",
        "".join("".join(p.get_text().split()) for p in pdf_archive.open(stream=anon_pdf, filetype="pdf")),
    ).group(1)
    body = b.client.get("/api/admin/code-lookup", params={"code": anon_code}).json()
    assert body["anonymous"] is True and body["owner"] is None

    # 选举被删掉：票、报告存档一起硬删，码只回「本场选举已被删除」——
    # 这一种要说清楚，它不是「抄错了」，而是纸的出处已经没了
    doomed = _create(b, anonymous=False)
    dc = {c["name"]: c["id"] for c in doomed["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, doomed["id"], [
        {"candidate_id": dc["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    voter.close()
    r = b.client.get(f"/api/polls/{doomed['id']}/ballots/pdf")
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        doomed_pdf = zf.read(zf.namelist()[0])
    doomed_code = re.search(
        r"校验码：([0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4})",
        "".join(
            "".join(p.get_text().split())
            for p in pdf_archive.open(stream=doomed_pdf, filetype="pdf")
        ),
    ).group(1)
    assert b.client.delete(f"/api/polls/{doomed['id']}").status_code == 200

    r = b.client.get("/api/admin/code-lookup", params={"code": doomed_code})
    assert r.status_code == 404, "场次没了就不该给出任何票面"
    assert r.json()["detail"] == "本场选举已被删除", r.json()["detail"]
    assert b.client.get(
        "/api/admin/code-lookup/pdf", params={"code": doomed_code},
    ).status_code == 404
    # 报告码同一个场次：同样是「本场选举已被删除」
    r = b.client.get(
        "/api/admin/code-lookup",
        params={"code": poll_check_code("tally", 9001, 0, None)},
    )
    assert r.status_code == 404 and r.json()["detail"] == "本场选举已被删除"

    # 普通学生没有这个口子
    voter = _client(b, PEOPLE[0][0])
    assert voter.get("/api/admin/code-lookup", params={"code": code}).status_code == 403
    voter.close()


def test_tally_signer_shows_name_not_student_no(b):
    """签署人是姓名：老数据把学号写进了 tally_report_by，读的时候得换回人名

    生成时写的是 display_name，本该就是姓名；但早年的／手工插的数据会落成学号，
    核验框里「由 12345678 签署」这种句子读着就不对。换的过程只认「拿这串去
    学号列上查得到姓名」的，姓名本身查不到、原样返回。
    """
    poll = _create(b, anonymous=False)
    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
    ]).status_code == 200
    voter.close()
    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200
    r = b.client.post(
        f"/api/polls/{poll['id']}/ballot-report",
        json={"attendees_expected": 6, "attendees_present": 5},
    )
    assert r.status_code == 200, r.text
    code = re.search(
        r"校验码：([0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4})", _flat_text(r.content),
    ).group(1)

    name = b.rows("select name from students where student_no = ?", ADMIN)[0][0]
    assert name and name != ADMIN, "装置里管理员该是有名字的学生"
    # 直接改库造出「当年写成了学号」的那一行
    b.run("update polls set tally_report_by = ? where id = ?", ADMIN, poll["id"])

    body = b.client.get("/api/admin/code-lookup", params={"code": code}).json()
    assert body["generated_by"] == name, body["generated_by"]

    # 结果页上同一个字段也是人名，两处口径不能分叉
    page = b.client.get(f"/api/polls/{poll['id']}/ballot-result").json()
    assert page["report_generated_by"] == name


def test_ballot_pdf_stamp_says_invalid():
    """无效票的戳写「无效票」；张数、计票日期都跟这张票自己对得上"""
    from types import SimpleNamespace

    from app import pdf_archive

    from app.services.ballot_pdf_service import generate_ballot_pdf

    config = SimpleNamespace(
        org_name="测试单位机关委员会", ballot_title="测试选票",
        subtitle="", instructions="",
    )
    poll = SimpleNamespace(
        id=1, title="某场选举", anonymous=False, end_at=datetime(2026, 12, 5),
        created_at=datetime(2026, 3, 1, 9, 30),
    )
    candidates = [SimpleNamespace(id=1, name="候选人甲")]
    submission = SimpleNamespace(
        id=1, student_no="2024000001", student_name="学生02", is_valid=False,
        submitted_at=datetime(2026, 11, 29, 10, 0),
        _ballot_marks=[],
    )
    pdf = generate_ballot_pdf(
        poll, config, candidates, submission,
        # 导出时刻故意放到半个月后：戳上仍应是这张票的提交日，
        # 否则拿旧纸核「按码重排」的副本，日期先对不上
        exported_at=datetime(2026, 12, 15, 14, 30), index=3, total=9,
    )
    cover = pdf_archive.open(stream=pdf, filetype="pdf")[0].get_text()
    flat = cover.replace("　", "").replace(" ", "")
    assert "本张选票为第3张，共收到9张" in flat
    assert "计票时间：2026年11月29日" in flat
    assert "经核验本张为无效票" in flat
    assert "有效票" not in flat.replace("无效票", ""), "无效票别两头都写"


def test_ballot_pdf_cover_long_heading_wraps_at_word():
    """长机构名、长票名压不进半页时折两行，断点落在词尾，不把词劈开

    以前让 reportlab 按宽度切到哪算哪：21 字票名断成「…学生代表大 /
    会代表选举选票」，「代表大会」被劈成两半。现在对半分并在前后几个字
    里挑词尾，「…理学院 / 学生代表大会代表选举选票」。
    """
    from types import SimpleNamespace

    from app import pdf_archive

    from app.services.ballot_pdf_service import generate_ballot_pdf

    config = SimpleNamespace(
        org_name="中共北方工业大学理学院委员会第一次党员代表大会筹备工作领导小组",
        ballot_title="北方工业大学理学院学生代表大会代表选举选票",
        subtitle="", instructions="",
    )
    poll = SimpleNamespace(
        id=1, title="选票", anonymous=False, end_at=datetime(2026, 12, 5),
        created_at=datetime(2026, 3, 1, 9, 30),
    )
    cands = [SimpleNamespace(id=i, name=f"候选{i}") for i in range(1, 4)]
    pdf = generate_ballot_pdf(
        poll, config, cands, None, exported_at=datetime(2026, 11, 29, 14, 30),
    )
    cover = pdf_archive.open(stream=pdf, filetype="pdf")[0]
    rows = []
    for block in cover.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            txt = "".join(span["text"] for span in line["spans"]).strip()
            if txt:
                rows.append(txt)
    assert "中共北方工业大学理学院委员会" in rows, f"机构名断在了词中间：{rows}"
    assert "第一次党员代表大会筹备工作领导小组" in rows, f"机构名第二行不对：{rows}"
    assert "北方工业大学理学院" in rows, f"票名断在了词中间：{rows}"
    assert "学生代表大会代表选举选票" in rows, f"票名第二行不对：{rows}"


def test_ballot_pdf_rows_split_evenly_and_fill_width():
    """每行最多 6 人；不满一行时也铺满页宽、等宽居中，不挤在左边留空列"""
    from app.models import PollBallotCandidate
    from app.services.ballot_pdf_service import (
        MAX_COLUMNS_PER_BLOCK,
        _ballot_tables,
        _block_sizes,
        _styles,
    )

    assert MAX_COLUMNS_PER_BLOCK == 6
    # 6 人以内一行放完；7 人分两块（4+3）而不是 6+1：不会出现一个人独占一行
    assert _block_sizes(5, 6) == [5]
    assert _block_sizes(7, 6) == [4, 3]
    assert all(size <= 6 for size in _block_sizes(40, 6))

    candidates = [PollBallotCandidate(id=i, name=f"人{i}") for i in range(1, 8)]
    tables = _ballot_tables(candidates, {}, [], _styles(), 700)
    assert [round(sum(table._argW)) for table in tables] == [700, 700]
    assert [table.hAlign for table in tables] == ["CENTER", "CENTER"]


def test_ballot_pdf_six_per_row_and_breaks_pages(b):
    """一行最多 6 名候选人：40 人拆成 7 张表；一张纸放不下时换页"""
    names = [f"候选人{index:02d}" for index in range(1, 41)]
    now = datetime.now()
    r = b.client.post("/api/polls", json={
        "title": "四十人选举",
        "anonymous": False,
        "mode": "ballot",
        "start_at": (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        "end_at": (now + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        "targets": [ADMIN] + [no for no, _ps in PEOPLE],
        "ballot": {
            "ballot_title": "四十人选举选票",
            "max_winners": 1,
            "candidates": [{"name": name} for name in names],
        },
    })
    assert r.status_code == 200, r.text
    poll = r.json()
    assert len(poll["ballot"]["candidates"]) == 40

    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": poll["ballot"]["candidates"][0]["id"], "mark": "agree"},
    ]).status_code == 200
    voter.close()

    r = b.client.get(f"/api/polls/{poll['id']}/ballots/pdf")
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        from app import pdf_archive
        doc = pdf_archive.open(stream=zf.read(zf.namelist()[0]), filetype="pdf")
        assert doc.page_count >= 3, "40 名候选人加封面，至少三页"
        text = "".join(page.get_text() for page in doc)
        # 7 张表共 7 个「另选他人」行标签，说明每行不超过 6 人
        assert text.count("另选他人") == 7
        for name in names:
            assert name in text
        # 第 1 页是封面、第 2 页是票面第一页，从票面第二页起顶部补「票名 + 续表」
        for i, page in enumerate(doc):
            lines = [line.strip() for line in page.get_text().splitlines() if line.strip()]
            if i >= 2:
                assert "四十人选举选票" in lines, f"第{i + 1}页页眉没写票名"
                assert "续表" in lines, f"第{i + 1}页页眉没标续表"
            else:
                assert "续表" not in lines, f"第{i + 1}页不该有续表"


def test_tally_report_attendance_options(b):
    """关联签到：只列已结算的考勤，且「到」的人少于已收回选票的场次不给选"""
    poll = _create(b)
    candidates = {c["name"]: c["id"] for c in poll["ballot"]["candidates"]}
    voter = _client(b, PEOPLE[0][0])
    assert _submit(voter, poll["id"], [
        {"candidate_id": candidates["候选人甲"], "mark": "agree"},
        {"candidate_id": candidates["候选人乙"], "mark": "agree"},
        {"candidate_id": candidates["候选人丙"], "mark": "disagree"},
    ]).status_code == 200
    voter.close()
    assert b.client.post(f"/api/polls/{poll['id']}/close").status_code == 200

    other = PEOPLE[1][0]

    def roll_call(remark, present_no):
        rows = [
            {"student_no": no, "name": name, "status": "present" if no in present_no else "absent"}
            for no, name in ((ADMIN, "管理员"), (other, "乙"))
        ]
        r = b.client.post("/api/attendance", json={
            "scope": "全班", "remark": remark, "records": rows,
        })
        assert r.status_code < 300, r.text
        return r.json()["id"]

    # 收回 1 张票：到 2 人的那场可选，一个都没到的不能选
    good = roll_call("支部大会点名", [ADMIN, other])
    bad = roll_call("全员未到", [])

    r = b.client.get(f"/api/polls/{poll['id']}/tally-attendances")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total_submissions"] == 1
    rows = {row["record_id"]: row for row in data["items"]}

    assert rows[good]["usable"] is True
    assert (rows[good]["expected"], rows[good]["present"]) == (2, 2)
    assert rows[good]["title"] == "支部大会点名"
    assert rows[good]["kind"] == "rollcall"

    assert rows[bad]["usable"] is False
    assert rows[bad]["present"] == 0
    assert "少于已收回的 1 张选票" in rows[bad]["reason"]

    # 对这场投票没有管理权的人读不到候选场次（越权一律 404）
    outsider = _client(b, other)
    assert outsider.get(f"/api/polls/{poll['id']}/tally-attendances").status_code == 404
    outsider.close()


def test_check_code_is_bound_to_this_instance(monkeypatch):
    """校验位里掺了实例码：另一台机器算出来的码，在本实例必然对不上

    不掺的话校验位只有 2 个字符 = 10 bit，跨实例有 1/1024 的概率「恰好」通过，
    然后指到本机同号记录上 —— 认错人比查不到更糟。
    """
    from datetime import datetime

    from app.services import ballot_pdf_service as svc

    created = datetime(2026, 11, 25, 9, 0)
    mine = svc.poll_check_code("ballot", 6, 1, created)
    assert svc.check_code_matches(svc.parse_check_code(mine), created)

    real = svc.watermark_identity
    monkeypatch.setattr(svc, "watermark_identity", lambda: ("deadbeef", real()[1]))
    other = svc.poll_check_code("ballot", 6, 1, created)
    monkeypatch.undo()

    # 前九位是明文坐标（种类+场次+记录），两台本来就一样；区别只在最后两位
    assert other[:9] == mine[:9]
    assert other[-2:] != mine[-2:], "校验位没带实例码"
    assert svc.check_code_matches(svc.parse_check_code(other), created) is False
