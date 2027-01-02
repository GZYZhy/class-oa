"""通知分发服务

把「这件事跟谁有关」翻译成「往哪些地方发」，再路由给五个渠道：
Bark（要用户自己装 App、填设备 key）、浏览器推送（用户在本站点一下就行）、
自定义 webhook（用户填地址，我们 POST 过去）、电子邮件（默认用学生档案里的邮箱）、
以及**站内信**（写进本库，登录就能看到）。

渠道自己的实现分别在 bark_service / webpush_service / webhook_service /
email_service 里，这里只管路由，业务代码只跟这一层打交道。
**加渠道只改这个文件，业务调用点一行都不用动。**

站内信和另外四个不是一类东西，所以走单独一条路径（见 notify 里的说明）：
那四个都是「往外发」，发不发得出去取决于用户自己配没配；站内信是「往库里写」，
有账号就有一份。**它是唯一一个不需要用户做任何事就必达的渠道** ——
也正因如此，它把「发了通知但谁都没收到」这个原本完全不可见的情况兜住了。
"""

from dataclasses import dataclass, field
from urllib.parse import quote

from sqlalchemy.orm import Session

from ..config import settings, smtp_enabled
from ..database import SessionLocal
from .bark_service import bark_targets
from .bark_service import push as bark_push
from .bark_service import push_results as bark_push_results
from .email_service import EmailTarget, email_targets
from .email_service import push as email_push
from .inbox_service import mark_read, read_token, recipient_nos, save_messages
from .pushplus_service import push as pushplus_push
from .pushplus_service import push_results as pushplus_push_results
from .pushplus_service import pushplus_targets
from .serverchan_service import push as serverchan_push
from .serverchan_service import push_results as serverchan_push_results
from .serverchan_service import serverchan_targets
from .webhook_service import global_webhook_targets, webhook_targets
from .webhook_service import push as webhook_push
from .webhook_service import push_results as webhook_push_results
from .webpush_service import push as web_push
from .webpush_service import web_subscriptions


# (Recipients 上的属性名, 该渠道的发送函数)。notify() 和 deliver_now() 共用这一份，
# 以后加渠道只改这一行，两边不会漏掉同一边
#
# **站内信刻意不在这里**：这张表的每一项都是「交给后台任务去发」+「签名是
# (targets, title, body, level, page)」，而站内信是写本库、要 db、还必须同步做完。
# 硬塞进来两个函数都得为它开特例，不如让它走一条自己的路（见 notify）。
_CHANNELS = (
    ("bark", bark_push),
    ("web", web_push),
    ("pushplus", pushplus_push),
    ("serverchan", serverchan_push),
    ("webhook", webhook_push),
    ("global_webhook", webhook_push),
    ("email", email_push),
)

# 支持「推送成功即标记已读」的渠道 → Recipients 上保存 (结果键, 学号) 的属性名
_AUTO_READ_ATTRS = {
    "bark": "bark_auto_read",
    "pushplus": "pushplus_auto_read",
    "serverchan": "serverchan_auto_read",
    "webhook": "webhook_auto_read",
}


@dataclass
class Recipients:
    """一次通知的收件人，每个渠道各一份

    存的是纯数据（字符串 / dict / EmailTarget），不含 ORM 对象 —— 后台任务拿到就能直接发，
    不需要再碰数据库会话。
    """

    bark: list[str] = field(default_factory=list)
    # (设备 key, 学号)：用户开启「Bark 推送成功即标记已读」的收件人。
    # 发送完成后只给这些人的对应站内信写 read_at，其他收件人不受影响。
    bark_auto_read: list[tuple[str, str]] = field(default_factory=list)
    web: list[dict] = field(default_factory=list)
    pushplus: list[str] = field(default_factory=list)
    # (token, 学号)：开启「推送成功即标记已读」的 PushPlus 收件人
    pushplus_auto_read: list[tuple[str, str]] = field(default_factory=list)
    serverchan: list[str] = field(default_factory=list)
    # (SendKey, 学号)：开启自动已读的 Server酱收件人
    serverchan_auto_read: list[tuple[str, str]] = field(default_factory=list)
    webhook: list[dict] = field(default_factory=list)
    # (结果键=学号, 学号)：开启自动已读的个人 Webhook 收件人
    webhook_auto_read: list[tuple[str, str]] = field(default_factory=list)
    # 管理员配置的全局 webhook：每个非域外收件人一条目标，携带其档案占位符
    global_webhook: list[dict] = field(default_factory=list)
    email: list[EmailTarget] = field(default_factory=list)
    # 站内信收件人（学号列表）。和上面四个的区别：**这里不看任何开关**，有账号就有。
    # 它也是唯一不交给后台任务的渠道（见 notify），但把学号放这里，
    # 「这次通知实际会落到谁手里」就有了一处准确的答案。
    inbox: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        """所有渠道都没人才算空

        dataclass 默认恒为真，不写这个方法的话 notify() 里的空判断永远不成立，
        没人订阅的事件也会白挂一个后台任务（现在的写法是故意要短路的）。

        遍历 _CHANNELS 而不是手写 or 长链：以后加渠道只改那一处，这里自动跟上，
        不会再出现「忘了往这里补一个 or」那种不报错、不留痕迹的静默失效。
        inbox 单独 or 一次，因为它不在 _CHANNELS 里（见那个常量的说明）。
        """
        return any(getattr(self, attr) for attr, _ in _CHANNELS) or bool(self.inbox)


def recipients(
    db: Session,
    roles: list[str] | None = None,
    only_no: str | None = None,
    exclude_no: str | None = None,
) -> Recipients:
    """查这次通知该发给谁

    必须在请求处理过程中调用：响应发出去之后 get_db 会把会话关掉。
    roles 为空表示不限角色；only_no 只推给某一个人（如办件的申请人）；
    exclude_no 用来把操作人自己排除掉。

    **只有「我自己刚做完的事」才该传 exclude_no** —— 发布通知、发起投票、
    录入成绩，以及「某人的成绩录好了」这种逐人推送：推给自己是纯噪音。

    **待办 / 审批类的一律不传**：提交人自己就在审批人名单里，说明这件确实等着他处理。
    把他排掉，班里只有一个管理员（或只有一个班委）时**就没人收得到待办提醒了** ——
    待办提醒的全部价值就在这一条上。四个办件提交接口（请假 / 证明 / 通行证 /
    信息修改）都按这条口径不传，api/exports.py 的导出申请本来就是这么写的。

    前四个渠道都是「用户配置过才发得出去」，返回空列表是常态；inbox 不看任何开关，
    它返回的才是这次通知**实际会落到谁手里**的名单（角色筛选口径与那几个完全一致）。
    """
    bark_list = bark_targets(db, roles=roles, only_no=only_no, exclude_no=exclude_no)
    pushplus_list = pushplus_targets(
        db, roles=roles, only_no=only_no, exclude_no=exclude_no,
    )
    serverchan_list = serverchan_targets(
        db, roles=roles, only_no=only_no, exclude_no=exclude_no,
    )
    webhook_list = webhook_targets(
        db, roles=roles, only_no=only_no, exclude_no=exclude_no,
    )
    inbox = recipient_nos(db, roles=roles, only_no=only_no, exclude_no=exclude_no)
    return Recipients(
        bark=[target.key for target in bark_list],
        bark_auto_read=[
            (target.key, target.student_no)
            for target in bark_list if target.auto_read
        ],
        web=web_subscriptions(db, roles=roles, only_no=only_no, exclude_no=exclude_no),
        pushplus=[target.token for target in pushplus_list],
        pushplus_auto_read=[
            (target.token, target.student_no)
            for target in pushplus_list if target.auto_read
        ],
        serverchan=[target.key for target in serverchan_list],
        serverchan_auto_read=[
            (target.key, target.student_no)
            for target in serverchan_list if target.auto_read
        ],
        webhook=webhook_list,
        webhook_auto_read=[
            (str(target["student_no"]), str(target["student_no"]))
            for target in webhook_list
            if target.get("auto_read") and target.get("student_no")
        ],
        global_webhook=global_webhook_targets(db, inbox),
        # 邮件那路多一道全局闸门：SMTP 没配齐或管理员关闭全局开关时**连查都不查**。
        # 不光是省一次查询 —— 查出来的地址交给后台任务也发不出去，
        # 白白让人以为「有人会收到」
        email=(
            email_targets(db, roles=roles, only_no=only_no, exclude_no=exclude_no)
            if smtp_enabled() and settings.notify_email_enabled
            else []
        ),
        inbox=inbox,
    )


def notify(
    db: Session, background, targets: Recipients, title: str, body: str,
    level: str = "active", page: str | None = None, topic: str | None = None,
) -> None:
    """把这次通知存档（站内信）并挂推送任务（在请求里用这个）

    推送之所以走后台：发推送要走外网，放在请求里会让接口白白慢几百毫秒。
    **每个渠道各挂各的任务，不能合并成一个循环去跑**：一个渠道挂了
    （对方服务器不回话、DNS 解析卡住）不拖累另一个，也不影响已经返回给用户的响应。
    targets 为空直接跳过，不给没人订阅的事件白跑一趟网络。

    **站内信不走后台，就在这里同步写**（所以第一个参数是 db）：
    后台任务在响应发出去之后才跑，那时 get_db 已经把会话关了；而它只是写本库、
    不碰网络，没有「拖慢接口」的顾虑。先存档再挂推送 —— 存档是必达的，
    推送是「有则更好」，万一下面某个渠道把线程卡很久，库里那份已经在了。

    后台线程里没有 background，请用下面的 deliver_now()。
    """
    if not targets:
        return
    saved = _save_inbox(db, targets, title, body, level, page, topic)
    for attr, send in _CHANNELS:
        target = getattr(targets, attr)
        if attr == "email":
            target = _with_read_urls(target, saved)
        if not target:
            continue
        auto_attr = _AUTO_READ_ATTRS.get(attr)
        if auto_attr:
            background.add_task(
                _deliver_auto_read_task, attr, target, getattr(targets, auto_attr),
                saved, title, body, level, page,
            )
        else:
            background.add_task(send, target, title, body, level, page)


def _push_results_for(
    attr: str, target, title: str, body: str, level: str, page: str | None,
) -> dict[str, bool]:
    """调用对应渠道的逐收件人结果函数（属性按名取，便于测试替换）"""
    if attr == "bark":
        return bark_push_results(target, title, body, level, page)
    if attr == "pushplus":
        return pushplus_push_results(target, title, body, level, page)
    if attr == "serverchan":
        return serverchan_push_results(target, title, body, level, page)
    return webhook_push_results(target, title, body, level, page)


def _mark_auto_read(
    db: Session, saved: dict[str, int], auto_targets: list[tuple[str, str]],
    results: dict[str, bool], channel: str = "",
) -> None:
    """渠道发送成功后，只把开启了开关的收件人对应站内信标为已读。"""
    for key, student_no in auto_targets:
        message_id = saved.get(student_no)
        if not results.get(key) or message_id is None:
            continue
        try:
            mark_read(db, student_no, message_id)
        except Exception as exc:
            db.rollback()
            print(f"[站内信] {channel} 成功后标记已读失败：{exc!r}", flush=True)


def _deliver_auto_read_task(
    attr: str, target, auto_targets: list[tuple[str, str]], saved: dict[str, int],
    title: str, body: str, level: str, page: str | None,
) -> None:
    """后台线程里发送支持自动已读的渠道；成功后用新会话写回站内信状态。"""
    results = _push_results_for(attr, target, title, body, level, page)
    pairs = [
        (key, no) for key, no in auto_targets
        if results.get(key) and no in saved
    ]
    if not pairs:
        return
    db = SessionLocal()
    try:
        _mark_auto_read(db, saved, auto_targets, results, attr)
    finally:
        db.close()


def _save_inbox(
    db: Session, targets: Recipients, title: str, body: str,
    level: str, page: str | None, topic: str | None,
) -> dict[str, int]:
    """写站内信存档，返回 {学号: 消息 id}。**异常必须在这里吞掉**

    它只是「顺手存一份」，不能因为写库失败（SQLite 写锁被长请求占着之类）
    把请假提交、公告发布这些主流程带崩。丢了存档比丢了这个请求好得多，
    所以打印一行日志就够，不往外抛；失败时返回空映射，邮件里就不带已读按钮。
    """
    try:
        return save_messages(
            db, targets.inbox, title, body, level=level, page=page, topic=topic
        )
    except Exception as exc:
        print(f"[站内信] 保存失败：{exc!r}", flush=True)
        return {}


def _with_read_urls(
    targets: list[str | EmailTarget], saved: dict[str, int],
) -> list[str | EmailTarget]:
    """给每个邮件收件人生成「标记为已读」链接

    链接指向一个不需要登录的接口，里面装着这次通知对应的站内信令牌：
    一个邮箱被多个账号共用时，一封邮件要能同时标记那几个人的消息，
    所以是逗号拼接的多个令牌。没配 public_base_url 就生成不了可点的绝对地址，
    此时原样返回，邮件里不出现按钮。
    """
    base = settings.public_base_url.rstrip("/")
    if not base or not saved:
        return targets

    result: list[str | EmailTarget] = []
    for target in targets:
        if not isinstance(target, EmailTarget):
            result.append(target)  # 兼容外部直接塞地址字符串的调用方
            continue
        tokens = [
            read_token(saved[no], no)
            for no in target.student_nos
            if no in saved
        ]
        if not tokens:
            result.append(target)
            continue
        token_param = quote(','.join(tokens), safe="")
        read_url = f"{base}/api/inbox/read-email?tokens={token_param}"
        # 非重要通知的校徽用同一个令牌拼一个唯一地址；重要通知由发送侧忽略它。
        # 开关关闭时不生成，之后即使旧邮件还带着地址，接口也会再检查一次开关。
        open_url = (
            f"{base}/api/inbox/email-open?tokens={token_param}"
            if settings.email_open_auto_read
            else None
        )
        result.append(
            EmailTarget(target.address, target.student_nos, read_url, open_url)
        )
    return result


def deliver_now(
    db: Session, targets: Recipients, title: str, body: str,
    level: str = "active", page: str | None = None, topic: str | None = None,
) -> bool:
    """同步把各渠道发完；返回「有人的渠道是不是都发成功了」

    **只给后台线程用，请求里请用 notify()**：定时任务线程里没有 Starlette 的
    BackgroundTasks（也不该为了发个通知去伪造一个 —— 伪造出来的任务只会挂在内存里
    永远不跑，是静默失效），而且线程本来就该等它跑完。所以这里按顺序直接调各渠道的 push。

    要传 db 的理由和 notify 一样：站内信得同步写。调度线程自己开的那张会话
    （见 scheduler.tick）传进来就行，**不要在这里自开一个** —— 两个连接同时写
    SQLite 会撞「database is locked」。

    各渠道 push 内部都已经吞掉自己的异常（见各 *_service 的模块注释），这里再兜一层：
    一个渠道的代码万一炸了不能拖累后面几个，**更不能把调度线程带崩** ——
    线程一死，此后所有日期的通知都会静默消失。

    targets 为空返回 True（没有任何失败）；调用方若要区分「没人可发」，
    自己先判 `if not targets`。
    """
    if not targets:
        return True
    saved = _save_inbox(db, targets, title, body, level, page, topic)
    ok = True
    for attr, send in _CHANNELS:
        target = getattr(targets, attr)
        if attr == "email":
            target = _with_read_urls(target, saved)
        if not target:
            continue
        try:
            auto_attr = _AUTO_READ_ATTRS.get(attr)
            if auto_attr:
                results = _push_results_for(attr, target, title, body, level, page)
                if attr == "webhook":
                    channel_ok = all(results.values())
                else:
                    channel_ok = all(results.get(key, False) for key in target)
                ok = channel_ok and ok
                auto_targets = getattr(targets, auto_attr)
                if auto_targets:
                    _mark_auto_read(db, saved, auto_targets, results, attr)
            else:
                ok = bool(send(target, title, body, level, page)) and ok
        except Exception as exc:
            print(f"[通知] 后台渠道 {attr} 发送异常：{exc!r}", flush=True)
            ok = False
    return ok
