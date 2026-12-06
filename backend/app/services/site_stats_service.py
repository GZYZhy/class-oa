"""页脚访问量：按小时在内存累计近 31 天，只定期落盘，不逐次访问数据库。

与当前 Docker 部署一样采用单后端进程；JSON 文件随 data/ 备份。
"""
import atexit
import json
import logging
import os
import threading
import time
from pathlib import Path

from ..config import BASE_DIR, parse_site_started_at, settings

logger = logging.getLogger(__name__)


class RollingVisits:
    HOURS = 31 * 24

    def __init__(self, path: Path, clock=time.time):
        self.path = path
        self.clock = clock
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._hours: dict[int, int] = {}
        self._dirty = False
        self._stop = threading.Event()
        self._thread = None

    def _prune(self):
        oldest = int(self.clock() // 3600) - self.HOURS + 1
        expired = [hour for hour in self._hours if hour < oldest]
        for hour in expired:
            del self._hours[hour]
        if expired:
            self._dirty = True

    def load(self):
        try:
            raw = json.loads(self.path.read_text())
            hours = {int(hour): count for hour, count in raw["hours"].items()}
            if any(type(count) is not int or count < 0 for count in hours.values()):
                raise ValueError("访问次数无效")
            with self._lock:
                now = int(self.clock() // 3600)
                self._hours = {hour: count for hour, count in hours.items() if hour <= now}
                self._prune()
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            logger.exception("访问统计文件无法读取，将从本次启动重新累计")

    def record(self):
        # 热路径只做一次加法和加锁，不读写文件、不查询数据库。
        with self._lock:
            hour = int(self.clock() // 3600)
            self._hours[hour] = self._hours.get(hour, 0) + 1
            self._dirty = True

    def total(self):
        with self._lock:
            self._prune()
            return sum(self._hours.values())

    def flush(self):
        # 串行化后台刷新与退出刷新；replace 保证读者不会拿到半份 JSON。
        with self._flush_lock:
            with self._lock:
                self._prune()
                if not self._dirty:
                    return
                payload = json.dumps({"hours": self._hours})
                self._dirty = False
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temp = self.path.with_suffix(".tmp")
                temp.write_text(payload)
                temp.replace(self.path)
            except OSError:
                with self._lock:
                    self._dirty = True
                logger.exception("访问统计暂未保存，将在下次刷新时重试")

    def start(self):
        self.load()
        self._stop.clear()
        def worker():
            while not self._stop.wait(60):
                self.flush()
        self._thread = threading.Thread(target=worker, name="site-visits", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self.flush()


visits = RollingVisits(Path(os.environ.get("SITE_VISITS_FILE", BASE_DIR / "data" / "site-visits.json")))
atexit.register(visits.flush)


def footer_stats():
    start = parse_site_started_at(settings.site_started_at)
    return {
        "uptime_enabled": settings.footer_uptime_enabled,
        "visits_enabled": settings.footer_visits_enabled,
        "started_at": start.timestamp() if start else None,
        "server_time": time.time(),
        "visits": visits.total() if settings.footer_visits_enabled else None,
    }


class VisitCounterMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] == "http"
            and settings.footer_visits_enabled
            and scope["method"] != "OPTIONS"
            and scope["path"].startswith("/api/")
            and scope["path"] not in ("/api/health", "/api/public/footer")
        ):
            visits.record()
        await self.app(scope, receive, send)
