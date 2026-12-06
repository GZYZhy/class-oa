"""访问统计纯内存与落盘回归；不启动服务，不连接真实数据库。"""
from concurrent.futures import ThreadPoolExecutor
import pytest
from app.services.site_stats_service import RollingVisits
from app.config import parse_site_started_at


def test_counter_concurrency_without_per_request_io(tmp_path):
    path = tmp_path / "visits.json"
    counter = RollingVisits(path)
    def record_many(_):
        for _ in range(200):
            counter.record()
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(record_many, range(16)))
    assert counter.total() == 3200
    assert not path.exists()
    counter.flush()
    loaded = RollingVisits(path)
    loaded.load()
    assert loaded.total() == 3200


def test_rolling_window_and_future_buckets(tmp_path):
    now = [1_800_000_000 // 3600 * 3600]
    counter = RollingVisits(tmp_path / "visits.json", clock=lambda: now[0])
    counter.record()
    now[0] += 743 * 3600
    counter.record()
    assert counter.total() == 2
    now[0] += 3600
    assert counter.total() == 1
    counter.flush()
    restored = RollingVisits(counter.path, clock=lambda: now[0])
    restored.load()
    assert restored.total() == 1
    now[0] += 744 * 3600
    assert restored.total() == 0


def test_flush_failure_can_retry(tmp_path):
    parent = tmp_path / "blocked"
    parent.write_text("不能作为目录")
    counter = RollingVisits(parent / "visits.json")
    counter.record()
    counter.flush()
    parent.unlink()
    counter.flush()
    restored = RollingVisits(counter.path)
    restored.load()
    assert restored.total() == 1


def test_start_date_requires_beijing_whole_hour():
    assert parse_site_started_at("") is None
    date = parse_site_started_at("2020-09-01 08:00:00")
    assert date.hour == 8 and date.utcoffset().total_seconds() == 8 * 3600
    for bad in ["not-a-date", "2020-01-01 08:01:00", "2020-01-01T08:00:00+08:00", "2999-01-01 00:00:00"]:
        with pytest.raises(ValueError):
            parse_site_started_at(bad)
