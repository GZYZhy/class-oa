"""个人信息表 PDF 的版式契约：两页分工、页码页脚、考勤/办件/成绩都在

    cd backend && python -m pytest tests/test_student_pdf.py -q

盯三件事，都是「看上去像不像一份正式材料」里最容易静默坏掉的部分：

1. **两页分工**：第一页是登记信息（含备注），第二页起才是考勤、办件、成绩。
   以前全挤在一页里，表格被硬折行，考勤表的头几行吊在第一页底下；
2. **页码页脚每一页都有**，且说的是「第x页，共y页」—— 总页数只有排完才知道，
   这块是 canvas 层回填的，改版式时最容易掉；
3. **三类记录确实进了 PDF**，没有记录时写「暂无」而不是整栏消失。

用例不起后端：generate_student_pdf 只读假对象、不碰库（版式与取数分开的用意就在这儿），
所以这里也不必为排版去造一套库。取数那侧另有 tests/test_student_pdf_data.py。
"""
from datetime import date, datetime
from types import SimpleNamespace

from app import pdf_archive

from app.services.export_service import generate_student_pdf, generate_individual_pdfs


def _student(**kw):
    """一个填满了的学生；要测「空表」就传同名字段覆盖成空"""
    data = dict(
        student_no="20260000001", name="张三", gender="男", birth_date=None,
        ethnicity="汉族", political_status="共青团员", hometown="示例市示例区",
        id_card="110101200601011234", major="示例专业", class_name="示例班级",
        phone="13800138000", qq="123456789", email="zhangsan@example.com",
        family_phone="13900139000", family_address="示例市示例区示例路1号",
        postal_code="250000", exam_no="261101010001", exam_category="普通高中毕业生",
        subject_type="物理类", exam_type="普通高考", admission_batch="本科批",
        gaokao_score=612, high_school="示例第一中学", registration_status="已报到",
        registration_time=datetime(2026, 9, 1, 8, 30), school_status="正常",
        dormitory="6号楼", bed="3床", class_position="学习委员", league_position="",
        is_poor="否", remark="**走读生**", remark_attachments="",
        gaokao_photo=None, on_site_photo=None, id_photo=None,
    )
    data.update(kw)
    return SimpleNamespace(**data)


def _attendance(n=3):
    """考勤明细（形状照着 api.attendance 的 MyAttendanceItem 来）"""
    return [
        SimpleNamespace(
            occurred_at=datetime(2026, 12, 8 - i, 7, 50),
            category="点名", title="点名", status_label="到", status="present",
        )
        for i in range(n)
    ]


def _docket(**kw):
    data = dict(
        type="请假", title="病假（2026-11-20 至 2026-11-22）", status="已通过",
        created_at=datetime(2026, 11, 19, 21, 0),
        reviewed_at=datetime(2026, 11, 20, 9, 0),
    )
    data.update(kw)
    return data


def _grade(test="高等数学期中考", tested_at=date(2026, 11, 20), scores=None):
    """一场测试的成绩（形状照着 grade_service.my_grades 的返回）"""
    return {
        "test_id": 1, "name": test, "tested_at": tested_at, "remark": "",
        "scores": scores if scores is not None else [
            {"subject": "高等数学", "value": "92", "mode": "score", "rank_percent": 12.5},
            {"subject": "体育", "value": "通过", "mode": "pass_fail", "rank_percent": None},
        ],
    }


def _pdf(student=None, attendance=None, dockets=None, grades=None, sections=None,
         tmp=__import__("pathlib").Path("/tmp")):
    blob = generate_student_pdf(
        student or _student(), tmp,
        attendance=attendance if attendance is not None else _attendance(),
        dockets=dockets if dockets is not None else [_docket()],
        grades=grades if grades is not None else [_grade()],
        sections=sections,
        exported_at=datetime(2026, 12, 8, 10, 0),
    )
    return pdf_archive.open(stream=blob, filetype="pdf")


def test_register_page_and_record_page_are_separate_pages():
    """登记信息一页、记录一页：不许把考勤表折在第一页底下"""
    doc = _pdf()
    assert doc.page_count == 2, "一个信息填全的学生正好两页"

    first, second = doc[0].get_text(), doc[1].get_text()
    assert "学生个人信息表" in first
    assert "基本信息" in first and "照片" in first
    # 备注属于「登记信息」，留在第一页
    assert "六、备注" in first

    # 记录页上不再重复登记信息（页顶那行「学号 姓名 + 续页」是页眉，不算）
    assert "一、基本信息" not in second and "五、照片" not in second
    assert "七、考勤记录" in second and "八、办件记录" in second
    assert "九、成绩记录" in second


def test_no_system_name_and_no_signature_block():
    """表头只写表名，不带系统名；表尾也不留签字栏

    这是一张个人材料，不是系统的输出凭证 —— 顶上印个系统名像打印件。
    页脚那行「导出自…」保留（与选票同一套溯源口径），这里只管表头。
    签字栏也不是每个人都要签，需要签的场合另有请假表那套。
    """
    doc = _pdf()
    first = doc[0].get_text()
    assert first.splitlines()[0] == "学生个人信息表", first.splitlines()[:3]
    assert "本人签名" not in first and "本人确认" not in first


def test_every_page_has_page_number_and_footer():
    """页脚与「第x页，共y页」每一页都要有 —— 少一页就是一张没根的纸"""
    doc = _pdf()
    for index in range(doc.page_count):
        text = doc[index].get_text()
        assert f"第{index + 1}页，共{doc.page_count}页" in text, text
        assert "导出自" in text
        assert "导出时间 2026-12-08 10:00" in text


def test_continuation_page_has_a_header():
    """续页顶上要写清「是谁的表」，单看一页也知道接着谁"""
    second = _pdf()[1].get_text()
    assert "20260000001 张三" in second
    assert "续页" in second


def test_attendance_and_dockets_are_in_the_pdf():
    """考勤与办件记录得真印出来，含状态和人话标题"""
    second = _pdf(
        dockets=[_docket(), _docket(type="证明开具", title="在校证明", status="待受理",
                                    created_at=datetime(2026, 12, 1, 9, 30), reviewed_at=None)],
    )[1].get_text()
    assert "共 3 次" in second and "到 3" in second
    assert "病假" in second and "已通过" in second
    assert "在校证明" in second and "待受理" in second


def test_no_record_still_shows_the_section():
    """没有考勤/办件/成绩时写「暂无」，不许整栏消失 —— 消失会让人以为漏印"""
    second = _pdf(attendance=[], dockets=[], grades=[])[1].get_text()
    assert "七、考勤记录" in second
    assert "八、办件记录" in second
    assert "九、成绩记录" in second
    assert "暂无考勤记录" in second
    assert "暂无办件记录" in second
    assert "暂无成绩记录" in second


# ---------- 勾了哪几栏 ----------

def test_only_chosen_sections_are_printed():
    """只勾备注时，考勤/办件/成绩连标题都不出现"""
    doc = _pdf(sections=["remark"])
    text = "".join(page.get_text() for page in doc)
    assert "六、备注" in text
    for absent in ("考勤记录", "办件记录", "成绩记录"):
        assert absent not in text, f"{absent} 没勾，不该印"
    # 记录页整页都不该有 —— 只剩登记页
    assert doc.page_count == 1


def test_section_numbers_stay_continuous():
    """跳过一栏，序号要接着编，不能出现「六、」后面接「八、」"""
    # 只勾考勤 + 成绩：备注跳过，所以是 六、考勤 接 七、成绩
    doc = _pdf(sections=["attendance", "grades"])
    text = "".join(page.get_text() for page in doc)
    assert "六、考勤记录" in text
    assert "七、成绩记录" in text
    assert "备注" not in text
    assert "办件记录" not in text

    # 只勾成绩：它自己就是「六」
    text2 = "".join(p.get_text() for p in _pdf(sections=["grades"]))
    assert "六、成绩记录" in text2


def test_no_sections_means_register_page_only():
    """一栏都没勾：只有登记页，不硬留一张空白的第二页"""
    doc = _pdf(sections=[])
    assert doc.page_count == 1
    text = doc[0].get_text()
    assert "五、照片" in text
    assert "备注" not in text


def test_grades_are_listed_with_rank():
    """成绩一行一科；位次写成「前 12.5%」，通过制/缺考这种算不出的留白"""
    second = _pdf(grades=[_grade(scores=[
        {"subject": "高等数学", "value": "92", "mode": "score", "rank_percent": 12.5},
        {"subject": "大学英语", "value": "85", "mode": "score", "rank_percent": 30.0},
        {"subject": "体育", "value": "通过", "mode": "pass_fail", "rank_percent": None},
        {"subject": "大学物理", "value": "缺考", "mode": "score", "rank_percent": None},
    ])])[1].get_text()

    assert "九、成绩记录（共 1 场）" in second
    assert "高等数学期中考" in second and "2026-11-20" in second
    assert "前 12.5%" in second and "前 30%" in second, "整数百分比不要写成 30.0%"
    assert "通过" in second and "缺考" in second
    # 通过制与缺考都没有位次，那两行后面不该冒出「前」
    assert second.count("前 ") == 2


def test_grade_tests_are_capped_as_whole_tests():
    """超过 20 场只列最近 20 场 —— 按场截，不能把一场测试截成半张"""
    # my_grades 返回的就是「最近在前」，照着这个顺序造
    grades = [
        _grade(test=f"第{i}场", tested_at=date(2026, 1, 1))
        for i in range(24, -1, -1)
    ]
    second = _pdf(grades=grades)[1].get_text()
    assert "共 25 场，只列最近 20 场" in second
    assert "第0场" not in second, "只留最近 20 场，最早的几场不印"
    assert "第24场" in second


def test_empty_student_is_still_one_register_page():
    """字段全空的学生也占两页：登记页 + 记录页，不因为内容少就少印一页"""
    empty = _student(
        ethnicity="", political_status="", hometown="", id_card="", major="",
        class_name="", phone="", qq="", email="", family_phone="", family_address="",
        postal_code="", exam_no="", exam_category="", subject_type="", exam_type="",
        admission_batch="", gaokao_score=None, high_school="", registration_status="",
        registration_time=None, dormitory="", bed="", class_position="",
        league_position="", remark="", remark_attachments="",
    )
    doc = _pdf(student=empty, attendance=[], dockets=[], grades=[])
    assert doc.page_count == 2
    assert "（无照片）" in doc[0].get_text()
    assert "（无）" in doc[0].get_text(), "备注为空也要写明「（无）」，不能留个空栏"


def test_long_remarks_do_not_overflow_the_page():
    """一长段备注只会在表内折行、把表格撑高，不会掉字或超出页面"""
    long_remark = "这是一段很长的备注。" * 60
    doc = _pdf(student=_student(remark=long_remark), attendance=[], dockets=[], grades=[])
    # 去掉所有空白再数：汉字会在句子中间折行，带着换行符数会少算
    text = "".join("".join(page.get_text().split()) for page in doc)
    assert text.count("这是一段很长的备注。") == 60, "长备注一个字都不能掉"
    # 每页的页脚都还在（说明没有内容压到页脚外）
    for index in range(doc.page_count):
        assert f"第{index + 1}页，共{doc.page_count}页" in doc[index].get_text()


def test_very_long_remark_does_not_break_the_export():
    """备注比一整页还长时也要出得来 —— 不能抛 LayoutError 拖垮整批导出

    备注栏是「标题 + 正文」，正文一旦塞进表格的一行，那一行比整页还高就无处可拆，
    reportlab 直接抛 LayoutError，整次导出申请失败。所以正文按段落切成多行。
    （先前的写法是整段一个大格子，这个问题是真的踩到过。）
    """
    # 两万字：远超过一页
    remark = "流水账。" * 5000
    doc = _pdf(student=_student(remark=remark), attendance=[], dockets=[], grades=[])
    text = "".join("".join(page.get_text().split()) for page in doc)
    assert text.count("流水账。") == 5000, "长到十几页也不能掉字"
    assert doc.page_count > 2
    # 备注放不下就整块挪到下一页（KeepTogether），第一页只留登记信息
    assert "六、备注" not in doc[0].get_text()
    assert "六、备注" in doc[1].get_text(), "挪页之后标题照样跟着，不能只剩正文"
    for index in range(doc.page_count):
        assert f"第{index + 1}页，共{doc.page_count}页" in doc[index].get_text()


def test_markdown_headings_are_rendered_larger():
    """`#` 标题要真的变大 —— 不只是加粗

    reportlab 的 `<font size>` 只改字形不改行距，塞在同一段里会把上下行压住，
    所以标题必须换独立的 ParagraphStyle。这条用例比的是**文字块的高度**：
    13pt 的标题行比 9.5pt 的正文行高，用坐标差验证，而不是看有没有「#」字符。
    """
    doc = _pdf(
        student=_student(remark="# 大标题\n\n正文一行。"),
        attendance=[], dockets=[], grades=[],
    )
    sizes = {}
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    text = span["text"].strip()
                    if text in ("大标题", "正文一行。"):
                        sizes[text] = round(span["size"], 1)
    assert sizes.get("大标题", 0) > sizes.get("正文一行。", 99), (
        f"标题该比正文大，实际 {sizes}"
    )
    # 井号本身不该印出来
    assert "#" not in "".join(page.get_text() for page in doc)


def test_markdown_inline_marks_are_not_printed_literally():
    """`**` `*` 反引号都不该出现在纸面上"""
    doc = _pdf(
        student=_student(remark="**粗** *斜* `码`"),
        attendance=[], dockets=[], grades=[],
    )
    text = "".join(page.get_text() for page in doc)
    for mark in ("**", "`"):
        assert mark not in text, f"{mark} 是 Markdown 标记，纸上不该出现"
    assert "粗" in text and "斜" in text and "码" in text


def test_horizontal_rule_is_visible():
    """`---` 分隔线要印成一条看得见的横线，不能凭空消失"""
    doc = _pdf(
        student=_student(remark="上面一段\n\n---\n\n下面一段"),
        attendance=[], dockets=[], grades=[],
    )
    text = "".join(page.get_text() for page in doc)
    assert "─" in text, "分隔线该印成横线字符"


def test_remark_escapes_xml_specials():
    """备注里写 & 或 < 不能让导出失败，也不该被当成标签

    reportlab 的 Paragraph 按 XML 解析，裸的 `&` 会直接抛异常 ——
    一个人备注里写个小于号，整批导出就全废了。
    """
    doc = _pdf(
        student=_student(remark="带宽 A&B，温度 <3 度，<script>x</script>"),
        attendance=[], dockets=[], grades=[],
    )
    text = "".join(page.get_text() for page in doc)
    assert "A&B" in text and "<3" in text
    assert "<script>" in text, "标签要原样当文字印出来，不能被执行或吞掉"


def test_zip_has_one_pdf_per_student():
    """打包导出的文件名与份数不变"""
    import io
    import zipfile

    blob = generate_individual_pdfs([_student(), _student(student_no="20260000002", name="李四")],
                                   __import__("pathlib").Path("/tmp"), "token")
    zf = zipfile.ZipFile(io.BytesIO(blob))
    assert sorted(zf.namelist()) == [
        "20260000001-张三-个人信息表.pdf",
        "20260000002-李四-个人信息表.pdf",
    ]
