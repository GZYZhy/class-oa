"""轻量建表补丁

SQLAlchemy 的 `Base.metadata.create_all` 只建「不存在的表」，**不会给已存在的表补列**。
所以直接往模型里加字段，老库启动后会报 `no such column`
（本项目踩过一次：notices.updated_at 是靠手工 ALTER TABLE 补的）。

本模块在 create_all 之后、任何查询之前运行：查出实际列，缺什么补什么。
历史补列使用 SQLite 的 PRAGMA。日程新增字段也支持 MySQL 老库补齐，
具体分支见 run_migrations。
"""

from datetime import datetime

from sqlalchemy import insert, inspect, text

from .database import SessionLocal, engine

# 需要补的列：(表名, 列名, 列定义)。新库由 create_all 直接建全，这里只服务老库
CHECKIN_PERIOD_COLUMNS = [
    ("attendance_records", "scope_label_snapshot", "VARCHAR(20)"),
    ("checkins", "scope_label_snapshot", "VARCHAR(20)"),
    ("attendance_records", "class_size_at_import", "INTEGER"),
    ("checkins", "mode", "VARCHAR(20) NOT NULL DEFAULT 'fixed'"),
    ("checkins", "qr_interval", "INTEGER NOT NULL DEFAULT 30"),
    ("checkins", "qr_version", "INTEGER NOT NULL DEFAULT 1"),
    ("attendance_items", "manually_edited", "BOOLEAN NOT NULL DEFAULT 0"),
    ("checkins", "grace_minutes", "INTEGER NOT NULL DEFAULT 0"),
    ("checkins", "late_minutes", "INTEGER NOT NULL DEFAULT 0"),
    ("checkins", "arrived_notified_at", "DATETIME"),
    ("checkins", "ended_notified_at", "DATETIME"),
    ("checkin_targets", "arrival_at", "DATETIME"),
    ("checkin_targets", "attendance_status", "VARCHAR(20) NOT NULL DEFAULT 'present'"),
]

SCHEDULE_COLUMNS = [
    ("related_items", "JSON"),
    ("repeat_month_day", "INTEGER"),
]

NEW_COLUMNS = [
    ("collection_questions", "max_files", "INTEGER DEFAULT 3"),
    ("users", "role", "VARCHAR(20) NOT NULL DEFAULT 'student'"),
    ("announcements", "publisher", "VARCHAR(50) DEFAULT ''"),
    # 默认 1：补列时老文件一律视为「已公开」，维持原有可见范围
    ("announcements", "is_public", "BOOLEAN NOT NULL DEFAULT 1"),
    # 可空：补列前没人登录过，前端显示「从未登录」
    ("users", "last_login_at", "DATETIME"),
    # 最近登录 IP
    ("users", "last_login_ip", "VARCHAR(45)"),
    # 操作日志里的客户端 IP
    ("operation_logs", "ip", "VARCHAR(45)"),
    # Bark 推送设备 key，可空：补列前没人开过推送
    ("users", "bark_key", "VARCHAR(128)"),
    # Bark 推送成功即标记站内信已读：默认 0，补列前行为不变
    ("users", "bark_auto_read", "BOOLEAN NOT NULL DEFAULT 0"),
    # ---------- 域外账号 ----------
    # 以下几列可空 / 默认 0：补列后老账号一律视为「学生账号」，
    # 姓名头像仍走学生表，行为与补列前完全一致
    ("users", "display_name", "VARCHAR(50)"),
    ("users", "avatar", "VARCHAR(200)"),
    ("users", "sign_photo", "VARCHAR(200)"),
    ("users", "is_external", "BOOLEAN NOT NULL DEFAULT 0"),
    # 意见反馈附件，JSON 数组串。老行补成空串，出参按空列表处理
    ("feedbacks", "attachments", "TEXT DEFAULT ''"),
    # 通知公告附件，JSON 数组串。老行补成空串，出参按空列表处理
    ("notices", "attachments", "TEXT DEFAULT ''"),
    # 通知公告编辑人列表，JSON 数组串。老行补成空串，出参用 publisher 兜底显示
    ("notices", "editors", "TEXT DEFAULT ''"),
    # 是否冻结账号。默认 0：补列时老账号一律视为未冻结，行为与补列前一致
    ("users", "is_frozen", "BOOLEAN NOT NULL DEFAULT 0"),
    # 是否初始化临时账号。默认 0：补列时已有的账号全是正常账号，
    # 不会有人被突然当成临时账号（那种会被限制权限、并在初始化完成后删除）
    ("users", "is_bootstrap", "BOOLEAN NOT NULL DEFAULT 0"),
    # 会话代次。默认 0：补列前签发的会话 cookie 里没有这个字段，校验时按 0 处理，
    # 正好和这里的默认值对上，所以升级不会把已登录的人集体踢下线
    ("users", "session_epoch", "INTEGER NOT NULL DEFAULT 0"),
    # 文件公开的查看次数。补完列要从 file_access_logs 回填，否则升级后
    # 之前看过的文件会显示 0 次，看着像从来没人看过（见 _backfill_view_counts）
    ("announcements", "view_count", "INTEGER NOT NULL DEFAULT 0"),
    # 资料下载的下载次数。资料功能上线时就没有访问日志，没有历史可回填
    ("resources", "download_count", "INTEGER NOT NULL DEFAULT 0"),
    # 签到的暂停时刻。可空：补列前发布过的签到一律视为没暂停
    ("checkins", "paused_at", "DATETIME"),
    ("attendance_records", "import_batch_id", "INTEGER"),
    # 批量操作涉及的多个学号（JSON 数组）。用于被操作记录反查：
    # 一次导出涉及几十人，每个人查被操作记录时都能找到这条
    ("operation_logs", "target_student_nos", "TEXT DEFAULT ''"),
    # ---------- 自定义 webhook 渠道 ----------
    # 一律默认空串 = 没配东西。补列后老账号行为和补列前完全一致
    # （不会突然有人开始往某个地址发 POST）
    ("users", "webhook_url", "VARCHAR(500) NOT NULL DEFAULT ''"),
    ("users", "webhook_template", "TEXT NOT NULL DEFAULT ''"),
    # webhook 开关：这一列是后加的（一开始只有「地址空不空」这一个判据）。
    # DEFAULT 0 是给新账号的默认值，但**补列时必须按「有没有地址」回填一次** ——
    # 不然升级时会给已经配好地址的人一律盖上「关」，渠道当场静默停摆，
    # 而他那边只是发现收不到通知了、没有任何提示。见 _backfill_webhook_enabled
    ("users", "webhook_enabled", "BOOLEAN NOT NULL DEFAULT 0"),
    # 自定义 webhook 请求头（JSON 对象字符串）。默认空串 = 不带额外头
    ("users", "webhook_headers", "TEXT NOT NULL DEFAULT ''"),
    ("users", "webhook_auto_read", "BOOLEAN NOT NULL DEFAULT 0"),
    # ---------- 电子邮件渠道 ----------
    # notify_email 默认空串 = 回退用学生档案里的邮箱；开关默认 0 = 不开启。
    # 全班 36 人都有邮箱，默认打开等于上线当天给所有人发信，所以必须默认关
    ("users", "notify_email", "VARCHAR(100) NOT NULL DEFAULT ''"),
    # QQ 镜像头像开关：默认关，补列时老账号行为和补列前一致（显示照片，不访问镜像）
    ("users", "qq_avatar_enabled", "BOOLEAN NOT NULL DEFAULT 0"),
    ("users", "notify_email_enabled", "BOOLEAN NOT NULL DEFAULT 0"),
    # PushPlus / Server酱（Turbo）凭据：默认空串 = 未开启
    ("users", "pushplus_token", "VARCHAR(128) NOT NULL DEFAULT ''"),
    ("users", "serverchan_key", "VARCHAR(128) NOT NULL DEFAULT ''"),
    ("users", "pushplus_auto_read", "BOOLEAN NOT NULL DEFAULT 0"),
    ("users", "serverchan_auto_read", "BOOLEAN NOT NULL DEFAULT 0"),
    # ---------- 生日关怀的运行状态 ----------
    # 三列都可空 = 「从没跑过」，与「跑过、但当天没人过生日」区分开（那种是 0）。
    # 只用于页面上显示运行状态、不参与任何判断，所以老库补成 NULL 完全安全
    ("birthday_settings", "last_run_at", "DATETIME"),
    ("birthday_settings", "last_run_birthdays", "INTEGER"),
    ("birthday_settings", "last_run_notices", "INTEGER"),
    # ---------- 学生备注附件 ----------
    # 备注从纯文本升级成 Markdown + 附件。附件元信息以 JSON 串存在这一列，
    # 老行补成空串 = 没有附件，与 noticies.attachments 的模式一致
    ("students", "remark_attachments", "TEXT DEFAULT ''"),
    # ---------- 自备证件照 ----------
    # 第三种照片：学生自己上传的证件照，与高考照片、实地采集照片并列
    ("students", "id_photo", "VARCHAR(200)"),
    # ---------- 手写签字图 ----------
    # 第四张图，但**不进 PHOTO_FIELDS**：照片那条链路是「班委看得见这个学生就能看
    # 他的照片」，签字要凭管理员审批，混进去等于开一条绕过审批的直通车。
    # 打包导入认它（admin_required），取图走 api/sign_photos.py
    ("students", "sign_photo", "VARCHAR(200)"),
    # ---------- 成绩科目形态与满分 ----------
    # 默认值就是「补列前的行为」：老成绩一律当计分科目、按 100 分制看。
    # 若某场真是 150 分制，班委在科目设置里改一次满分即可
    ("grade_subjects", "mode", "VARCHAR(20) NOT NULL DEFAULT 'score'"),
    ("grade_subjects", "full_score", "FLOAT NOT NULL DEFAULT 100"),
    # ---------- 我的日程：事件类型 ----------
    # schedules 表在早期版本已创建，后来才加 event_type。默认空串 = 旧日程没有类型，
    # 与补列前行为一致（create_all 不会给已存在的表补列，只能走这里 ALTER）
    ("schedules", "event_type", "VARCHAR(20) NOT NULL DEFAULT ''"),
    # ---------- 我的日程：地点坐标 ----------
    # 两列都可空，老日程补成 NULL = 「没有坐标」，与补列前行为一致（只有地点名）。
    # 有值时必须成对出现，这条由接口层保证，不在库里加约束
    ("schedules", "lat", "FLOAT"),
    ("schedules", "lng", "FLOAT"),
    # ---------- 日程批次：是否发给所有人 / 操作人账号 ----------
    # 域外账号没有自己的日程表，只能看「分配给所有人」的批次（以及自己创建的）。
    # target_all 补列后按「目标数 >= 当前学生数」回填一次，见 _backfill_schedule_batch_all；
    # operator_user_id 可空：老批次没有这个信息，也不影响学生端
    ("schedule_batches", "target_all", "BOOLEAN NOT NULL DEFAULT 0"),
    ("schedule_batches", "operator_user_id", "INTEGER"),
    # 投票确认题：旧行按 multiple 回填 qtype，required 默认必答
    ("poll_questions", "qtype", "VARCHAR(20) NOT NULL DEFAULT 'single'"),
    ("poll_questions", "required", "BOOLEAN NOT NULL DEFAULT 1"),
    ("polls", "mode", "VARCHAR(20) NOT NULL DEFAULT 'questionnaire'"),
    ("polls", "manager_nos", "TEXT DEFAULT ''"),
    ("polls", "full_notified_at", "DATETIME"),
    ("polls", "results_published_at", "DATETIME"),
    # 计票报告的生成记录。可空：补列前的投票一律视为「还没生成过报告」
    ("polls", "tally_report_at", "DATETIME"),
    ("polls", "tally_report_by", "VARCHAR(50)"),
    ("collections", "manager_nos", "TEXT DEFAULT ''"),
    ("collections", "full_notified_at", "DATETIME"),
    # ---------- 天气卡地点：从 .env 迁到管理员配置 ----------
    # 三列都有安全默认：老库补列后天气卡先显示「未配置」，由管理员在后台填；
    # 上线时会用现有 .env 的值把这一行补齐，用户无感
    ("weather_banner_settings", "name", "VARCHAR(100) NOT NULL DEFAULT ''"),
    ("weather_banner_settings", "lat", "FLOAT"),
    ("weather_banner_settings", "lng", "FLOAT"),
    ("weather_banner_settings", "site_url", "VARCHAR(500) NOT NULL DEFAULT ''"),
    # ---------- 请假表的班导师意见与签字 ----------
    # 四列都默认空串 = 「没填、没签字」，与补列前那张空白的班导师格完全一致。
    # advisor_sign_file 存的是签字图的**副本名**（在 data/leaves/ 下），
    # 非空即表示已签字；补列后老记录都是空 = 待补签
    ("leave_requests", "advisor_opinion", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("leave_requests", "advisor_sign_no", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("leave_requests", "advisor_sign_name", "VARCHAR(50) NOT NULL DEFAULT ''"),
    ("leave_requests", "advisor_sign_file", "VARCHAR(100) NOT NULL DEFAULT ''"),
    # 学院意见与辅导员签字：默认全空，与补列前那张空白学院意见栏一致
    ("leave_requests", "college_opinion", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("leave_requests", "college_sign_no", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("leave_requests", "college_sign_name", "VARCHAR(50) NOT NULL DEFAULT ''"),
    ("leave_requests", "college_sign_file", "VARCHAR(100) NOT NULL DEFAULT ''"),
    # ---------- 电动车申请表的「经办班委」签字 ----------
    # 与上面请假那三列同款（sign_file 存的是 data/ev_passes/ 下的**副本名**），
    # 只是语义不同：请假那边是班导师、这边是经办班委。三列全空 = 批准时选了「暂不签署」
    ("ev_pass_requests", "sign_no", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("ev_pass_requests", "sign_name", "VARCHAR(50) NOT NULL DEFAULT ''"),
    ("ev_pass_requests", "sign_file", "VARCHAR(100) NOT NULL DEFAULT ''"),
    # ---------- 收集是否允许撤回 ----------
    # 默认 0：已经存在的收集一律不允许撤回，行为和补列前一致
    ("collections", "allow_withdraw", "BOOLEAN NOT NULL DEFAULT 0"),
    # ---------- 收集图片题的上传策略 ----------
    # 白化策略老题一律补成 off：这些题出的时候还没有这个选项，突然给答题人
    # 多出一层「要不要提亮」等于改已有的作答体验。新题走模型的默认 prompt。
    # camera_only 同理，默认 0 = 不限制来源
    ("collection_questions", "whiten_mode", "VARCHAR(10) NOT NULL DEFAULT 'off'"),
    ("collection_questions", "camera_only", "BOOLEAN NOT NULL DEFAULT 0"),
    ("collection_questions", "visible_if", "TEXT DEFAULT ''"),
    ("collection_questions", "description", "TEXT DEFAULT ''"),
    # ---------- 投票的暂停 ----------
    # 可空的时刻：非空 = 这场投票被发起人临时暂停了（不是结束，暂停期间到点照常
    # 自动结束）。老行补成 NULL = 从来没暂停过，与补列前行为完全一致，不需要回填
    ("polls", "locked_at", "DATETIME"),
    # ---------- 投票/收集的开始提醒 ----------
    # 旧版投票是「创建即通知」；新版改成到开始时间再通知，由出卷人决定发不发。
    # notify_on_start 默认 1（升级后行为与旧版意图一致）；start_notified_at 补完列
    # 要把所有老投票标成「已提醒」，否则巡检线程会以为它们还没发过、到点补发一遍
    # （见 _backfill_poll_start_notified）。收集是新表，这两列出厂就有。
    ("polls", "notify_on_start", "BOOLEAN NOT NULL DEFAULT 1"),
    ("polls", "start_notified_at", "DATETIME"),
    # ---------- 三个办件的「退回补正」理由 ----------
    # 三张表各加一列。不复用 reject_reason 是因为两件事不同：驳回是「这件事不批了」
    # 的正式结论，补正是「材料补齐还能批」。混用一列的话申请人分不清自己是被拒了
    # 还是被打回改。默认空串 = 没被打回过，与补列前行为一致，不需要回填。
    # certificate_requests 是第一次进这份列表（它此前没补过任何列）
    ("leave_requests", "correction_reason", "VARCHAR(500) NOT NULL DEFAULT ''"),
    ("ev_pass_requests", "correction_reason", "TEXT NOT NULL DEFAULT ''"),
    ("certificate_requests", "kind", "VARCHAR(20) NOT NULL DEFAULT 'certificate'"),
    ("certificate_requests", "correction_reason", "TEXT NOT NULL DEFAULT ''"),
    # ---------- 证明成品改成多份 ----------
    # 空的 JSON 列表；老记录的单份成品（result_file/result_original_name）由
    # _load_results 在读取时补成一条，不在这里回填 —— 迁移只动结构，不改数据
    ("certificate_requests", "results", "TEXT NOT NULL DEFAULT ''"),
    # ---------- 访问令牌加权限范围 ----------
    # 存量全部落到 student：升级不该让任何既有令牌突然多出权限
    ("access_tokens", "scope", "VARCHAR(20) NOT NULL DEFAULT 'student'"),
    # ---------- 代理请假 ----------
    # 空串 = 单人申请；同一次代提的几条共用一个批号
    ("leave_requests", "batch_no", "VARCHAR(32) DEFAULT NULL"),
    ("leave_requests", "proxy_by_no", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("leave_requests", "proxy_by_name", "VARCHAR(50) NOT NULL DEFAULT ''"),
    # ---------- 考勤记录的一句话备注 ----------
    # 默认空串 = 这次点名没写备注，与补列前行为一致（页面上那格是空的），不需要回填
    ("attendance_records", "remark", "VARCHAR(200) NOT NULL DEFAULT ''"),
    # ---------- 签到的开始时间 ----------
    # 可空 = 补列前发布的签到一律「发布即可签」，与补列前行为完全一致，
    # 不需要回填。新发布的签到总会填开始时间（默认就是发布那一刻）
    ("checkins", "start_at", "DATETIME"),
    # 签到也开始支持「到点提醒」：旧签到当年是发布时立即发信，补列时一并标成已提醒
    ("checkins", "notify_on_start", "BOOLEAN NOT NULL DEFAULT 1"),
    ("checkins", "start_notified_at", "DATETIME"),
    # 签到照片改成默认「只能现场拍摄」。旧签到都已经结算完了，补列统一给 1
    # 不会改变任何还开着的签到（旧的都是「随便选张图」，但也都结束了）
    ("checkins", "camera_only", "BOOLEAN NOT NULL DEFAULT 1"),
    # 收集答卷用时：旧答卷为 NULL，不参与统计
    ("collection_submissions", "duration_seconds", "INTEGER"),
    # ---------- 二次验证 ----------
    # 默认空串 / 0 = 没开二次验证。补列后老账号的登录行为与补列前逐字一致，
    # 不会有人升级完突然被要求输验证码
    ("users", "two_factor_method", "VARCHAR(10) NOT NULL DEFAULT ''"),
    ("users", "totp_secret", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("users", "totp_last_step", "INTEGER NOT NULL DEFAULT 0"),
    # ---------- 天气：巡检频率 / 数据源 / 夜间时段 ----------
    # 老的 ignore_night（两张表）和 notify_interval_hours 已经从模型里删掉：
    # 夜间过滤并进「夜间免打扰时段」，巡检单位改成分钟。老库里这几列还在
    # （SQLite 只能加列），但不再读写；新安装不会再建它们
    # 巡检从「小时」改成「分钟」：默认 10 分钟、范围 1–1440。补列后要把老库里
    # 按小时存的值 ×60 回填（见 _backfill_weather_interval），否则 6 小时会被
    # 读成 6 分钟，外呼频率直接翻 60 倍
    ("weather_banner_settings", "notify_interval_minutes", "INTEGER NOT NULL DEFAULT 10"),
    # 数据源与和风 Key。默认 open_meteo = 补列前的行为；Key 默认空串 = 没配
    ("weather_banner_settings", "source", "VARCHAR(20) NOT NULL DEFAULT 'open_meteo'"),
    ("weather_banner_settings", "qweather_key", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("weather_banner_settings", "qweather_host", "VARCHAR(200) NOT NULL DEFAULT ''"),
    # 夜间时段：替代原来那个 ignore_night 开关（旧列留在库里不再读写）。
    # 默认 22–7，和补列前固定忽略的 22:00–06:00 基本一致
    ("weather_banner_settings", "quiet_start", "INTEGER NOT NULL DEFAULT 22"),
    ("weather_banner_settings", "quiet_end", "INTEGER NOT NULL DEFAULT 7"),
    # ---------- 站内信关联的办件 ----------
    # 可空 = 普通消息，不参与「办件推进自动已读」。老消息补成 NULL 正合适：
    # 它们关联的办件多半早已办结，此时再翻旧账把人没看过的标成已读，
    # 等于替他做了主；升级后新发的办件消息才走这套判定
    ("inbox_messages", "topic", "VARCHAR(64)"),
    # ---------- 文件访问日志的来源 ----------
    # 计票报告和选票压缩包从 3.0.12 起也写这张表，它们的 file_id 是 polls.id，
    # 和公告 id 会撞号。默认 announcement = 补列前这张表里只有公告文件，
    # 历史记录的口径正好对得上，不需要回填
    ("file_access_logs", "source", "VARCHAR(20) DEFAULT 'announcement'"),
    # ---------- 是否走读 ----------
    # 默认「否」= 补列后老档案一律按住校生算，与补列前「没有这个概念」一致
    # （宿舍栏本来就填着，说明是住校的）。不需要回填
    ("students", "is_commuting", "VARCHAR(10) NOT NULL DEFAULT '否'"),
    # ---------- 个人信息表要带哪几栏 ----------
    # 默认空串 = 「没记过」。老申请按「四栏全带」处理（那正是补列前的行为），
    # 这条回填放在读取侧（api/exports.py 的 _pdf_sections），不动历史数据
    ("export_requests", "pdf_sections", "TEXT DEFAULT ''"),
    # ---------- 导出申请的事由 ----------
    # 默认空串 = 「老申请没填过事由」，界面上照实显示为空，不编一句话出来
    ("export_requests", "reason", "VARCHAR(500) DEFAULT ''"),
]

def _existing_columns(conn, table: str) -> set:
    """取某张表的现有列名；表不存在时是空集合（正常不会发生，防手滑写错表名）"""
    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return {row[1] for row in rows}


def _seed_roles(conn) -> None:
    """按现有名单播种一次角色

    只在 role 列「刚被加上」时调用，所以管理员日后把谁降权，不会重启又变回来。
    """
    # 管理员：班委职务为班长或团支书的账号。不同班级的职务写法可能不同，
    # 常见的两种都认；老库升级后仍可在页面上重新指定管理员。
    conn.execute(text(
        "UPDATE users SET role = 'admin' "
        "WHERE student_no IN ("
        "  SELECT student_no FROM students "
        "  WHERE class_position IN ('班长', '团支书', '团支部书记')"
        ")"
    ))
    # 班委：学生表里填了班委职务的人（导入 Excel 时脏值「否」已归一为「无」）
    conn.execute(text(
        "UPDATE users SET role = 'committee' "
        "WHERE role = 'student' AND student_no IN ("
        "  SELECT student_no FROM students "
        "  WHERE class_position IS NOT NULL AND class_position NOT IN ('', '无')"
        ")"
    ))
    counts = dict(conn.execute(text("SELECT role, COUNT(*) FROM users GROUP BY role")).fetchall())
    print(f"[迁移] 角色已初始化：管理员 {counts.get('admin', 0)} 人、"
          f"班委 {counts.get('committee', 0)} 人、学生 {counts.get('student', 0)} 人", flush=True)


def _rebuild_leave_table(conn) -> None:
    """请假表：旧版起止只到「日」，新版精确到「时」

    该功能尚未正式上线、表里没有数据，所以直接弃掉旧表按新结构重建
    （SQLite 改不了已有列的类型，只能换新列名）。
    建表语句直接取模型定义，避免在这里再抄一遍字段。
    """
    columns = _existing_columns(conn, "leave_requests")
    # 没有旧列、或已经是新结构，都不用管
    if "start_at" in columns or "start_date" not in columns:
        return
    from .models import LeaveRequest

    conn.execute(text("DROP TABLE leave_requests"))
    LeaveRequest.__table__.create(bind=conn)
    print("[迁移] 已按「精确到小时」的新结构重建 leave_requests", flush=True)


def backfill_notice_reads() -> None:
    """把升级前就已存在的通知，一次性补成「全员已读」

    调用条件由 main.py 把关：只在 notice_reads 表**刚被建出来**的那一次启动时跑，
    所以这里不用做幂等判断，也不会把将来新发的通知误标成已读。

    为什么必须补：老版本没有已读这个概念，升级后一条记录都没有的话，
    每个人一登录就会看到红点上写着「未读 30 条」，而那些通知他们早就看过了；
    班委打开「已读情况」也会看到一份全是不准的名单。补完之后，
    红点只反映升级之后新发的通知。
    """
    # 在函数内 import：models 会反过来用到 database，放到模块顶部容易绕成循环导入
    from .models import Notice, NoticeRead, User

    with SessionLocal() as db:
        notice_ids = [row[0] for row in db.query(Notice.id).all()]
        student_nos = [row[0] for row in db.query(User.student_no).all()]
        if not notice_ids or not student_nos:
            # 全新部署（没有老通知）或还没有任何账号，无事可做
            return

        now = datetime.now()
        db.execute(
            insert(NoticeRead),
            [
                {"notice_id": notice_id, "student_no": student_no, "read_at": now}
                for notice_id in notice_ids
                for student_no in student_nos
            ],
        )
        db.commit()
        print(
            f"[迁移] 已把 {len(notice_ids)} 条既有通知补为「全员已读」"
            f"（{len(notice_ids) * len(student_nos)} 行）",
            flush=True,
        )


def _backfill_view_counts(conn) -> None:
    """用已有的访问日志回填 announcements.view_count

    只在 view_count 列**刚被加上**时调用，所以不用做幂等判断。
    不回填的话，升级前学生看过的文件查看次数会显示 0，看着像从来没人看过。
    只数 action='view'：下载在日志里是另一条记录，不算「查看」。
    """
    # 没有访问日志表就没什么可回填的（正常不会发生：本表由 create_all 先建出来）
    if not _existing_columns(conn, "file_access_logs"):
        return

    # WHERE 上再判一次「确实有人看过」：不然日志里会按「被 UPDATE 命中的行数」
    # 报出「回填 N 条」，而实际全是 0，看着像回填出了问题
    view_count_sql = (
        "SELECT COUNT(*) FROM file_access_logs"
        " WHERE file_access_logs.file_id = announcements.id"
        "   AND file_access_logs.action = 'view'"
    )
    result = conn.execute(text(
        f"UPDATE announcements SET view_count = ({view_count_sql})"
        f" WHERE ({view_count_sql}) > 0"
    ))
    if result.rowcount:
        print(f"[迁移] 已按访问日志回填 {result.rowcount} 条文件的查看次数", flush=True)


def _backfill_webhook_enabled(conn) -> None:
    """按「有没有填地址」回填 users.webhook_enabled

    只在 webhook_enabled 列**刚被加上**时调用，所以不用做幂等判断。

    加这一列之前，「发不发」的唯一判据就是「地址是不是空的」—— 填了地址的用户
    本来就一直在收通知。新列的 DEFAULT 0 要是直接生效，这批人会在升级后集体
    静默停摆（他们看不到任何变化，只是再也收不到了）。所以补完列立刻按老口径
    回填：有地址 = 当时是开着的 = 1。

    从更老的版本升上来的情况（webhook_url 和 webhook_enabled 同一趟补出来）：
    那时所有行的 url 都是空串，这条 UPDATE 一行都命中不了，正好是想要的结果。
    """
    result = conn.execute(text(
        "UPDATE users SET webhook_enabled = 1 WHERE webhook_url IS NOT NULL AND webhook_url != ''"
    ))
    if result.rowcount:
        print(
            f"[迁移] 已按已填地址回填 {result.rowcount} 个账号的 webhook 开关（保持升级前就在发的继续发）",
            flush=True,
        )


def _backfill_poll_start_notified(conn) -> None:
    """把老投票标记成「开始提醒已发送」

    只在 start_notified_at 列刚被加上时调用。旧版投票是创建时立即通知，
    升级后新的巡检线程会找「notify_on_start=1 且 start_notified_at 为空」的投票；
    不回填的话，所有还没到开始时间的老投票都会在升级后被补发一遍。

    用 created_at 当标记时刻：那正是旧版发出通知的时候。
    """
    result = conn.execute(text(
        "UPDATE polls SET start_notified_at = COALESCE(created_at, CURRENT_TIMESTAMP) "
        "WHERE start_notified_at IS NULL"
    ))
    if result.rowcount:
        print(
            f"[迁移] 已把 {result.rowcount} 场老投票标记为「开始提醒已发送」，不会补发",
            flush=True,
        )


def _backfill_checkin_start_notified(conn) -> None:
    """把老签到标记成「开始提醒已发送」

    旧版签到在创建时就发站内信；新巡检会找「notify_on_start=1 且
    start_notified_at 为空」的签到，不回填的话升级后老签到会被补发一遍。
    """
    result = conn.execute(text(
        "UPDATE checkins SET start_notified_at = COALESCE(created_at, CURRENT_TIMESTAMP) "
        "WHERE start_notified_at IS NULL"
    ))
    if result.rowcount:
        print(
            f"[迁移] 已把 {result.rowcount} 场老签到标记为「开始提醒已发送」，不会补发",
            flush=True,
        )


def _backfill_weather_interval(conn) -> None:
    """把老库按「小时」存的天气巡检间隔换算成「分钟」

    只在新列 notify_interval_minutes 刚被加上时调用。旧列 notify_interval_hours
    在新模型里已经删了，但老库里还在（SQLite 的 ALTER 只能加列），所以直接读它。
    6 小时 = 360 分钟，稳稳落在 1–1440 之内；脏值顺手夹紧。

    不回填的话，6 会被当成 6 分钟 —— 外呼频率直接翻 60 倍，而且没人看得见。
    """
    columns = _existing_columns(conn, "weather_banner_settings")
    if "notify_interval_hours" not in columns:
        # 全新安装：没有旧列，新列默认值 10 就是想要的，无事可做
        return
    result = conn.execute(text(
        "UPDATE weather_banner_settings SET notify_interval_minutes = "
        "MIN(1440, MAX(1, CAST(ROUND(notify_interval_hours * 60) AS INTEGER)))"
    ))
    if result.rowcount:
        print(
            f"[迁移] 已把天气巡检间隔从小时换算成分钟（{result.rowcount} 行）",
            flush=True,
        )


SCHEDULE_BATCH_ALL_FIX = "2026-11-08-schedule-batch-all-v2"


def _apply_schedule_batch_all_fix(conn) -> None:
    """一次性校准历史上被旧口径误标的 target_all

    旧版本按 target_count 直接把批次标成「共享」，生日那种每人一条的批次
    也被算了进去。这个修正在老库升级后只跑一次，用 schema_migrations 记标记：
    之后新建批次完全以创建时写入的 target_all 为准，不再每次启动重新推断。
    """
    if "target_all" not in _existing_columns(conn, "schedule_batches"):
        return
    conn.execute(text(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "name VARCHAR(100) PRIMARY KEY, applied_at DATETIME)"
    ))
    applied = conn.execute(
        text("SELECT 1 FROM schema_migrations WHERE name = :name"),
        {"name": SCHEDULE_BATCH_ALL_FIX},
    ).first()
    if applied:
        return

    _backfill_schedule_batch_all(conn)
    conn.execute(
        text(
            "INSERT INTO schema_migrations (name, applied_at) "
            "VALUES (:name, :at)"
        ),
        {"name": SCHEDULE_BATCH_ALL_FIX, "at": datetime.now()},
    )
    print("[迁移] 已校准日程批次的共享标记（一次性）", flush=True)


def _backfill_schedule_batch_all(conn) -> None:
    """校准 target_all：只有「同一条日程真的复制给了全班」才算共享

    补列前没有这个标志，只能从数据推断。**不能只看 target_count**：生日这类
    批次是「给 36 个人各建一条只属于他自己的日程」，target_count=36 却每条
    series 只有 1 份；按人数推断会把它当成共享日程，域外账号就会看到别人的
    「我的生日」。

    也不能要求「每条 series 都完整 36 份」：课表发下去之后，个别学生删掉
    某几节课很常见（实测课程批次最少的一条只剩 31/36）。所以判据放宽到
    **每条 series 的副本数都超过 target_count 的一半**：
      · 课程 31/36 → 共享；
      · 生日 1/36、入党谈话 4/19 → 个人/小范围，不是共享。

    这是一次性修正，由 schema_migrations 里的标记控制（见 _apply_schedule_batch_all_fix）：
    跑过一次之后，新建批次完全以创建时写入的 target_all 为准，不再回头重算。
    """
    columns = _existing_columns(conn, "schedule_batches")
    if "target_all" not in columns:
        return
    total = conn.execute(text("SELECT COUNT(*) FROM students")).scalar() or 0
    if not total:
        # 班里一个学生都没有：没有「全体」可言，历史标记一并清掉，
        # 免得域外账号还能看到已经不存在的收件人的日程
        conn.execute(text("UPDATE schedule_batches SET target_all = 0"))
        return
    conn.execute(
        text(
            "UPDATE schedule_batches SET target_all = CASE "
            "  WHEN target_count >= :total "
            "   AND EXISTS ("
            "     SELECT 1 FROM schedules s "
            "     WHERE s.source_batch_id = schedule_batches.id"
            "   ) "
            "   AND NOT EXISTS ("
            "     SELECT 1 FROM schedules s "
            "     WHERE s.source_batch_id = schedule_batches.id "
            "     GROUP BY s.source_series_id "
            "     HAVING COUNT(*) * 2 <= schedule_batches.target_count"
            "   ) "
            "  THEN 1 ELSE 0 END"
        ),
        {"total": total},
    )


def _migrate_checkin_periods() -> None:
    """签到及相关考勤字段两种数据库都补齐；历史导入人数未知，保持为空。"""
    with engine.begin() as conn:
        inspector = inspect(conn)
        columns = {}
        added_notify = set()
        for table, column, ddl in CHECKIN_PERIOD_COLUMNS:
            if table not in columns:
                columns[table] = {item["name"] for item in inspector.get_columns(table)} if inspector.has_table(table) else set()
            if columns[table] and column not in columns[table]:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                columns[table].add(column)
                if table == "checkins" and column in ("arrived_notified_at", "ended_notified_at"):
                    added_notify.add(column)
                print(f"[迁移] 已补列 {table}.{column}", flush=True)
        # 老签到升级后不能补发结果通知：补列时统一标成已通知。
        if added_notify:
            conn.execute(text(
                "UPDATE checkins SET "
                "arrived_notified_at = COALESCE(arrived_notified_at, finalized_at, closed_at, created_at, CURRENT_TIMESTAMP), "
                "ended_notified_at = COALESCE(ended_notified_at, finalized_at, closed_at, created_at, CURRENT_TIMESTAMP)"
            ))


def _backfill_attendance_scopes() -> None:
    from sqlalchemy.orm import Session
    from .models import AttendanceRecord, AttendanceItem, Checkin, CheckinTarget, Student
    from .services.attendance_scope import manual_scope, target_scope
    with Session(engine) as db:
        for checkin in db.query(Checkin).filter(Checkin.scope_label_snapshot.is_(None)):
            numbers = [no for no, in db.query(CheckinTarget.student_no).filter_by(checkin_id=checkin.id)]
            checkin.scope_label_snapshot = target_scope(db, numbers)
            if checkin.attendance_record_id:
                record = db.get(AttendanceRecord, checkin.attendance_record_id)
                if record and record.scope_label_snapshot is None:
                    record.scope_label_snapshot = checkin.scope_label_snapshot
        class_size = db.query(Student).count()
        for record in db.query(AttendanceRecord).filter(AttendanceRecord.scope_label_snapshot.is_(None)):
            total = db.query(AttendanceItem).filter_by(record_id=record.id).count()
            if record.import_batch_id or record.scope == '导入':
                record.class_size_at_import = class_size
                record.scope_label_snapshot = '全班' if total == class_size else f'{total}人'
            else:
                record.scope_label_snapshot = manual_scope(record.scope, total)
        db.commit()


def _migrate_document_kind() -> None:
    """两种数据库都补齐文书类型，旧记录继续归为证明开具。"""
    with engine.begin() as conn:
        inspector = inspect(conn)
        if inspector.has_table("certificate_requests") and "kind" not in {
            column["name"] for column in inspector.get_columns("certificate_requests")
        }:
            conn.execute(text("ALTER TABLE certificate_requests ADD COLUMN kind "
                              "VARCHAR(20) NOT NULL DEFAULT 'certificate'"))


def run_migrations() -> None:
    """补齐老库缺失的列；新库上什么都不做"""
    # 电子名单试用版升级：补齐文字事项字段，兼容 SQLite / MySQL。
    for table, column, ddl in [('checklist_columns', 'kind', "VARCHAR(10) NOT NULL DEFAULT 'check'"),
                               ('checklist_cells', 'text', "VARCHAR(500) NOT NULL DEFAULT ''")]:
        inspector = inspect(engine)
        if inspector.has_table(table) and column not in {c['name'] for c in inspector.get_columns(table)}:
            with engine.begin() as conn:
                conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}'))
    _migrate_document_kind()
    _migrate_checkin_periods()
    with engine.begin() as conn:
        inspector = inspect(conn)
        if inspector.has_table("schedules"):
            columns = {column["name"] for column in inspector.get_columns("schedules")}
            for column, ddl in SCHEDULE_COLUMNS:
                if column not in columns:
                    conn.execute(text(f"ALTER TABLE schedules ADD COLUMN {column} {ddl}"))
                    print(f"[迁移] 已补列 schedules.{column}", flush=True)
    if engine.dialect.name != "sqlite":
        question_columns = {
            column["name"] for column in inspect(engine).get_columns("collection_questions")
        }
        if "max_files" not in question_columns:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE collection_questions ADD COLUMN max_files INTEGER DEFAULT 3"
                ))
        student_columns = {
            column["name"] for column in inspect(engine).get_columns("students")
        }
        if "is_commuting" not in student_columns:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE students ADD COLUMN is_commuting "
                    "VARCHAR(10) NOT NULL DEFAULT '否'"
                ))
        export_columns = {
            column["name"] for column in inspect(engine).get_columns("export_requests")
        }
        if "pdf_sections" not in export_columns:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE export_requests ADD COLUMN pdf_sections TEXT DEFAULT ''"
                ))
        # 全新安装时这里**正常就该跳过**：库是 create_all 刚建的，列一个不缺。
        # 所以不能说成「请手工补列」——那会让运维以为哪里做错了。
        # 真正的例外只有一种：把别处的老 SQLite 库搬进 MySQL，那才需要自己补
        print(
            f"[迁移] {engine.dialect.name} 日程字段及收集上传数量已检查，其余历史补列跳过",
            flush=True,
        )
        _backfill_attendance_scopes()
        return

    seed_needed = False
    view_count_added = False
    webhook_enabled_added = False
    poll_start_notified_added = False
    poll_qtype_added = False
    poll_results_publish_added = False
    checkin_start_notified_added = False
    weather_interval_added = False
    with engine.begin() as conn:
        for table, column, ddl in NEW_COLUMNS:
            columns = _existing_columns(conn, table)
            if not columns or column in columns:
                continue
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
            print(f"[迁移] 已补列 {table}.{column}", flush=True)
            if table == "users" and column == "role":
                seed_needed = True
            if table == "announcements" and column == "view_count":
                view_count_added = True
            if table == "users" and column == "webhook_enabled":
                webhook_enabled_added = True
            if table == "polls" and column == "start_notified_at":
                poll_start_notified_added = True
            if table == "poll_questions" and column == "qtype":
                poll_qtype_added = True
            if table == "polls" and column == "results_published_at":
                poll_results_publish_added = True
            if table == "checkins" and column == "start_notified_at":
                checkin_start_notified_added = True
            if table == "weather_banner_settings" and column == "notify_interval_minutes":
                weather_interval_added = True

        if seed_needed:
            _seed_roles(conn)

        if view_count_added:
            _backfill_view_counts(conn)

        if webhook_enabled_added:
            _backfill_webhook_enabled(conn)

        if poll_start_notified_added:
            _backfill_poll_start_notified(conn)

        if poll_qtype_added:
            conn.execute(text(
                "UPDATE poll_questions SET qtype = 'multiple' "
                "WHERE multiple = 1 AND qtype = 'single'"
            ))

        if poll_results_publish_added:
            # 老版本没有「结果发布」这一步，历史投票一结束就等于公开；
            # 补列时把这些旧结果标成已发布，避免升级后整批变成待发布。
            conn.execute(
                text(
                    "UPDATE polls SET results_published_at = "
                    "COALESCE(closed_at, end_at, created_at) "
                    "WHERE results_published_at IS NULL "
                    "AND (closed_at IS NOT NULL OR end_at < :now)"
                ),
                {"now": datetime.now()},
            )

        if checkin_start_notified_added:
            _backfill_checkin_start_notified(conn)

        if weather_interval_added:
            _backfill_weather_interval(conn)

        # 只校准一次：老版本按 target_count 误标的批次（生日那种每人一条）。
        # 之后新建批次以创建时写入的 target_all 为准，不再随每次启动重算
        _apply_schedule_batch_all_fix(conn)

        _rebuild_leave_table(conn)

    _backfill_attendance_scopes()
