# API · 天气

[返回 API 总览](api) · 3 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 当前天气（首页卡片 + 广播横幅）

```http
GET /api/weather
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 我的天气提醒设置

```http
GET /api/weather/notify
```

**访问条件：** 需登录

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`WeatherNotifySettingsResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `enabled` | boolean | 是 | — |
| `available` | boolean | 否 | 默认：`true` |
| `conditions` | string[] | 是 | — |
| `rain_threshold` | integer | 是 | — |
| `heat_threshold` | integer | 是 | — |
| `cold_threshold` | integer | 是 | — |
| `wind_threshold` | integer | 是 | — |
| `window` | string | 是 | — |
| `quiet_start` | integer | 是 | — |
| `quiet_end` | integer | 是 | — |
| `source_label` | string | 否 | 默认：`""` |
| `available_conditions` | WeatherNotifyOption[] | 否 | — |
| `available_conditions[].code` | string | 是 | — |
| `available_conditions[].label` | string | 是 | — |
| `windows` | WeatherNotifyOption[] | 否 | — |
| `windows[].code` | string | 是 | — |
| `windows[].label` | string | 是 | — |

[通用认证与错误处理](api)

---

## 保存我的天气提醒设置

```http
PUT /api/weather/notify
```

**访问条件：** 需登录

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`WeatherNotifySettingsUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `enabled` | boolean | 否 | 默认：`false` |
| `conditions` | string[] | 否 | — |
| `rain_threshold` | integer | 否 | 默认：`60` |
| `heat_threshold` | integer | 否 | 默认：`35` |
| `cold_threshold` | integer | 否 | 默认：`0` |
| `wind_threshold` | integer | 否 | 默认：`39` |
| `window` | string | 否 | 默认：`"tomorrow"` |
| `quiet_start` | integer | 否 | 默认：`22` |
| `quiet_end` | integer | 否 | 默认：`7` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
