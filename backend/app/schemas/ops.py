"""运维页的请求/响应结构

运行时配置是一组键值，字段元数据由后端给（services/runtime_config.FIELDS），
前端只按分组渲染，不自己维护一份字段表 —— 加一项配置只需要改后端一处。
"""

from datetime import datetime

from pydantic import BaseModel, Field

from .weather import WeatherNotifyOption


class OpsConfigField(BaseModel):
    key: str
    label: str
    group: str
    kind: str
    """text / int / secret / choice / bool / datetime-hour"""
    help: str = ""
    choices: list[str] = Field(default_factory=list)
    min: int | None = None
    max: int | None = None
    value: str = ""
    """当前生效值；密文项为 ******** """
    source: str = "default"
    """database / environment / default —— 这个值现在是从哪来的"""
    updated_at: datetime | None = None
    updated_by_name: str = ""


class OpsEnvOnly(BaseModel):
    keys: str
    label: str
    reason: str


class OpsVersionInfo(BaseModel):
    app_version: str
    app_name: str


class OpsConfigResponse(BaseModel):
    groups: list[str]
    fields: list[OpsConfigField]
    env_only: list[OpsEnvOnly]
    version: OpsVersionInfo


class OpsConfigUpdate(BaseModel):
    values: dict[str, str | int | None] = Field(default_factory=dict)


class OpsConfigSaved(BaseModel):
    message: str
    changed: list[str]


class UpdateCheckResponse(BaseModel):
    current_version: str
    current_parsed: bool
    """当前版本能不能按语义化解析；False = 开发版，不做新旧判断"""
    latest_version: str = ""
    latest_tag: str = ""
    published_at: str = ""
    release_url: str = ""
    update_available: bool = False
    checked_at: str = ""
    cached: bool = False
    error: str = ""
    """unreachable = 查不到（静默，不弹错误）"""


class NotifyChannelStats(BaseModel):
    """单个通知渠道的全局开关与开启人数统计"""
    enabled: bool
    enabled_users: int
    total_users: int


class NotifyEmailStats(NotifyChannelStats):
    smtp_enabled: bool = False


class NotifyBrowserStats(BaseModel):
    """浏览器通知没有全局开关，只统计开启人数和吊销全部"""
    enabled_users: int
    subscriptions: int
    total_users: int


class NotifyWebhookStats(NotifyChannelStats):
    domains: str = ""
    global_url: str = ""
    global_template: str = ""
    global_headers: str = ""
    default_global_template: str = ""
    placeholders: list[str] = Field(default_factory=list)


class NotifyWeatherDefaults(BaseModel):
    """管理员强制开启天气提醒时使用的默认配置"""
    conditions: list[str] = Field(default_factory=lambda: ["rain"])
    rain_threshold: int = 60
    heat_threshold: int = 35
    cold_threshold: int = 0
    wind_threshold: int = 39
    window: str = "tomorrow"
    quiet_start: int = 22
    quiet_end: int = 7


class NotifyWeatherStats(BaseModel):
    enabled: bool
    enabled_users: int
    total_users: int
    defaults: NotifyWeatherDefaults
    available_conditions: list[WeatherNotifyOption] = Field(default_factory=list)
    windows: list[WeatherNotifyOption] = Field(default_factory=list)


class WeatherForceRequest(NotifyWeatherDefaults):
    """强制开启/关闭所有人的天气提醒；enabled=True 时按其余字段的配置开启未开启者"""
    enabled: bool = True


class NotifySettingsResponse(BaseModel):
    email: NotifyEmailStats
    bark: NotifyChannelStats
    webhook: NotifyWebhookStats
    pushplus: NotifyChannelStats
    serverchan: NotifyChannelStats
    weather: NotifyWeatherStats
    browser: NotifyBrowserStats


class NotifySettingsUpdate(BaseModel):
    email_enabled: bool = True
    bark_enabled: bool = True
    webhook_enabled: bool = True
    pushplus_enabled: bool = True
    serverchan_enabled: bool = True
    weather_enabled: bool = True
    webhook_domains: str = ""
    global_webhook_url: str = ""
    global_webhook_template: str = ""
    global_webhook_headers: str = ""


class EmailForceRequest(BaseModel):
    enabled: bool


class NotifyActionResponse(BaseModel):
    message: str
    affected: int = 0
    users: int = 0
