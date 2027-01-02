"""天气：数据源、提醒判断、夜间免打扰、接口权限

    cd backend && python -m pytest tests/test_weather.py -q

天气这条线有几块最容易出问题：

1. **配置状态**：经纬度没配 / 填错 / 正常，首页要给出不同的占位，而且
   「没配」时绝不能去外呼。
2. **判断口径**：降雨看概率阈值、雪和雷暴看天气代码、高温/低温/大风看日级数据；
   关注时段是今天 / 明天 / 未来 24 小时，跨零点必须算对。
3. **两个数据源**：Open-Meteo 与和风要归一化成同一套结构；和风的图标代码
   要能正确折成「雪 / 雷暴」；官方预警只由和风提供。
4. **夜间免打扰**：一个时段管两件事 —— 不推送，且这段时间里的降水/降雪/雷暴
   不计入判断（原先还有个独立的「忽略夜间天气」开关，已合并）。
5. **隐私边界**：首页天气是公开的；个人提醒设置必须登录，改别人的设置不可能
   （接口按当前登录人取学号，不接受请求体里的学号）。
"""
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import Base
from app.models import WeatherBannerSettings, WeatherNotifySettings
from app.schemas import WeatherBannerSettingsUpdate
from app.services import weather_notify_service as wn
from app.services import weather_service as ws

PW = "initpass123"
ADMIN = "2024000001"
ADMIN_PW = "010001"
STUDENT = "2024000002"


# ---------------------------------------------------------------- 纯逻辑


def _forecast():
    """一份覆盖所有判断分支的假预报：今天和明天各一天"""
    hourly = []
    for day, rows in (
        ("2026-10-25", [
            ("08:00", 20, 0),   # 晴
            ("09:00", 80, 61),  # 小雨
            ("10:00", 30, 95),  # 雷阵雨
            ("11:00", 10, 71),  # 小雪
        ]),
        ("2026-10-26", [
            ("09:00", 90, 61),  # 明天也有雨
        ]),
    ):
        for clock, pop, code in rows:
            text, icon = ws.weather_text(code)
            hourly.append({
                "time": f"{day}T{clock}", "temp": 18, "pop": pop,
                "code": code, "text": text, "icon": icon,
            })
    return {
        "current": {
            "temp": 18, "feels_like": 17, "code": 0, "text": "晴",
            "icon": "Sunny", "updated_at": "2026-10-25T08:00",
        },
        "hourly": hourly,
        "days": [
            {"date": "2026-10-25", "code": 61, "text": "小雨", "icon": "Drizzling",
             "high": 36, "low": 10, "pop": 80, "rain_mm": 3.2, "wind_kmh": 20},
            {"date": "2026-10-26", "code": 71, "text": "小雪", "icon": "Cloudy",
             "high": 25, "low": -3, "pop": 90, "rain_mm": 1.0, "wind_kmh": 45},
        ],
    }


def _rule(**overrides):
    row = wn._default_notify_row(STUDENT)
    for key, value in overrides.items():
        setattr(row, key, value)
    return row


@pytest.fixture(autouse=True)
def _clear_weather_cache():
    ws.reset_cache()
    yield
    ws.reset_cache()


def test_config_state_distinguishes_unconfigured_and_invalid(monkeypatch):
    monkeypatch.setattr(settings, "weather_lat", "")
    monkeypatch.setattr(settings, "weather_lon", "")
    assert ws.state_of() == "unconfigured"
    assert ws.enabled() is False

    # 只填一个也算 invalid：半套坐标不该悄悄按 0 处理
    monkeypatch.setattr(settings, "weather_lat", "39.9")
    assert ws.state_of() == "invalid"

    monkeypatch.setattr(settings, "weather_lon", "abc")
    assert ws.state_of() == "invalid"

    monkeypatch.setattr(settings, "weather_lon", "116.2")
    assert ws.state_of() == "ok"
    assert ws.enabled() is True


def test_current_never_calls_out_when_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "weather_lat", "")
    monkeypatch.setattr(settings, "weather_lon", "")

    def boom(*_args, **_kwargs):
        raise AssertionError("没配坐标时不应该外呼")

    monkeypatch.setattr(ws, "_fetch", boom)
    data = ws.current()
    # 前端靠 state 判断，不要求这里带 hourly；关键是没去外呼
    assert data["state"] == "unconfigured"


def test_current_returns_error_instead_of_raising(monkeypatch):
    monkeypatch.setattr(settings, "weather_lat", "39.9")
    monkeypatch.setattr(settings, "weather_lon", "116.2")
    monkeypatch.setattr(settings, "weather_site_url", "https://example.com/weather")

    def fail(*_args, **_kwargs):
        raise TimeoutError("上游超时")

    monkeypatch.setattr(ws, "_fetch", fail)
    data = ws.current()
    assert data["state"] == "error"
    assert data["site_url"] == "https://example.com/weather"


def test_current_ok_slims_hourly_and_keeps_tomorrow(monkeypatch):
    monkeypatch.setattr(settings, "weather_lat", "39.9")
    monkeypatch.setattr(settings, "weather_lon", "116.2")
    monkeypatch.setattr(ws, "_fetch", lambda lat, lon: _forecast())

    # 固定「现在」为 07:30：否则测试在 09:00 之后跑会跳过 08:00 那条，
    # 条数随执行时刻变化。这里断的是裁剪逻辑，不该看钟。
    class _FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 10, 25, 7, 30)

    monkeypatch.setattr(ws, "datetime", _FixedDateTime)
    data = ws.current()
    assert data["state"] == "ok"
    assert data["temp"] == 18 and data["feels_like"] == 17
    # 首页「最低 / 最高」来自今天那条日级数据，不能只有明天有
    assert (data["low"], data["high"]) == (10, 36)
    assert data["tomorrow"]["date"] == "2026-10-26"
    assert (data["tomorrow"]["low"], data["tomorrow"]["high"]) == (-3, 25)
    assert len(data["hourly"]) == 5  # 假数据一共 5 条，不超过 12
    assert all(len(item["time"]) == 5 for item in data["hourly"])


def test_current_tolerates_missing_daily_data(monkeypatch):
    """日级数组缺失时 low/high 是 None，接口不炸，前端那一行整行不显示"""
    monkeypatch.setattr(settings, "weather_lat", "39.9")
    monkeypatch.setattr(settings, "weather_lon", "116.2")
    monkeypatch.setattr(ws, "_fetch", lambda lat, lon: {
        "current": {"temp": 18, "feels_like": 17, "code": 0,
                    "text": "晴", "icon": "Sunny", "updated_at": ""},
        "hourly": [],
        "days": [],
    })
    data = ws.current()
    assert data["state"] == "ok"
    assert data["low"] is None and data["high"] is None
    assert data["tomorrow"] is None


def test_place_comes_from_admin_settings(tmp_path, monkeypatch):
    """地点/显示名读管理员配置（weather_banner_settings），不再读 env"""
    engine = create_engine(f"sqlite:///{tmp_path / 'weather.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        db.add(WeatherBannerSettings(
            id=1, name="测试地点", lat=39.9, lng=116.2,
            site_url="https://example.com/weather", notify_interval_minutes=180,
            enabled=False, conditions="", window="today",
        ))
        db.commit()
        monkeypatch.setattr(ws, "_fetch", lambda lat, lon: _forecast())
        ws.reset_cache()
        data = ws.current(db)
        assert data["state"] == "ok"
        assert data["name"] == "测试地点"
        assert data["site_url"] == "https://example.com/weather"
        assert wn.interval_minutes(db) == 180
        assert (data["low"], data["high"]) == (10, 36)

        # 只填一个坐标：invalid；两个都清空：unconfigured
        row = db.get(WeatherBannerSettings, 1)
        row.lng = None
        db.commit()
        ws.reset_cache()
        assert ws.current(db)["state"] == "invalid"

        row.lat = None
        db.commit()
        ws.reset_cache()
        assert ws.current(db)["state"] == "unconfigured"
    finally:
        db.close()


def test_put_banner_persists_place(tmp_path):
    """管理员保存时把地点三项写进单行表，供天气服务和横幅共用"""
    engine = create_engine(f"sqlite:///{tmp_path / 'weather_set.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        wn.put_banner(db, WeatherBannerSettingsUpdate(
            name="示例大学", lat=39.9273, lng=116.1998,
            site_url="https://example.com/weather", notify_interval_minutes=12,
            enabled=False, window="today",
        ))
        row = db.get(WeatherBannerSettings, 1)
        assert (row.name, row.lat, row.lng) == ("示例大学", 39.9273, 116.1998)
        assert (row.site_url, row.notify_interval_minutes) == (
            "https://example.com/weather", 12,
        )
    finally:
        db.close()


def test_parse_conditions_drops_unknown_and_dedupes():
    assert wn.parse_conditions(None) == []
    assert wn.parse_conditions("不是 JSON") == []
    assert wn.parse_conditions('["rain","bogus","rain","snow"]') == ["rain", "snow"]
    assert wn.parse_conditions(["rain", "bogus"]) == ["rain"]


def test_rain_uses_probability_threshold_and_reports_peak():
    data = _forecast()
    row = _rule(window="today", conditions=wn.dump_conditions(["rain"]), rain_threshold=70)
    hits, date_key = wn.evaluate(data, row, datetime(2026, 10, 25, 8, 0))
    assert date_key == "2026-10-25"
    assert [h["code"] for h in hits] == ["rain"]
    assert "80%" in hits[0]["detail"]


def test_all_conditions_cross_the_today_and_tomorrow_windows():
    data = _forecast()
    row = _rule(
        window="next24h",
        conditions=wn.dump_conditions(["rain", "snow", "storm", "heat", "cold", "wind"]),
    )
    hits, _ = wn.evaluate(data, row, datetime(2026, 10, 25, 8, 0))
    assert [h["code"] for h in hits] == ["rain", "snow", "storm", "heat", "cold", "wind"]
    # 时段只写在整句标题里一次，每条的 title 只管「是什么」（见 _join_titles）；
    # 详情里也不再重复，避免横幅折行
    assert all("未来 24 小时" not in h["detail"] for h in hits)
    assert all("未来 24 小时" not in h["title"] for h in hits)
    title = wn._join_titles(hits, "next24h")
    assert title.count("未来 24 小时") == 1, title
    assert title.startswith("未来 24 小时可能有雨、有降雪"), title

    # 明天窗口只能看明天的日期，今天的高温不能算进来
    row.window = "tomorrow"
    hits, date_key = wn.evaluate(data, row, datetime(2026, 10, 25, 8, 0))
    assert date_key == "2026-10-26"
    codes = [h["code"] for h in hits]
    assert "rain" in codes and "cold" in codes and "wind" in codes
    assert "heat" not in codes
    # 明天窗口的详情仍保留「明天」，和以前逐字一致
    assert all(h["detail"].startswith("明天") for h in hits)


def test_night_quiet_window_filters_hourly_conditions():
    """夜间免打扰时段里的降水/降雪不计入；把时段关掉（起止相等）就照常计入"""
    data = {
        "hourly": [
            {"time": "2026-10-25T23:00", "temp": 5, "pop": 90, "code": 61,
             "text": "小雨", "icon": "Drizzling"},
            {"time": "2026-10-26T02:00", "temp": -1, "pop": 90, "code": 71,
             "text": "小雪", "icon": "Cloudy"},
        ],
        "days": [
            {"date": "2026-10-25", "high": 20, "low": 10, "wind_kmh": 10},
            {"date": "2026-10-26", "high": 20, "low": 10, "wind_kmh": 10},
        ],
    }
    now = datetime(2026, 10, 25, 21, 0)
    row = _rule(window="next24h", conditions=wn.dump_conditions(["rain", "snow"]))

    # 默认 22–7：23:00 和 02:00 都在里头
    assert wn.evaluate(data, row, now)[0] == []

    # 关掉免打扰（起止相同）= 不再过滤，两件都算
    row.quiet_start = row.quiet_end = 0
    hits, _ = wn.evaluate(data, row, now)
    assert [h["code"] for h in hits] == ["rain", "snow"]

    # 自定义时段也要按各自设置走：1–5 点不覆盖 23:00，但覆盖 02:00
    row.quiet_start, row.quiet_end = 1, 5
    hits, _ = wn.evaluate(data, row, now)
    assert [h["code"] for h in hits] == ["rain"]


def test_official_alerts_are_a_condition_of_their_own():
    """官方预警：和风数据源才有的 alerts，不受夜间时段影响（没有「几点发生」）

    等级要翻成中文（颜色码/英文严重程度 → 黄色/橙色），正文里不许再出现
    「（moderate）」这种英文码，也不许把标题重复一遍。
    """
    data = _forecast()
    data["alerts"] = [
        {
            "id": "101", "title": "示例市气象台发布暴雨橙色预警",
            "type": "暴雨", "severity": "Severe", "severity_color": "orange",
            "sender": "示例市气象台",
            "text": "示例市气象台2026年11月04日22时00分发布暴雨橙色预警信号：预计未来 3 小时降雨量将达 50 毫米以上",
        },
    ]
    row = _rule(window="today", conditions=wn.dump_conditions(["alert"]))
    row.quiet_start, row.quiet_end = 0, 23   # 全天都算夜里，预警照样要提醒

    hits, _ = wn.evaluate(data, row, datetime(2026, 10, 25, 8, 0))
    assert [h["code"] for h in hits] == ["alert"]
    assert hits[0]["title"] == "暴雨橙色预警"
    assert hits[0]["alert_id"] == "101"
    assert hits[0]["alert_color"] == "orange"
    # 正文：发布单位 + 去掉重复开头后的内容；英文等级码不能露出来
    assert hits[0]["detail"].startswith("示例市气象台：")
    assert "预计未来 3 小时降雨量将达 50 毫米以上" in hits[0]["detail"]
    assert "发布暴雨橙色预警信号" not in hits[0]["detail"]
    assert "Severe" not in hits[0]["detail"] and "moderate" not in hits[0]["detail"]


def test_banner_title_writes_the_window_only_once(tmp_path):
    """横幅标题里「未来 24 小时」只出现一次

    线上出现过「未来 24 小时可能有雨、未来 24 小时有降雪、未来 24 小时低温」——
    每条命中各自带时段前缀，拼起来就重复三遍。时段属于整句，只写在最前面。
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'banner_title.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        db.add(WeatherBannerSettings(
            id=1, enabled=True,
            conditions=wn.dump_conditions(["rain", "snow", "cold"]),
            window="next24h", quiet_start=0, quiet_end=0,
        ))
        db.commit()
        state = wn.banner_state(db, _forecast(), datetime(2026, 10, 25, 8, 0))
        assert state["active"] is True
        assert state["title"].count("未来 24 小时") == 1, state["title"]
        assert state["title"].startswith("未来 24 小时可能有雨、有降雪"), state["title"]
        # 详情里也不该再带时段（否则每条都会折行）
        assert all("未来 24 小时" not in line for line in state["lines"])
    finally:
        db.close()


def test_banner_uses_the_strongest_alert_color(tmp_path):
    """首页横幅有预警时用预警色；多条预警取最高一档"""
    engine = create_engine(f"sqlite:///{tmp_path / 'banner_color.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        db.add(WeatherBannerSettings(
            id=1, enabled=True, conditions='["alert"]', window="today",
            quiet_start=0, quiet_end=0,
        ))
        db.commit()
        data = _forecast()
        data["alerts"] = [
            {"id": "1", "type": "大雾", "severity_color": "yellow",
             "sender": "示例市气象台", "text": "预计有大雾。"},
            {"id": "2", "type": "暴雨", "severity_color": "red",
             "sender": "示例市气象台", "text": "预计有暴雨。"},
        ]
        state = wn.banner_state(db, data, datetime(2026, 10, 25, 8, 0))
        assert state["active"] is True
        assert state["alert_color"] == "red"
    finally:
        db.close()


def test_same_alert_from_two_agencies_is_merged():
    """区、市两级对同一件事各发一条：标题只出现一次，正文只留最新那条

    线上横幅出现过「大雾预警、大雾预警」开头、下面两段几乎一样的话，
    就是这对数据没合并。
    """
    data = _forecast()
    data["alerts"] = [
        {
            "id": "101", "type": "大雾", "severity_color": "yellow",
            "sender": "石景山区气象台", "pub_time": "2026-11-04T22:10+08:00",
            "text": "石景山区气象台04日22时10分发布大雾黄色预警，预计，当前至5日早晨石景山区有大雾天气，能见度小于1000米，请注意防范。",
        },
        {
            "id": "102", "type": "大雾", "severity_color": "yellow",
            "sender": "北京市气象台", "pub_time": "2026-11-04T22:20+08:00",
            "text": "北京市气象台04日22时20分发布大雾黄色预警信号：预计，5日早晨我市有大雾天气，能见度小于1000米。",
        },
    ]
    row = _rule(window="today", conditions=wn.dump_conditions(["alert"]))
    hits, _ = wn.evaluate(data, row, datetime(2026, 11, 4, 23, 0))

    assert len(hits) == 1, "同一件事只提一次"
    assert hits[0]["title"] == "大雾黄色预警"
    # 留的是发布更晚的市气象台那条
    assert hits[0]["alert_id"] == "102"
    assert hits[0]["detail"].startswith("北京市气象台：")
    assert "大雾黄色预警" not in hits[0]["detail"], "正文里不再重复标题"
    assert "发布" not in hits[0]["detail"][:6], "开头的「某台某时发布」也砍掉"


def test_interval_minutes_defaults_clamps_and_accepts_the_legacy_env(monkeypatch):
    """巡检间隔：默认 10 分钟、范围 1–1440；老的小时变量还能读（×60）"""
    monkeypatch.delenv("WEATHER_NOTIFY_INTERVAL_MINUTES", raising=False)
    monkeypatch.delenv("WEATHER_NOTIFY_INTERVAL_HOURS", raising=False)
    assert wn.interval_minutes() == 10

    monkeypatch.setenv("WEATHER_NOTIFY_INTERVAL_MINUTES", "1")
    assert wn.interval_minutes() == 1

    monkeypatch.setenv("WEATHER_NOTIFY_INTERVAL_MINUTES", "99999")
    assert wn.interval_minutes() == 1440, "上限 24 小时"

    monkeypatch.setenv("WEATHER_NOTIFY_INTERVAL_MINUTES", "不是数字")
    assert wn.interval_minutes() == 10, "脏值回默认，不能变成 1 分钟"

    monkeypatch.delenv("WEATHER_NOTIFY_INTERVAL_MINUTES")
    monkeypatch.setenv("WEATHER_NOTIFY_INTERVAL_HOURS", "0.5")
    assert wn.interval_minutes() == 30, "老配置按小时读，换算成分钟"


def test_cache_ttl_follows_the_interval(tmp_path):
    """缓存时长跟着巡检间隔缩：配 1 分钟就每分钟真的外呼一次，最长仍 10 分钟"""
    engine = create_engine(f"sqlite:///{tmp_path / 'ttl.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        db.add(WeatherBannerSettings(id=1, notify_interval_minutes=1))
        db.commit()
        assert ws._ttl_seconds(db) == 60

        row = db.get(WeatherBannerSettings, 1)
        row.notify_interval_minutes = 5
        db.commit()
        assert ws._ttl_seconds(db) == 300

        row.notify_interval_minutes = 60
        db.commit()
        assert ws._ttl_seconds(db) == 600, "再长也不超过 10 分钟"
    finally:
        db.close()


def test_qweather_normalizes_forecast_and_alerts(monkeypatch):
    """和风的图标代码要折算成「雪 / 雷暴」；预警接口取消掉的那条不提醒"""
    payloads = {
        "/v7/weather/now": {"code": "200", "now": {
            "obsTime": "2026-11-05T09:00+08:00", "temp": "12", "feelsLike": "10",
            "icon": "101", "text": "多云",
        }},
        "/v7/weather/24h": {"code": "200", "hourly": [
            {"fxTime": "2026-11-05T10:00+08:00", "temp": "13", "icon": "305",
             "text": "小雨", "pop": "70"},
            {"fxTime": "2026-11-05T11:00+08:00", "temp": "13", "icon": "302",
             "text": "雷阵雨", "pop": "80"},
            {"fxTime": "2026-11-05T12:00+08:00", "temp": "1", "icon": "400",
             "text": "小雪", "pop": "90"},
        ]},
        "/v7/weather/3d": {"code": "200", "daily": [
            {"fxDate": "2026-11-05", "tempMax": "15", "tempMin": "5",
             "iconDay": "305", "textDay": "小雨",
             "windSpeedDay": "45", "precip": "3.2"},
        ]},
        "/weatheralert/v1/current/39.9000/116.2000": {"metadata": {"zeroResult": False}, "alerts": [
            {"id": "101", "headline": "示例市气象台发布暴雨橙色预警",
             "senderName": "示例市气象台",
             "eventType": {"name": "暴雨"}, "severity": "Severe",
             "color": {"code": "orange"}, "description": "预计未来 3 小时降雨量将达 50 毫米以上",
             "issuedTime": "2026-11-05T08:00Z", "effectiveTime": "2026-11-05T08:00Z",
             "expireTime": "2026-11-05T11:00Z", "messageType": {"code": "alert"}},
            {"id": "102", "headline": "已取消的预警", "messageType": {"code": "cancel"}},
        ]},
    }

    class _Resp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    calls = []

    def fake_get(url, headers=None, params=None, timeout=None):
        # url = https://host/path → 取 /path
        path = "/" + url.split("//", 1)[1].split("/", 1)[1]
        calls.append((path, headers or {}, params or {}))
        assert headers == {"X-QW-Api-Key": "key"}, "Key 要走请求头，不能拼进 URL"
        assert "key" not in (params or {}), "Key 不能再出现在 query 里"
        return _Resp(payloads[path])

    monkeypatch.setattr(ws.requests, "get", fake_get)
    data = ws._fetch_qweather(39.9, 116.2, "key", "devapi.qweather.com")

    assert data["source"] == "qweather" and data["source_label"] == "和风天气"
    assert data["current"]["temp"] == 12
    assert data["current"]["icon"] == "PartlyCloudy"
    assert [item["pop"] for item in data["hourly"]] == [70, 80, 90]
    assert data["hourly"][0]["time"] == "2026-11-05T10:00", "带时区的时间要截成内部格式"
    assert ws.is_storm(data["hourly"][1]["code"]), "302 是雷阵雨"
    assert ws.is_snow(data["hourly"][2]["code"]), "400 是小雪"
    assert data["days"][0]["high"] == 15 and data["days"][0]["wind_kmh"] == 45
    assert [alert["id"] for alert in data["alerts"]] == ["101"]
    assert data["alerts"][0]["type"] == "暴雨" and data["alerts"][0]["severity_color"] == "orange"
    assert data["alerts"][0]["sender"] == "示例市气象台"
    assert ws.alert_level(data["alerts"][0]) == "橙色", "颜色码要翻成中文等级"
    assert any(path.startswith("/weatheralert/v1/current/") for path, _, _ in calls), \
        "预警走新版 v1 接口，v7 已被和风下线"


def test_quiet_hours_handle_midnight():
    row = _rule(quiet_start=22, quiet_end=7)
    assert wn.in_quiet_hours(row, datetime(2026, 10, 25, 23, 0)) is True
    assert wn.in_quiet_hours(row, datetime(2026, 10, 25, 6, 59)) is True
    assert wn.in_quiet_hours(row, datetime(2026, 10, 25, 7, 0)) is False
    assert wn.in_quiet_hours(row, datetime(2026, 10, 25, 12, 0)) is False

    row.quiet_start = row.quiet_end = 12
    assert wn.in_quiet_hours(row, datetime(2026, 10, 25, 12, 0)) is False


# ---------------------------------------------------------------- 接口


def _world(backend, db_name="weather.db"):
    b = backend(db=db_name, BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200
    r = b.client.post("/api/students", json={
        "student_no": ADMIN, "name": "甲", "id_card": "110101200501010001",
    })
    assert r.status_code < 300, r.text
    r = b.client.post("/api/students", json={
        "student_no": STUDENT, "name": "乙", "id_card": "110101200501010002",
    })
    assert r.status_code < 300, r.text
    assert b.client.post("/api/setup/finish", json={
        "admin_student_no": ADMIN
    }).status_code == 200
    b.logout()
    return b


@pytest.fixture
def wb(backend):
    return _world(backend)


def test_weather_tables_are_created_and_public_card_degrades_to_placeholder(wb):
    assert wb.rows(
        "SELECT COUNT(*) FROM sqlite_master WHERE name = 'weather_notify_settings'"
    )[0][0] == 1
    assert wb.rows(
        "SELECT COUNT(*) FROM sqlite_master WHERE name = 'weather_banner_settings'"
    )[0][0] == 1

    # 游客也能看首页天气；测试环境把经纬度清空了，所以是 unconfigured
    r = wb.client.get("/api/weather")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["state"] == "unconfigured"
    assert data["banner"] == {"active": False}


def test_notify_settings_require_login_and_are_personal(wb):
    assert wb.client.get("/api/weather/notify").status_code == 401
    assert wb.client.put("/api/weather/notify", json={"enabled": True}).status_code == 401

    assert wb.login(student_no=STUDENT, password="010002").status_code == 200
    default = wb.client.get("/api/weather/notify").json()
    assert default["enabled"] is False
    assert default["conditions"] == ["rain"]
    assert default["window"] == "tomorrow"
    assert default["quiet_start"] == 22 and default["quiet_end"] == 7
    assert default["source_label"] == "Open-Meteo"
    # 中文标签由后端下发，前端不另写一份
    assert {item["code"] for item in default["available_conditions"]} >= {
        "rain", "snow", "storm", "heat", "cold", "wind", "alert",
    }

    r = wb.client.put("/api/weather/notify", json={
        "enabled": True,
        "conditions": ["rain", "bogus", "snow"],
        "rain_threshold": 999,
        "heat_threshold": -5,
        "cold_threshold": 99,
        "wind_threshold": 0,
        "window": "不存在的时段",
        "quiet_start": 99,
        "quiet_end": -1,
    })
    assert r.status_code == 200, r.text
    saved = wb.client.get("/api/weather/notify").json()
    assert saved["enabled"] is True
    assert saved["conditions"] == ["rain", "snow"]
    assert saved["rain_threshold"] == 100      # 夹到 10–100
    assert saved["heat_threshold"] == 20       # 夹到 20–45
    assert saved["cold_threshold"] == 15       # 夹到 -40–15
    assert saved["wind_threshold"] == 10       # 夹到 10–120
    assert saved["window"] == "tomorrow"       # 非法值回默认
    assert saved["quiet_start"] == 23 and saved["quiet_end"] == 0


def test_banner_settings_are_admin_only_and_persist(wb):
    assert wb.login(student_no=STUDENT, password="010002").status_code == 200
    assert wb.client.get("/api/admin/weather-banner").status_code == 403
    assert wb.client.put("/api/admin/weather-banner", json={"enabled": True}).status_code == 403

    wb.logout()
    assert wb.login(student_no=ADMIN, password=ADMIN_PW).status_code == 200
    default = wb.client.get("/api/admin/weather-banner").json()
    assert default["enabled"] is False
    assert default["name"] == ""
    assert default["lat"] is None and default["lng"] is None
    assert default["site_url"] == ""
    assert default["notify_interval_minutes"] == 10, "默认 10 分钟一次"
    assert default["window"] == "today"
    assert default["source"] == "open_meteo" and default["source_label"] == "Open-Meteo"
    assert default["qweather_key_set"] is False
    assert default["quiet_start"] == 22 and default["quiet_end"] == 7
    assert default["preview_active"] is False  # 没配坐标，取不到预报就不显示

    # 坐标必须成对、范围合法；校验在保存前完成，不会去外呼
    r = wb.client.put("/api/admin/weather-banner", json={"lat": 39.9})
    assert r.status_code == 400
    r = wb.client.put("/api/admin/weather-banner", json={"lat": 91, "lng": 116})
    assert r.status_code == 400
    r = wb.client.put("/api/admin/weather-banner", json={"lat": 39.9, "lng": 181})
    assert r.status_code == 400
    r = wb.client.put("/api/admin/weather-banner", json={"site_url": "www.qweather.com"})
    assert r.status_code == 400
    # 间隔 1–1440 分钟
    r = wb.client.put("/api/admin/weather-banner", json={"notify_interval_minutes": 0})
    assert r.status_code == 400
    r = wb.client.put("/api/admin/weather-banner", json={"notify_interval_minutes": 1441})
    assert r.status_code == 400

    # 数据源只能是这两档；选了和风却不给 Key 要当场拒，不能静默退回 Open-Meteo
    r = wb.client.put("/api/admin/weather-banner", json={"source": "bogus"})
    assert r.status_code == 400
    r = wb.client.put("/api/admin/weather-banner", json={"source": "qweather"})
    assert r.status_code == 400

    r = wb.client.put("/api/admin/weather-banner", json={
        "name": "示例大学",
        "site_url": "https://www.qweather.com/weather/shijingshan-101011000.html",
        "notify_interval_minutes": 1440,
        "enabled": True,
        "conditions": ["rain", "heat"],
        "rain_threshold": 75,
        "heat_threshold": 33,
        "cold_threshold": 0,
        "wind_threshold": 39,
        "window": "today",
        "quiet_start": 23,
        "quiet_end": 6,
    })
    assert r.status_code == 200, r.text
    saved = wb.client.get("/api/admin/weather-banner").json()
    assert saved["name"] == "示例大学"
    assert saved["site_url"] == "https://www.qweather.com/weather/shijingshan-101011000.html"
    assert saved["notify_interval_minutes"] == 1440
    assert saved["enabled"] is True
    assert saved["conditions"] == ["rain", "heat"]
    assert saved["rain_threshold"] == 75
    assert saved["heat_threshold"] == 33
    assert saved["window"] == "today"
    assert saved["quiet_start"] == 23 and saved["quiet_end"] == 6

    # 切到和风：Key 存下来、Host 去掉协议和末尾斜杠
    r = wb.client.put("/api/admin/weather-banner", json={
        "name": "示例大学",
        "source": "qweather",
        "qweather_key": "test-key",
        "qweather_host": "https://abc.re.qweatherapi.com/",
        "notify_interval_minutes": 5,
        "enabled": False,
    })
    assert r.status_code == 200, r.text
    saved = wb.client.get("/api/admin/weather-banner").json()
    assert saved["source"] == "qweather" and saved["source_label"] == "和风天气"
    assert saved["qweather_key_set"] is True
    assert saved["qweather_host"] == "abc.re.qweatherapi.com"
    assert saved["notify_interval_minutes"] == 5

def test_notification_key_is_stable_across_sources_and_alerts():
    """预报去重不能被「带不带官方预警」或数据源切换带跑

    和风超时会回退 Open-Meteo：一个有 alert、一个没有。旧实现把 codes
    直接拼进 key，两者来回翻，同一件事一小时推三次。
    """
    rain = {"code": "rain", "title": "明天可能有雨", "detail": "…"}
    cold = {"code": "cold", "title": "明天低温", "detail": "…"}
    alert = {"code": "alert", "alert_id": "101", "title": "大雾黄色预警", "detail": "…"}

    plain = wn._notification_key([rain, cold], "tomorrow", "2026-11-08")
    with_alert = wn._notification_key([rain, cold, alert], "tomorrow", "2026-11-08")
    assert plain == with_alert == "tomorrow:2026-11-08:forecast"

    # 只订阅官方预警时，新预警 id 才应该算新事件
    a = wn._notification_key([alert], "today", "2026-11-08")
    b = wn._notification_key([{**alert, "alert_id": "102"}], "today", "2026-11-08")
    assert a != b
    assert a.startswith("today:2026-11-08:alert:")



def test_run_once_respects_global_weather_switch(tmp_path, monkeypatch):
    """管理员关闭天气提醒全局开关后，巡检不再取预报也不发送"""
    engine = create_engine(f"sqlite:///{tmp_path / 'weather_switch.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        row = wn._default_notify_row("2024000001")
        row.enabled = True
        db.add(row)
        db.commit()
        monkeypatch.setattr(settings, "notify_weather_enabled", False)
        called = {"forecast": False}

        def fake_forecast(_db):
            called["forecast"] = True
            return _forecast()

        monkeypatch.setattr(wn.weather_service, "forecast", fake_forecast)
        assert wn.run_once(db, datetime(2026, 10, 25, 8, 0)) == 0
        assert called["forecast"] is False
    finally:
        db.close()
