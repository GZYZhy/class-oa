from datetime import date
from typing import Optional

from sqlalchemy import String, cast, func, or_
from sqlalchemy.orm import Session

from ..database import month_day_expr
from ..models import DocumentRequest, EvPassRequest, Student
from ..schemas import StudentCreate, StudentUpdate
from .about_service import get_settings as get_about_settings, parse_order as parse_about_order

# 关键词搜索覆盖的字段：学生表里所有承载信息的列，包括备注。
# 只排除 id（自增主键，没有检索意义）和三个照片路径列（存的是文件名，不是学生信息）。
# 以后新增字段想让它可被搜到，加进这两个元组之一即可。
#
# 分成两份是为了班委：字段在详情里被隐藏了，却还能靠搜索命中，
# 等于留了一个反查的后门（搜身份证后六位、家庭电话、分数段都能把人对上号）。
PUBLIC_KEYWORD_SEARCH_COLUMNS = (
    Student.student_no,
    Student.name,
    Student.gender,
    Student.major,
    Student.class_name,
    Student.ethnicity,
    Student.political_status,
    Student.hometown,
    Student.school_status,
    Student.phone,
    Student.dormitory,
    Student.class_position,
    Student.league_position,
    Student.remark,
    # 备注附件：存的是 JSON 串（含原始文件名），LIKE 能命中文件名
    Student.remark_attachments,
)

# 只给管理员搜的敏感字段
SENSITIVE_KEYWORD_SEARCH_COLUMNS = (
    Student.birth_date,
    Student.id_card,
    Student.exam_no,
    Student.exam_category,
    Student.subject_type,
    Student.exam_type,
    Student.admission_batch,
    Student.gaokao_score,
    Student.high_school,
    Student.registration_status,
    Student.registration_time,
    Student.family_phone,
    Student.qq,
    Student.email,
    Student.family_address,
    Student.postal_code,
    Student.bed,
    Student.is_poor,
)

KEYWORD_SEARCH_COLUMNS = PUBLIC_KEYWORD_SEARCH_COLUMNS + SENSITIVE_KEYWORD_SEARCH_COLUMNS

# 这些排序字段本身也是敏感信息：就算字段被隐藏，按分数排序也能把全班排名反推出来
SENSITIVE_SORT_FIELDS = frozenset({"birth_date", "gaokao_score", "registration_time"})


def get_student(db: Session, student_id: int) -> Optional[Student]:
    """根据ID获取学生信息"""
    return db.query(Student).filter(Student.id == student_id).first()


def get_student_by_no(db: Session, student_no: str) -> Optional[Student]:
    """根据学号获取学生信息"""
    return db.query(Student).filter(Student.student_no == student_no).first()


def get_students(
    db: Session,
    skip: int = 0,
    limit: int = 100,
    keyword: Optional[str] = None,
    gender: Optional[str] = None,
    ethnicity: Optional[str] = None,
    political_status: Optional[str] = None,
    hometown: Optional[str] = None,
    dormitory: Optional[str] = None,
    class_position: Optional[str] = None,
    league_position: Optional[str] = None,
    is_poor: Optional[str] = None,
    is_commuting: Optional[str] = None,
    school_status: Optional[str] = None,
    birthday_days: Optional[int] = None,
    sort_by: Optional[str] = None,
    sort_order: str = "asc",
    include_sensitive: bool = True,
) -> tuple[list[Student], int]:
    """
    分页查询学生列表，支持多条件筛选和排序

    include_sensitive=False（班委）时：
    - 关键词只搜公开字段，不能靠搜身份证号、家庭电话、分数把隐藏字段反查出来
    - 敏感排序字段直接忽略，退回默认学号排序
    - 生日、贫困生这类只有管理员能用的筛选由接口层先拦住，这里不重复判
    - **走读不在上面这条限制里**：它是班委可见字段，筛选照常（不进关键词搜索 ——
      存的是「是/否」，搜「是」会把全班带出来，那不是搜索而是筛选）

    返回：(学生列表, 总数)
    """
    query = db.query(Student)

    # 关键词搜索：命中任意一个信息字段即算匹配
    # 统一 cast 成字符串再 LIKE。SQLite 下日期/整数列不加 cast 也能按原文片段搜到
    # （实测 birth_date 搜 "2005-03"、gaokao_score 搜 "62" 都命中），加 cast 是为了
    # 不依赖这种隐式转文本的宽容度 —— 换数据库时类型不匹配会直接报错
    if keyword:
        keyword_pattern = f"%{keyword}%"
        search_columns = (
            KEYWORD_SEARCH_COLUMNS if include_sensitive else PUBLIC_KEYWORD_SEARCH_COLUMNS
        )
        query = query.filter(
            or_(*(cast(col, String).like(keyword_pattern) for col in search_columns))
        )

    # 分类筛选
    if gender:
        query = query.filter(Student.gender == gender)
    if ethnicity:
        query = query.filter(Student.ethnicity == ethnicity)
    if political_status:
        query = query.filter(Student.political_status == political_status)
    if hometown:
        query = query.filter(Student.hometown.like(f"%{hometown}%"))
    if dormitory:
        query = query.filter(Student.dormitory.like(f"%{dormitory}%"))
    if class_position and class_position != "无":
        query = query.filter(Student.class_position != "无")
    elif class_position == "无":
        query = query.filter((Student.class_position == "无") | (Student.class_position.is_(None)))
    if league_position and league_position != "无":
        query = query.filter(Student.league_position != "无")
    elif league_position == "无":
        query = query.filter((Student.league_position == "无") | (Student.league_position.is_(None)))
    if is_poor:
        query = query.filter(Student.is_poor == is_poor)
    # 走读**不受 include_sensitive 限制**：它是班委可见字段，班委筛得了
    if is_commuting:
        query = query.filter(Student.is_commuting == is_commuting)
    if school_status:
        query = query.filter(Student.school_status == school_status)

    # 未来 N 天内过生日（只比较月-日，自动跨年）
    if birthday_days is not None:
        from datetime import timedelta
        today = date.today()
        target_dates = {(today + timedelta(days=i)).strftime("%m-%d") for i in range(birthday_days + 1)}
        # 提取月日与候选集合匹配。取月日的写法两个库不一样，交给 month_day_expr
        # （它是 SQLite 的 strftime / MySQL 的 date_format，结果都是零填充的 "10-03"）
        query = query.filter(month_day_expr(Student.birth_date).in_(target_dates))

    # 总数
    total = query.count()

    # 排序
    if sort_by and not include_sensitive and sort_by in SENSITIVE_SORT_FIELDS:
        sort_by = None
    if sort_by:
        # 允许排序的字段映射，防止注入
        sort_columns = {
            "name": Student.name,
            "student_no": Student.student_no,
            "birth_date": Student.birth_date,
            "gaokao_score": Student.gaokao_score,
            "dormitory": Student.dormitory,
            "registration_time": Student.registration_time,
        }
        col = sort_columns.get(sort_by, Student.student_no)
        if sort_order == "desc":
            query = query.order_by(col.desc())
        else:
            query = query.order_by(col.asc())
    else:
        query = query.order_by(Student.student_no.asc())

    # 分页
    items = query.offset(skip).limit(limit).all()

    return items, total


def get_statistics(db: Session, include_sensitive: bool = True) -> dict:
    """获取各类统计数据

    include_sensitive=False（班委）时不返回贫困生、高考分数、年龄/出生月份、
    考生类别/科类/批次/考试类型、毕业中学这些分布 —— 它们单独看是聚合数字，
    但和名单一对就能把被隐藏的字段推出来。性别、民族、政治面貌、宿舍、职务、
    生源地、在校状态仍照常给，这些本来就在班委可见范围内。
    """
    total = db.query(func.count(Student.id)).scalar()

    # 性别统计
    gender_stats = dict(
        db.query(Student.gender, func.count(Student.id))
        .group_by(Student.gender)
        .all()
    )

    # 民族统计
    ethnicity_stats = dict(
        db.query(Student.ethnicity, func.count(Student.id))
        .group_by(Student.ethnicity)
        .order_by(func.count(Student.id).desc())
        .all()
    )

    # 政治面貌统计
    political_stats = dict(
        db.query(Student.political_status, func.count(Student.id))
        .group_by(Student.political_status)
        .all()
    )

    # 宿舍统计
    dormitory_stats = dict(
        db.query(Student.dormitory, func.count(Student.id))
        .group_by(Student.dormitory)
        .order_by(Student.dormitory.asc())
        .all()
    )

    # 贫困生统计
    poor_stats = dict(
        db.query(Student.is_poor, func.count(Student.id))
        .group_by(Student.is_poor)
        .all()
    )

    # 走读统计。属于班委可见范围，所以放在 data 顶层（不是 include_sensitive 里）——
    # 和在校状态一个待遇：班委排晚间联系、临时集合都要先知道谁不在校
    commuting_stats = dict(
        db.query(Student.is_commuting, func.count(Student.id))
        .group_by(Student.is_commuting)
        .all()
    )

    # 班委统计（非"无"且非空）
    class_committee_count = (
        db.query(func.count(Student.id))
        .filter(Student.class_position.notin_(["无", ""]))
        .filter(Student.class_position.isnot(None))
        .scalar()
    )

    # 团学会统计
    league_count = (
        db.query(func.count(Student.id))
        .filter(Student.league_position.notin_(["无", ""]))
        .filter(Student.league_position.isnot(None))
        .scalar()
    )

    # 高考分数区间统计
    score_ranges = [
        ("600分以上", 600, 999),
        ("550-599分", 550, 599),
        ("500-549分", 500, 549),
        ("450-499分", 450, 499),
        ("450分以下", 0, 449),
    ]
    score_stats = {}
    for label, low, high in score_ranges:
        count = (
            db.query(func.count(Student.id))
            .filter(Student.gaokao_score >= low)
            .filter(Student.gaokao_score <= high)
            .scalar()
        )
        if count:
            score_stats[label] = count

    # 在校状态统计
    status_stats = dict(
        db.query(Student.school_status, func.count(Student.id))
        .group_by(Student.school_status)
        .all()
    )

    # 考生类别统计
    exam_category_stats = dict(
        db.query(Student.exam_category, func.count(Student.id))
        .group_by(Student.exam_category)
        .order_by(func.count(Student.id).desc())
        .all()
    )
    # 过滤掉 None
    exam_category_stats = {k: v for k, v in exam_category_stats.items() if k}

    # 科类统计
    subject_type_stats = dict(
        db.query(Student.subject_type, func.count(Student.id))
        .group_by(Student.subject_type)
        .order_by(func.count(Student.id).desc())
        .all()
    )
    subject_type_stats = {k: v for k, v in subject_type_stats.items() if k}

    # 录取批次统计
    admission_stats = dict(
        db.query(Student.admission_batch, func.count(Student.id))
        .group_by(Student.admission_batch)
        .order_by(func.count(Student.id).desc())
        .all()
    )
    admission_stats = {k: v for k, v in admission_stats.items() if k}

    # 考试类型统计
    exam_type_stats = dict(
        db.query(Student.exam_type, func.count(Student.id))
        .group_by(Student.exam_type)
        .order_by(func.count(Student.id).desc())
        .all()
    )
    exam_type_stats = {k: v for k, v in exam_type_stats.items() if k}

    # 班委职务明细统计
    class_position_stats = dict(
        db.query(Student.class_position, func.count(Student.id))
        .filter(Student.class_position.notin_(["无", ""]))
        .filter(Student.class_position.isnot(None))
        .group_by(Student.class_position)
        .order_by(func.count(Student.id).desc())
        .all()
    )

    # 团学会职务明细统计
    league_position_stats = dict(
        db.query(Student.league_position, func.count(Student.id))
        .filter(Student.league_position.notin_(["无", ""]))
        .filter(Student.league_position.isnot(None))
        .group_by(Student.league_position)
        .order_by(func.count(Student.id).desc())
        .all()
    )

    # 生源地省份统计（取省/直辖市/自治区级别）
    # 从生源地字段提取省份信息
    all_hometowns = [row[0] for row in db.query(Student.hometown).all() if row[0]]
    province_stats = {}
    for ht in all_hometowns:
        # 简单提取：取第一个省/市/区级别的关键字
        province = ht[:2] if len(ht) >= 2 else ht
        if "省" in ht:
            province = ht.split("省")[0] + "省"
        elif "市" in ht and ("北京" in ht or "上海" in ht or "天津" in ht or "重庆" in ht):
            province = ht[:3] if "市" not in ht[:3] else ht[:ht.index("市")+1]
        elif "自治区" in ht:
            # 取到自治区
            idx = ht.find("自治区")
            province = ht[:idx+3]
        else:
            province = ht[:4] if len(ht) >= 4 else ht
        province_stats[province] = province_stats.get(province, 0) + 1

    # 按数量降序排序
    province_stats = dict(sorted(province_stats.items(), key=lambda x: x[1], reverse=True))

    # 年龄统计（根据出生日期计算年龄）
    from datetime import date
    today = date.today()
    age_stats = {}
    for row in db.query(Student.birth_date).all():
        bd = row[0]
        if bd:
            age = today.year - bd.year - ((today.month, today.day) < (bd.month, bd.day))
            age_stats[age] = age_stats.get(age, 0) + 1
    age_stats = dict(sorted(age_stats.items()))

    # 团内比例：只看政治面貌是「共青团员」的人。
    # 认定口径全项目只有这一个（见 scope_service.py 的「全体共青团员」），别再另立标准。
    # 三项的分组方式与上面全班的卡完全一致 —— 尤其是年龄，算法必须照抄，
    # 差一天就会有人在两张卡上差一岁
    league_filter = Student.political_status == "共青团员"
    league_total = db.query(func.count(Student.id)).filter(league_filter).scalar() or 0
    league_gender = dict(
        db.query(Student.gender, func.count(Student.id))
        .filter(league_filter)
        .group_by(Student.gender)
        .all()
    )
    league_ethnicity = dict(
        db.query(Student.ethnicity, func.count(Student.id))
        .filter(league_filter)
        .group_by(Student.ethnicity)
        .order_by(func.count(Student.id).desc())
        .all()
    )
    league_ages: dict[int, int] = {}
    for (bd,) in db.query(Student.birth_date).filter(league_filter).all():
        if bd:
            age = today.year - bd.year - ((today.month, today.day) < (bd.month, bd.day))
            league_ages[age] = league_ages.get(age, 0) + 1
    league_ages = dict(sorted(league_ages.items()))

    # 出生月份统计
    birth_month_stats = {}
    for row in db.query(Student.birth_date).all():
        bd = row[0]
        if bd:
            month = f"{bd.month}月"
            birth_month_stats[month] = birth_month_stats.get(month, 0) + 1
    # 按月份顺序排
    month_order = [f"{i}月" for i in range(1, 13)]
    birth_month_stats = {k: birth_month_stats[k] for k in month_order if k in birth_month_stats}

    # 毕业中学统计
    high_school_stats = dict(
        db.query(Student.high_school, func.count(Student.id))
        .group_by(Student.high_school)
        .order_by(func.count(Student.id).desc())
        .all()
    )
    high_school_stats = {k: v for k, v in high_school_stats.items() if k}

    # 单元统计（宿舍格式为"单元-房间号"，如 3-701 表示三单元）
    unit_name_map = {"2": "二单元", "3": "三单元"}
    building_stats = {}
    for dorm, count in dormitory_stats.items():
        if dorm and '-' in dorm:
            unit_key = dorm.split('-')[0]
            unit_name = unit_name_map.get(unit_key, f"{unit_key}单元")
            building_stats[unit_name] = building_stats.get(unit_name, 0) + count
        elif dorm:
            building_stats[dorm] = building_stats.get(dorm, 0) + count

    # 高考分数统计（平均分、最高分、最低分）
    score_query = db.query(
        func.avg(Student.gaokao_score),
        func.max(Student.gaokao_score),
        func.min(Student.gaokao_score),
    ).filter(Student.gaokao_score.isnot(None)).first()

    score_summary = {
        # 显式转 float：AVG() 在 SQLite 上返回 float，在 MySQL 上返回 Decimal
        # （它对精确类型入参返回 DECIMAL）。现在靠 FastAPI 的 jsonable_encoder
        # 恰好在出参时把 Decimal 转成同样的 float，但「两个库结果一致」不该
        # 压在这层巧合上，就地收敛掉
        "avg": round(float(score_query[0]), 1) if score_query[0] else 0,
        "max": score_query[1] or 0,
        "min": score_query[2] or 0,
    }

    data = {
        "total": total,
        "gender": gender_stats,
        "ethnicity": ethnicity_stats,
        "political_status": political_stats,
        "dormitory": dormitory_stats,
        "class_committee_count": class_committee_count,
        "league_count": league_count,
        "school_status": status_stats,
        "commuting": commuting_stats,
        "class_positions": class_position_stats,
        "league_positions": league_position_stats,
        "provinces": province_stats,
        "buildings": building_stats,
        # 班委任职表的显示顺序（学号数组，管理员在系统管理里排的）。
        # 统计页那张「班委任职表」的弹窗照着它排，和「关于班级」页保持同一次序 ——
        # 两处各排一套的话，同一个人在两个页面的位置会不一样
        "committee_order": parse_about_order(get_about_settings(db).roster_order),
        # 团内比例：性别与民族跟全班那几张卡一样不敏感，年龄按现有口径算敏感，
        # 放在下面的 include_sensitive 里
        "league": {
            "total": league_total,
            "gender": league_gender,
            "ethnicity": league_ethnicity,
        },
    }
    if include_sensitive:
        data.update({
            "poor_student": poor_stats,
            "score_ranges": score_stats,
            "exam_category": exam_category_stats,
            "subject_type": subject_type_stats,
            "admission_batch": admission_stats,
            "exam_type": exam_type_stats,
            "ages": age_stats,
            "birth_months": birth_month_stats,
            "high_schools": high_school_stats,
            "score_summary": score_summary,
        })
        data["league"]["ages"] = league_ages
    return data


def get_filter_options(db: Session) -> dict:
    """获取筛选下拉选项（各字段去重值）"""
    def _distinct_values(column):
        return [
            row[0] for row in db.query(column).distinct().order_by(column.asc()).all()
            if row[0] is not None and row[0] != ""
        ]

    return {
        "genders": _distinct_values(Student.gender),
        "ethnicities": _distinct_values(Student.ethnicity),
        "political_statuses": _distinct_values(Student.political_status),
        "dormitories": _distinct_values(Student.dormitory),
        "classes": _distinct_values(Student.class_name),
        "school_statuses": _distinct_values(Student.school_status),
    }


def create_student(db: Session, student: StudentCreate, commit: bool = True) -> Student:
    """创建学生信息

    commit=False 时只加进 session，事务边界交给调用方 —— 新增学生要连同他的
    登录账号一起提交，不能出现「学生建好了、账号没建上」这种半截状态。
    那种情况下对象还没有主键，调用方 commit 之后再用。
    """
    db_student = Student(**student.model_dump())
    db.add(db_student)
    if commit:
        db.commit()
        db.refresh(db_student)
    return db_student


def update_student(
    db: Session,
    student_id: int,
    student: StudentUpdate,
    allowed_fields: Optional[set[str]] = None,
    commit: bool = True,
) -> Optional[Student]:
    """更新学生信息

    allowed_fields 为 None 表示不限字段（管理员）；给了集合就只改集合里的字段，
    其余字段**静默忽略**（班委只能改备注），不再像以前那样无脑 setattr 全表。

    注意：前端传了白名单外的字段不会报错，只是不生效，调用方想记日志请自行对照白名单。

    commit=False 时只 setattr，事务边界交给调用方 —— 改学生信息要和操作日志
    一起提交：这里先 commit 的话，日志是之后才 add 的，调用方一旦忘了提交，
    日志就随 session 关闭静默丢掉（1.11.7 起它确实丢了几个月）。
    """
    db_student = get_student(db, student_id)
    if not db_student:
        return None
    update_data = student.model_dump(exclude_unset=True)
    if allowed_fields is not None:
        update_data = {k: v for k, v in update_data.items() if k in allowed_fields}
    for key, value in update_data.items():
        setattr(db_student, key, value)
    if commit:
        db.commit()
        db.refresh(db_student)
    return db_student


def delete_student(db: Session, student_id: int, commit: bool = True) -> bool:
    """删除学生信息，连同**依赖学生表**的办件记录

    commit=False 的含义同 create_student：删学生要连同他的登录账号、推送订阅
    一起提交，交给调用方一次做完。

    为什么办件要跟着删：certificate_requests / ev_pass_requests 的 student_id 是
    NOT NULL 外键，而且**没有存姓名学号的快照**（跟请假、反馈那种存快照的历史记录
    不一样）—— 既不能置成 NULL（会撞 NOT NULL 报 IntegrityError，这就是以前删不掉
    学生的原因），留着悬空也没有意义：记录里没有姓名，界面上只会显示成没有主人的
    一行。两条路都走不通，所以跟学生一起走。

    ⚠ 这两张表挂的是学生主键，和按学号存的请假/修改申请写法不同；
    调用方若要清理磁盘文件，请**在调用本函数之前**收集（见 api/students.py）。
    """
    db_student = get_student(db, student_id)
    if not db_student:
        return False
    # 先删子记录再删父记录：外键约束要求这个顺序
    ev_ids = [
        row[0] for row in db.query(EvPassRequest.id)
        .filter(EvPassRequest.student_id == student_id).all()
    ]
    if ev_ids:
        from .material_check_service import delete_material_versions
        delete_material_versions(db, "ev_pass_form", ev_ids)
        delete_material_versions(db, "ev_promise", ev_ids)
    document_ids = [row[0] for row in db.query(DocumentRequest.id).filter(DocumentRequest.student_id == student_id).all()]
    if document_ids:
        from .material_check_service import delete_material_versions, UPLOADED_RESULT_KINDS
        for kind in UPLOADED_RESULT_KINDS:
            delete_material_versions(db, kind, document_ids)
    db.query(DocumentRequest).filter(DocumentRequest.student_id == student_id).delete()
    db.query(EvPassRequest).filter(EvPassRequest.student_id == student_id).delete()
    db.delete(db_student)
    if commit:
        db.commit()
    return True
