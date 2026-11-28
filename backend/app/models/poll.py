"""投票（表决）模型

一次投票 = 一张含多道题的卷子。班委出卷时定题目、选项、参与范围、起止时间，
以及记名还是不记名；范围内的人在截止前整卷作答一次。
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)

from ..database import Base


class Poll(Base):
    """一次投票（一张卷子）

    **状态不落库**：未开始 / 进行中 / 已暂停 / 已结束由 start_at、end_at、
    closed_at、locked_at 几个时刻现算（services/poll_service.poll_status）。存一个
    status 列就要在到点时有人去改它，而本项目没有为投票转的调度线程 —— 算出来的
    状态永远不会过期。

    `closed_at` 是「立即结束」按下的时刻，单独一列而不直接改写 end_at：
    改了就再也看不出这场原本打算什么时候截止。

    `locked_at` 同款，是「暂停」按下的时刻。**暂停不是结束**：它只暂时不收票，
    暂停期间到了截止时间照样自动结束 —— 落地方式就是 poll_status 里 end_at 那条
    判断抢在锁定判断前面，不需要任何定时任务。
    """
    __tablename__ = "polls"

    id = Column(Integer, primary_key=True, index=True)

    title = Column(String(200), nullable=False, comment="标题")
    description = Column(Text, default="", comment="描述")

    # 不记名。库里的作答**照存学号** —— 匿名只在接口层保证（见 api/polls.py），
    # 这一列管的是「接口要不要把谁投了什么返回出去」
    anonymous = Column(
        Boolean, nullable=False, default=False, server_default=text("0"),
        comment="是否不记名",
    )

    # questionnaire = 现有问卷；ballot = 选票。历史数据由迁移补成 questionnaire
    mode = Column(
        String(20), nullable=False, default="questionnaire",
        server_default=text("'questionnaire'"), comment="questionnaire / ballot",
    )

    start_at = Column(DateTime, nullable=False, comment="开始时间")
    end_at = Column(DateTime, nullable=False, comment="截止时间")
    closed_at = Column(DateTime, nullable=True, comment="手动结束的时刻，空=没手动结束")
    # 和 closed_at 一样，存的是「某个动作发生的时刻」而不是状态本身：状态仍由
    # poll_status 现算，解锁就是把它清回 NULL
    locked_at = Column(DateTime, nullable=True, comment="暂停的时刻，空=没暂停")

    creator_no = Column(String(20), index=True, comment="发起人学号")
    # 姓名冗余一份：与 LeaveRequest / AttendanceItem 同一口径，发起人删档后投票还读得懂
    creator_name = Column(String(50), comment="发起人姓名")

    created_at = Column(DateTime, default=datetime.now, comment="发起时间")

    # 开始时提醒：由发起人在出卷时指定。**不再创建即通知** —— 通知统一由
    # services/start_notify_service.py 在 start_at 到达时发一次，改开始时间就跟着新时间走。
    notify_on_start = Column(
        Boolean, nullable=False, default=True, server_default=text("1"),
        comment="到开始时间是否提醒范围内的人",
    )
    # 非空 = 已经开始提醒过了，避免巡检线程重复发。
    # 老投票升级时补成 created_at（它们早就按旧逻辑通知过），不会补发。
    start_notified_at = Column(
        DateTime, nullable=True, comment="开始提醒已发送的时刻，空=还没发",
    )

    # 发起人指定的共同管理人学号（JSON 数组）。管理员始终可管理，不写进这里
    manager_nos = Column(Text, default="", comment="共同管理人学号 JSON 数组")
    # 投满的推送已经发过的时刻，空=还没发
    full_notified_at = Column(DateTime, nullable=True, comment="投满通知已发送的时刻")
    # 结束后结果默认待发布；有管理权的人发布后参与者才看得到
    results_published_at = Column(
        DateTime, nullable=True, comment="结果发布时刻，空=待发布（仅对管理者可见）"
    )

    # 计票报告：**每场只生成一次**，生成后文件固化在 data/tally_reports/{poll_id}.pdf，
    # 之后再点只有「下载」没有「重新生成」。存这两个字段就是那个唯一的判据 ——
    # 报告上有手填的应到/实到和签字，允许重生成就能用同一场投票出两份不一样的报告。
    tally_report_at = Column(
        DateTime, nullable=True, comment="计票报告生成时刻，空=还没生成（每场只能生成一次）"
    )
    tally_report_by = Column(String(50), nullable=True, comment="生成计票报告的人（姓名）")


class PollTarget(Base):
    """谁有权表决（一人一行）

    单开一张表而不是把学号数组塞进 polls 的一列：投票列表要按「我在不在范围内」
    过滤**并分页**，必须能在 SQL 里查（api/polls.py 的列表接口用 IN 子查询）。
    它同时是投票率的分母和催票的名单来源。

    姓名冗余一份是**必须的**，不是可选：还没投的人在其他表里根本没有行，
    「谁还没投」这份名单只能从这张表出；而学生毕业删档时账号和学生行都会被物理
    删掉（services/student_service.py 的 delete_student），不冗余姓名就只剩一串学号。
    """
    __tablename__ = "poll_targets"
    __table_args__ = (
        UniqueConstraint("poll_id", "student_no", name="uq_poll_target"),
    )

    id = Column(Integer, primary_key=True, index=True)
    poll_id = Column(Integer, index=True, comment="所属投票 ID")

    student_no = Column(String(20), index=True, comment="学号")
    student_name = Column(String(50), comment="姓名")


class PollQuestion(Base):
    """投票里的一道题

    选项存 JSON 文本而不单开一张表，理由同 Feedback.attachments：选项只在展示时
    用，不需要单独查询、不需要外键，同一行自带还能让详情接口零额外查询。
    代价是票数没法在 SQL 里按选项 GROUP BY，只能在 Python 侧聚合
    （services/poll_service.tally）—— 班级几十人，这个量级无所谓。

    **题目只在投票还没开始时能改**（api/polls.py 的 update_poll 会把旧题整卷删了
    重建）：作答存的是选项**下标**，已经开始之后再动题目，删掉一个选项就会让历史
    作答的下标整体错位。没开始 = 按 start_at 现算出来的 pending 状态，那时谁也提交
    不上来（can_vote 要求 open），库里必定没有这场投票的作答，重建才是安全的。
    """
    __tablename__ = "poll_questions"

    id = Column(Integer, primary_key=True, index=True)
    poll_id = Column(Integer, index=True, comment="所属投票 ID")
    sort = Column(Integer, comment="题号（前端写 0..n-1，排序用 (sort, id)）")

    title = Column(String(500), comment="题干")
    qtype = Column(
        String(20), nullable=False, default="single", server_default=text("'single'"),
        comment="single/multiple/confirm",
    )
    required = Column(
        Boolean, nullable=False, default=True, server_default=text("1"),
        comment="确认题是否必答；其他题型恒为必答",
    )
    multiple = Column(
        Boolean, nullable=False, default=False, server_default=text("0"),
        comment="单选还是多选（兼容旧字段）",
    )
    max_choices = Column(Integer, comment="多选时最多选几项；单选/确认恒为 1")
    options = Column(Text, default="", comment="选项文案（JSON 数组）；确认题为空")


class PollAnswer(Base):
    """一个人对一道题的作答

    一人一卷**整卷一次提交**：一次请求把这张卷子上每道题的行一起写进来，
    **投过就不能再投**（api/polls.py 的 vote 直接 400）。于是「已投」= 这张表里
    有没有我的行，不需要另开一张「投票凭证」表。前提是**每题必答**：
    允许空选的话，全弃权的人一行都没有，看起来就像没投过。

    `poll_id` 单独存一份、不靠 question_id 绕：删投票时按它一把删干净。
    """
    __tablename__ = "poll_answers"
    __table_args__ = (
        # 一人一题一行。既然不许改票，这条约束就是防重复提交的最后一道闸 ——
        # 同一人并发点两次，或者前端在提交中又点了一次，都靠它挡下
        UniqueConstraint("question_id", "student_no", name="uq_poll_answer"),
    )

    id = Column(Integer, primary_key=True, index=True)
    poll_id = Column(Integer, index=True, comment="所属投票 ID")
    question_id = Column(Integer, index=True, comment="所属题目 ID")
    # 库里存了学号、join 得出身份，接口层才是不记名的（api/polls.py 的说明）
    student_no = Column(String(20), index=True, comment="学号")

    choices = Column(Text, default="", comment="选中选项的下标（JSON 数组）")
    answered_at = Column(DateTime, default=datetime.now, comment="提交时间")


class PollBallotConfig(Base):
    """选票模式的版式与规则配置，一场投票一条"""
    __tablename__ = "poll_ballot_configs"
    __table_args__ = (
        UniqueConstraint("poll_id", name="uq_poll_ballot_config"),
    )

    id = Column(Integer, primary_key=True, index=True)
    poll_id = Column(Integer, index=True, nullable=False, comment="所属投票 ID")
    org_name = Column(String(200), default="", comment="单位 / 组织名称")
    ballot_title = Column(String(200), default="", comment="选票抬头")
    subtitle = Column(String(200), default="", comment="排序说明等副标题")
    instructions = Column(Text, default="", comment="填票说明，支持多行")
    max_winners = Column(Integer, default=1, comment="应选人数")
    writein_slots = Column(Integer, default=0, comment="另选他人栏数")
    columns_per_row = Column(Integer, default=8, comment="每行候选人数量")
    layout_json = Column(Text, default="{}", comment="预留版式扩展 JSON")


class PollBallotCandidate(Base):
    """选票上的候选人，按 sort 展示"""
    __tablename__ = "poll_ballot_candidates"

    id = Column(Integer, primary_key=True, index=True)
    poll_id = Column(Integer, index=True, nullable=False, comment="所属投票 ID")
    sort = Column(Integer, default=0, comment="展示顺序")
    name = Column(String(50), nullable=False, comment="候选人姓名")


class PollBallotSubmission(Base):
    """一张已提交的电子选票

    不记名也存学号：只为一人一票和防重复提交；接口层不返回姓名和内容。
    """
    __tablename__ = "poll_ballot_submissions"
    __table_args__ = (
        UniqueConstraint("poll_id", "student_no", name="uq_poll_ballot_submission"),
    )

    id = Column(Integer, primary_key=True, index=True)
    poll_id = Column(Integer, index=True, nullable=False, comment="所属投票 ID")
    student_no = Column(String(20), index=True, comment="学号（匿名只用于防重复）")
    student_name = Column(String(50), default="", comment="姓名快照")
    ballot_date = Column(String(50), default="", comment="填票人填写的日期")
    submitted_at = Column(DateTime, default=datetime.now, comment="提交时间")
    is_valid = Column(Boolean, default=True, comment="是否有效票")
    invalid_reason = Column(String(200), default="", comment="无效原因")
    agree_count = Column(Integer, default=0, comment="同意人数")


class PollBallotMark(Base):
    """一张选票里每个候选人 / 另选他人的符号"""
    __tablename__ = "poll_ballot_marks"

    id = Column(Integer, primary_key=True, index=True)
    poll_id = Column(Integer, index=True, nullable=False, comment="所属投票 ID")
    submission_id = Column(Integer, index=True, nullable=False, comment="所属选票 ID")
    candidate_id = Column(Integer, nullable=True, index=True, comment="候选人 ID；另选他人为空")
    candidate_name = Column(String(50), default="", comment="姓名快照")
    mark = Column(String(20), default="abstain", comment="agree / disagree / abstain")
    writein_order = Column(Integer, nullable=True, comment="另选他人顺序")
