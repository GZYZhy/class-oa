# API · 日程

[返回 API 总览](api) · 27 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## List Schedules

```http
GET /api/schedules
```

**访问条件：** 需登录；需绑定学生档案

查询当前学生在指定日期范围内的日程（已展开重复日程）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `start_date` | query | 是 | string (date) | 开始日期 |
| `end_date` | query | 是 | string (date) | 结束日期 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].template_id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].event_type` | string | 否 | 默认：`""` |
| `[].location` | string | 否 | 默认：`""` |
| `[].lat` | number / null | 否 | — |
| `[].lng` | number / null | 否 | — |
| `[].description` | string | 否 | 默认：`""` |
| `[].related_items` | ScheduleRelatedItem[] | 否 | — |
| `[].related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `[].related_items[].id` | integer | 是 | 须大于：`0.0` |
| `[].start_time` | string (date-time) | 是 | — |
| `[].end_time` | string (date-time) | 是 | — |
| `[].all_day` | boolean | 否 | 默认：`false` |
| `[].repeat_type` | string | 否 | 默认：`"none"` |
| `[].repeat_end_date` | string (date) / null | 否 | — |
| `[].notify_enabled` | boolean | 否 | 默认：`false` |
| `[].notify_minutes_before` | integer | 否 | 默认：`10` |
| `[].source_type` | string | 否 | 默认：`"personal"` |
| `[].source_batch_id` | integer / null | 否 | — |
| `[].share_count` | integer | 否 | 默认：`1` |
| `[].instance_date` | string (date) | 是 | — |
| `[].checkin` | ScheduleCheckinResult / null | 否 | — |
| `[].checkin.id` | integer | 否 | 默认：`0` |
| `[].checkin.code` | string | 否 | 默认：`""` |
| `[].checkin.link` | string | 否 | 默认：`""` |
| `[].checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Create Schedule

```http
POST /api/schedules
```

**访问条件：** 需登录；需绑定学生档案

新建日程

普通学生：只能创建自己的日程（target_* 字段被忽略）
班委及以上：可通过 target_all / target_student_ids 批量创建

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ScheduleCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 日程标题；最长长度：`200` |
| `event_type` | string | 否 | 事件类型，如 课程/体育/网络课；默认：`""`；最长长度：`20` |
| `location` | string | 否 | 地点；默认：`""`；最长长度：`200` |
| `lat` | number / null | 否 | 纬度（GCJ-02），与 lng 同时给 |
| `lng` | number / null | 否 | 经度（GCJ-02），与 lat 同时给 |
| `description` | string | 否 | 备注；默认：`""` |
| `related_items` | ScheduleRelatedItem[] | 否 | 最多项数：`30` |
| `related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `related_items[].id` | integer | 是 | 须大于：`0.0` |
| `start_time` | string (date-time) | 是 | 开始时间 |
| `end_time` | string (date-time) | 是 | 结束时间 |
| `all_day` | boolean | 否 | 默认：`false` |
| `repeat_type` | string | 否 | 重复类型：none/weekly/monthly/odd_week/even_week；默认：`"none"` |
| `repeat_end_date` | string (date) / null | 否 | 重复结束日期（含） |
| `notify_enabled` | boolean | 否 | 是否开启通知（默认关闭）；默认：`false` |
| `notify_minutes_before` | integer | 否 | 提前多少分钟提醒；默认：`10`；最小值：`1.0`；最大值：`1440.0` |
| `target_all` | boolean | 否 | 是否目标为全部学生（班委用）；默认：`false` |
| `target_student_ids` | integer[] | 否 | 目标学生 ID 列表（班委用，target_all=false 时生效） |
| `share_from` | integer / null | 否 | 沿用这条日程当初的目标学生（班委用） |
| `with_checkin` | boolean | 否 | 同时创建配套签到；默认：`false` |
| `checkin` | ScheduleCheckinDefaults / null | 否 | 配套签到的覆盖项，不传用默认值 |
| `checkin.mode` | string | 否 | fixed 固定链接；rolling 现场滚动码；可选：`fixed`、`rolling`；默认：`"fixed"` |
| `checkin.qr_interval` | integer | 否 | 滚动码刷新间隔（秒）；可选：`20`、`30`、`45`；默认：`30` |
| `checkin.title` | string | 否 | 签到标题，空则用日程标题；默认：`""`；最长长度：`100` |
| `checkin.remark` | string | 否 | 备注；默认：`""`；最长长度：`500` |
| `checkin.start_at` | string (date-time) / null | 否 | 开始时间，空则取日程前 10 分钟 |
| `checkin.end_at` | string (date-time) / null | 否 | 截止时间，空则取日程时刻 |
| `checkin.grace_minutes` | integer | 否 | 默认：`5`；最小值：`0.0`；最大值：`1440.0` |
| `checkin.late_minutes` | integer | 否 | 默认：`5`；最小值：`0.0`；最大值：`1440.0` |
| `checkin.notify_on_start` | boolean | 否 | 默认：`true` |
| `checkin.require_photo` | boolean | 否 | 默认：`false` |
| `checkin.camera_only` | boolean | 否 | 默认：`true` |
| `checkin.location` | ScheduleCheckinLocation / null | 否 | — |
| `checkin.location.lat` | number | 是 | 最小值：`-90.0`；最大值：`90.0` |
| `checkin.location.lng` | number | 是 | 最小值：`-180.0`；最大值：`180.0` |
| `checkin.location.radius_m` | integer | 否 | 默认：`500`；最小值：`100.0`；最大值：`10000.0` |
| `checkin.location.name` | string | 否 | 默认：`""`；最长长度：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `template_id` | integer | 是 | — |
| `title` | string | 是 | — |
| `event_type` | string | 否 | 默认：`""` |
| `location` | string | 否 | 默认：`""` |
| `lat` | number / null | 否 | — |
| `lng` | number / null | 否 | — |
| `description` | string | 否 | 默认：`""` |
| `related_items` | ScheduleRelatedItem[] | 否 | — |
| `related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `related_items[].id` | integer | 是 | 须大于：`0.0` |
| `start_time` | string (date-time) | 是 | — |
| `end_time` | string (date-time) | 是 | — |
| `all_day` | boolean | 否 | 默认：`false` |
| `repeat_type` | string | 否 | 默认：`"none"` |
| `repeat_end_date` | string (date) / null | 否 | — |
| `notify_enabled` | boolean | 否 | 默认：`false` |
| `notify_minutes_before` | integer | 否 | 默认：`10` |
| `source_type` | string | 否 | 默认：`"personal"` |
| `source_batch_id` | integer / null | 否 | — |
| `share_count` | integer | 否 | 默认：`1` |
| `instance_date` | string (date) | 是 | — |
| `checkin` | ScheduleCheckinResult / null | 否 | — |
| `checkin.id` | integer | 否 | 默认：`0` |
| `checkin.code` | string | 否 | 默认：`""` |
| `checkin.link` | string | 否 | 默认：`""` |
| `checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Search Schedules

```http
GET /api/schedules/search
```

**访问条件：** 需登录；需绑定学生档案

按名称搜自己的日程，每条日程只回一行（重复日程取离今天最近的一次）

页面上把它放在弹窗里：同名日程可能有很多条，得让用户按日期自己挑。
空关键词返回空列表，不整屏拉全班日程。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `keyword` | query | 否 | string | 日程名称关键词；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].template_id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].event_type` | string | 否 | 默认：`""` |
| `[].location` | string | 否 | 默认：`""` |
| `[].lat` | number / null | 否 | — |
| `[].lng` | number / null | 否 | — |
| `[].description` | string | 否 | 默认：`""` |
| `[].related_items` | ScheduleRelatedItem[] | 否 | — |
| `[].related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `[].related_items[].id` | integer | 是 | 须大于：`0.0` |
| `[].start_time` | string (date-time) | 是 | — |
| `[].end_time` | string (date-time) | 是 | — |
| `[].all_day` | boolean | 否 | 默认：`false` |
| `[].repeat_type` | string | 否 | 默认：`"none"` |
| `[].repeat_end_date` | string (date) / null | 否 | — |
| `[].notify_enabled` | boolean | 否 | 默认：`false` |
| `[].notify_minutes_before` | integer | 否 | 默认：`10` |
| `[].source_type` | string | 否 | 默认：`"personal"` |
| `[].source_batch_id` | integer / null | 否 | — |
| `[].share_count` | integer | 否 | 默认：`1` |
| `[].instance_date` | string (date) | 是 | — |
| `[].checkin` | ScheduleCheckinResult / null | 否 | — |
| `[].checkin.id` | integer | 否 | 默认：`0` |
| `[].checkin.code` | string | 否 | 默认：`""` |
| `[].checkin.link` | string | 否 | 默认：`""` |
| `[].checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## View Student Schedules

```http
GET /api/schedules/view/{student_id}
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
| `start_date` | query | 是 | string (date) | — |
| `end_date` | query | 是 | string (date) | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].template_id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].event_type` | string | 否 | 默认：`""` |
| `[].location` | string | 否 | 默认：`""` |
| `[].lat` | number / null | 否 | — |
| `[].lng` | number / null | 否 | — |
| `[].description` | string | 否 | 默认：`""` |
| `[].related_items` | ScheduleRelatedItem[] | 否 | — |
| `[].related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `[].related_items[].id` | integer | 是 | 须大于：`0.0` |
| `[].start_time` | string (date-time) | 是 | — |
| `[].end_time` | string (date-time) | 是 | — |
| `[].all_day` | boolean | 否 | 默认：`false` |
| `[].repeat_type` | string | 否 | 默认：`"none"` |
| `[].repeat_end_date` | string (date) / null | 否 | — |
| `[].notify_enabled` | boolean | 否 | 默认：`false` |
| `[].notify_minutes_before` | integer | 否 | 默认：`10` |
| `[].source_type` | string | 否 | 默认：`"personal"` |
| `[].source_batch_id` | integer / null | 否 | — |
| `[].share_count` | integer | 否 | 默认：`1` |
| `[].instance_date` | string (date) | 是 | — |
| `[].checkin` | ScheduleCheckinResult / null | 否 | — |
| `[].checkin.id` | integer | 否 | 默认：`0` |
| `[].checkin.code` | string | 否 | 默认：`""` |
| `[].checkin.link` | string | 否 | 默认：`""` |
| `[].checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Search View Student

```http
GET /api/schedules/view/{student_id}/search
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
| `keyword` | query | 否 | string | 默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].template_id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].event_type` | string | 否 | 默认：`""` |
| `[].location` | string | 否 | 默认：`""` |
| `[].lat` | number / null | 否 | — |
| `[].lng` | number / null | 否 | — |
| `[].description` | string | 否 | 默认：`""` |
| `[].related_items` | ScheduleRelatedItem[] | 否 | — |
| `[].related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `[].related_items[].id` | integer | 是 | 须大于：`0.0` |
| `[].start_time` | string (date-time) | 是 | — |
| `[].end_time` | string (date-time) | 是 | — |
| `[].all_day` | boolean | 否 | 默认：`false` |
| `[].repeat_type` | string | 否 | 默认：`"none"` |
| `[].repeat_end_date` | string (date) / null | 否 | — |
| `[].notify_enabled` | boolean | 否 | 默认：`false` |
| `[].notify_minutes_before` | integer | 否 | 默认：`10` |
| `[].source_type` | string | 否 | 默认：`"personal"` |
| `[].source_batch_id` | integer / null | 否 | — |
| `[].share_count` | integer | 否 | 默认：`1` |
| `[].instance_date` | string (date) | 是 | — |
| `[].checkin` | ScheduleCheckinResult / null | 否 | — |
| `[].checkin.id` | integer | 否 | 默认：`0` |
| `[].checkin.code` | string | 否 | 默认：`""` |
| `[].checkin.link` | string | 否 | 默认：`""` |
| `[].checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Get My Report

```http
GET /api/schedules/report
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `start_date` | query | 是 | string (date) | — |
| `end_date` | query | 是 | string (date) | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleReportResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `start_date` | string (date) | 是 | — |
| `end_date` | string (date) | 是 | — |
| `total_events` | integer | 是 | — |
| `timed_events` | integer | 是 | — |
| `all_day_events` | integer | 是 | — |
| `total_minutes` | integer | 是 | — |
| `active_days` | integer | 是 | — |
| `types` | ScheduleReportType[] | 是 | — |
| `types[].name` | string | 是 | — |
| `types[].count` | integer | 是 | — |
| `types[].minutes` | integer | 是 | — |
| `types[].percent` | integer | 是 | — |
| `weekday_counts` | integer[] | 是 | — |
| `hour_counts` | integer[] | 是 | — |
| `earliest_time` | string (time) / null | 否 | — |
| `latest_time` | string (time) / null | 否 | — |
| `peak_weekday` | integer / null | 否 | — |
| `peak_hour` | integer / null | 否 | — |
| `off_hours_events` | integer | 否 | 默认：`0` |
| `off_hours_minutes` | integer | 否 | 默认：`0` |
| `weekend_events` | integer | 否 | 默认：`0` |
| `weekend_minutes` | integer | 否 | 默认：`0` |
| `top_location` | string | 否 | 默认：`""` |
| `top_location_count` | integer | 否 | 默认：`0` |
| `collective` | ScheduleReportCollective / null | 否 | — |
| `collective.count` | integer | 是 | — |
| `collective.minutes` | integer | 是 | — |
| `collective.breakdown` | ScheduleReportCollectiveItem[] | 是 | — |
| `collective.breakdown[].name` | string | 是 | — |
| `collective.breakdown[].count` | integer | 是 | — |
| `collective.breakdown[].minutes` | integer | 是 | — |
| `busy_minutes` | integer | 是 | — |
| `class_size` | integer | 是 | — |
| `busy_rank` | integer | 是 | — |
| `busy_top_percent` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## Get Student Report

```http
GET /api/schedules/view/{student_id}/report
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
| `start_date` | query | 是 | string (date) | — |
| `end_date` | query | 是 | string (date) | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleReportResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `start_date` | string (date) | 是 | — |
| `end_date` | string (date) | 是 | — |
| `total_events` | integer | 是 | — |
| `timed_events` | integer | 是 | — |
| `all_day_events` | integer | 是 | — |
| `total_minutes` | integer | 是 | — |
| `active_days` | integer | 是 | — |
| `types` | ScheduleReportType[] | 是 | — |
| `types[].name` | string | 是 | — |
| `types[].count` | integer | 是 | — |
| `types[].minutes` | integer | 是 | — |
| `types[].percent` | integer | 是 | — |
| `weekday_counts` | integer[] | 是 | — |
| `hour_counts` | integer[] | 是 | — |
| `earliest_time` | string (time) / null | 否 | — |
| `latest_time` | string (time) / null | 否 | — |
| `peak_weekday` | integer / null | 否 | — |
| `peak_hour` | integer / null | 否 | — |
| `off_hours_events` | integer | 否 | 默认：`0` |
| `off_hours_minutes` | integer | 否 | 默认：`0` |
| `weekend_events` | integer | 否 | 默认：`0` |
| `weekend_minutes` | integer | 否 | 默认：`0` |
| `top_location` | string | 否 | 默认：`""` |
| `top_location_count` | integer | 否 | 默认：`0` |
| `collective` | ScheduleReportCollective / null | 否 | — |
| `collective.count` | integer | 是 | — |
| `collective.minutes` | integer | 是 | — |
| `collective.breakdown` | ScheduleReportCollectiveItem[] | 是 | — |
| `collective.breakdown[].name` | string | 是 | — |
| `collective.breakdown[].count` | integer | 是 | — |
| `collective.breakdown[].minutes` | integer | 是 | — |
| `busy_minutes` | integer | 是 | — |
| `class_size` | integer | 是 | — |
| `busy_rank` | integer | 是 | — |
| `busy_top_percent` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## View Student Semester

```http
GET /api/schedules/view/{student_id}/semester
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SemesterInfoResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `periods` | SemesterPeriod[] | 否 | 各学期的周次范围，按开始日期排序 |
| `periods[].week_start` | string (date) | 是 | 编号基准：第 1 周的周一 |
| `periods[].first_day` | string (date) | 是 | 覆盖到的第一天 |
| `periods[].last_day` | string (date) | 是 | 覆盖到的最后一天，即最后一课所在周的周日 |

[通用认证与错误处理](api)

---

## Get Semester Info

```http
GET /api/schedules/semester
```

**访问条件：** 需登录；需绑定学生档案

各学期的周次范围 —— 页面上的「第几周」只在范围内编号

课表导入时在每条日程上写下 week_start（第 1 周的周一，由导入时确认的周次锚点
推算），同一份课表的所有日程共用它；而这份课表**实际覆盖到**的第一天和最后一天
就圈出了区间。所以按 week_start 分组、取每组覆盖范围的上下界，就得到一个个区间。

**基准和覆盖范围是两回事**：导入一份只含「第 8–10 周」的补课表时，锚点推出的
第 1 周在 7 周之前，但这份表只管第 8–10 周 —— 区间收在覆盖范围内，别把没覆盖到
的周算成自己的周次，不然会和别的导入批次的编号打架。

**为什么要带上界**：以前只给一个基准不给范围，页面按「距基准几周」一直往下算，
课表只有 16 周，翻到次年 5 月却显示「第 35 周」。区间外现在一律不编号。

**为什么是列表**：下学期再导入一份新课表，表名又从「第1周」开始 —— 那本就是
另一个区间、另一个「第 1 周」。多个第一周是对的。

区间在老数据上按现有日程的跨度兜一个，一条日程都没有时为空列表（前端就不显示
周次）。这套口径日程展开那边（单双周判断）也在用，见
schedule_service.list_semester_periods。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SemesterInfoResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `periods` | SemesterPeriod[] | 否 | 各学期的周次范围，按开始日期排序 |
| `periods[].week_start` | string (date) | 是 | 编号基准：第 1 周的周一 |
| `periods[].first_day` | string (date) | 是 | 覆盖到的第一天 |
| `periods[].last_day` | string (date) | 是 | 覆盖到的最后一天，即最后一课所在周的周日 |

[通用认证与错误处理](api)

---

## List External Schedules

```http
GET /api/schedules/external
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `start_date` | query | 是 | string (date) | 开始日期 |
| `end_date` | query | 是 | string (date) | 结束日期 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].template_id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].event_type` | string | 否 | 默认：`""` |
| `[].location` | string | 否 | 默认：`""` |
| `[].lat` | number / null | 否 | — |
| `[].lng` | number / null | 否 | — |
| `[].description` | string | 否 | 默认：`""` |
| `[].related_items` | ScheduleRelatedItem[] | 否 | — |
| `[].related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `[].related_items[].id` | integer | 是 | 须大于：`0.0` |
| `[].start_time` | string (date-time) | 是 | — |
| `[].end_time` | string (date-time) | 是 | — |
| `[].all_day` | boolean | 否 | 默认：`false` |
| `[].repeat_type` | string | 否 | 默认：`"none"` |
| `[].repeat_end_date` | string (date) / null | 否 | — |
| `[].notify_enabled` | boolean | 否 | 默认：`false` |
| `[].notify_minutes_before` | integer | 否 | 默认：`10` |
| `[].source_type` | string | 否 | 默认：`"personal"` |
| `[].source_batch_id` | integer / null | 否 | — |
| `[].share_count` | integer | 否 | 默认：`1` |
| `[].instance_date` | string (date) | 是 | — |
| `[].checkin` | ScheduleCheckinResult / null | 否 | — |
| `[].checkin.id` | integer | 否 | 默认：`0` |
| `[].checkin.code` | string | 否 | 默认：`""` |
| `[].checkin.link` | string | 否 | 默认：`""` |
| `[].checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Create External Schedule

```http
POST /api/schedules/external
```

**访问条件：** 需登录

域外账号分配一条日程（全体学生或指定学生）

**没有「仅自己」这一档**：域外账号没有自己的日程表。下发对象可以是全体，
也可以是部分学生；建完之后靠批次的 operator_user_id 在只读日历里看见
自己发的这条（发全体的则所有域外账号都能看到）。
等效学生的域外账号直接 403 —— 他们只能看，不能建。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ScheduleCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 日程标题；最长长度：`200` |
| `event_type` | string | 否 | 事件类型，如 课程/体育/网络课；默认：`""`；最长长度：`20` |
| `location` | string | 否 | 地点；默认：`""`；最长长度：`200` |
| `lat` | number / null | 否 | 纬度（GCJ-02），与 lng 同时给 |
| `lng` | number / null | 否 | 经度（GCJ-02），与 lat 同时给 |
| `description` | string | 否 | 备注；默认：`""` |
| `related_items` | ScheduleRelatedItem[] | 否 | 最多项数：`30` |
| `related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `related_items[].id` | integer | 是 | 须大于：`0.0` |
| `start_time` | string (date-time) | 是 | 开始时间 |
| `end_time` | string (date-time) | 是 | 结束时间 |
| `all_day` | boolean | 否 | 默认：`false` |
| `repeat_type` | string | 否 | 重复类型：none/weekly/monthly/odd_week/even_week；默认：`"none"` |
| `repeat_end_date` | string (date) / null | 否 | 重复结束日期（含） |
| `notify_enabled` | boolean | 否 | 是否开启通知（默认关闭）；默认：`false` |
| `notify_minutes_before` | integer | 否 | 提前多少分钟提醒；默认：`10`；最小值：`1.0`；最大值：`1440.0` |
| `target_all` | boolean | 否 | 是否目标为全部学生（班委用）；默认：`false` |
| `target_student_ids` | integer[] | 否 | 目标学生 ID 列表（班委用，target_all=false 时生效） |
| `share_from` | integer / null | 否 | 沿用这条日程当初的目标学生（班委用） |
| `with_checkin` | boolean | 否 | 同时创建配套签到；默认：`false` |
| `checkin` | ScheduleCheckinDefaults / null | 否 | 配套签到的覆盖项，不传用默认值 |
| `checkin.mode` | string | 否 | fixed 固定链接；rolling 现场滚动码；可选：`fixed`、`rolling`；默认：`"fixed"` |
| `checkin.qr_interval` | integer | 否 | 滚动码刷新间隔（秒）；可选：`20`、`30`、`45`；默认：`30` |
| `checkin.title` | string | 否 | 签到标题，空则用日程标题；默认：`""`；最长长度：`100` |
| `checkin.remark` | string | 否 | 备注；默认：`""`；最长长度：`500` |
| `checkin.start_at` | string (date-time) / null | 否 | 开始时间，空则取日程前 10 分钟 |
| `checkin.end_at` | string (date-time) / null | 否 | 截止时间，空则取日程时刻 |
| `checkin.grace_minutes` | integer | 否 | 默认：`5`；最小值：`0.0`；最大值：`1440.0` |
| `checkin.late_minutes` | integer | 否 | 默认：`5`；最小值：`0.0`；最大值：`1440.0` |
| `checkin.notify_on_start` | boolean | 否 | 默认：`true` |
| `checkin.require_photo` | boolean | 否 | 默认：`false` |
| `checkin.camera_only` | boolean | 否 | 默认：`true` |
| `checkin.location` | ScheduleCheckinLocation / null | 否 | — |
| `checkin.location.lat` | number | 是 | 最小值：`-90.0`；最大值：`90.0` |
| `checkin.location.lng` | number | 是 | 最小值：`-180.0`；最大值：`180.0` |
| `checkin.location.radius_m` | integer | 否 | 默认：`500`；最小值：`100.0`；最大值：`10000.0` |
| `checkin.location.name` | string | 否 | 默认：`""`；最长长度：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `template_id` | integer | 是 | — |
| `title` | string | 是 | — |
| `event_type` | string | 否 | 默认：`""` |
| `location` | string | 否 | 默认：`""` |
| `lat` | number / null | 否 | — |
| `lng` | number / null | 否 | — |
| `description` | string | 否 | 默认：`""` |
| `related_items` | ScheduleRelatedItem[] | 否 | — |
| `related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `related_items[].id` | integer | 是 | 须大于：`0.0` |
| `start_time` | string (date-time) | 是 | — |
| `end_time` | string (date-time) | 是 | — |
| `all_day` | boolean | 否 | 默认：`false` |
| `repeat_type` | string | 否 | 默认：`"none"` |
| `repeat_end_date` | string (date) / null | 否 | — |
| `notify_enabled` | boolean | 否 | 默认：`false` |
| `notify_minutes_before` | integer | 否 | 默认：`10` |
| `source_type` | string | 否 | 默认：`"personal"` |
| `source_batch_id` | integer / null | 否 | — |
| `share_count` | integer | 否 | 默认：`1` |
| `instance_date` | string (date) | 是 | — |
| `checkin` | ScheduleCheckinResult / null | 否 | — |
| `checkin.id` | integer | 否 | 默认：`0` |
| `checkin.code` | string | 否 | 默认：`""` |
| `checkin.link` | string | 否 | 默认：`""` |
| `checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Search External Schedules

```http
GET /api/schedules/external/search
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `keyword` | query | 否 | string | 日程名称关键词；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].template_id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].event_type` | string | 否 | 默认：`""` |
| `[].location` | string | 否 | 默认：`""` |
| `[].lat` | number / null | 否 | — |
| `[].lng` | number / null | 否 | — |
| `[].description` | string | 否 | 默认：`""` |
| `[].related_items` | ScheduleRelatedItem[] | 否 | — |
| `[].related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `[].related_items[].id` | integer | 是 | 须大于：`0.0` |
| `[].start_time` | string (date-time) | 是 | — |
| `[].end_time` | string (date-time) | 是 | — |
| `[].all_day` | boolean | 否 | 默认：`false` |
| `[].repeat_type` | string | 否 | 默认：`"none"` |
| `[].repeat_end_date` | string (date) / null | 否 | — |
| `[].notify_enabled` | boolean | 否 | 默认：`false` |
| `[].notify_minutes_before` | integer | 否 | 默认：`10` |
| `[].source_type` | string | 否 | 默认：`"personal"` |
| `[].source_batch_id` | integer / null | 否 | — |
| `[].share_count` | integer | 否 | 默认：`1` |
| `[].instance_date` | string (date) | 是 | — |
| `[].checkin` | ScheduleCheckinResult / null | 否 | — |
| `[].checkin.id` | integer | 否 | 默认：`0` |
| `[].checkin.code` | string | 否 | 默认：`""` |
| `[].checkin.link` | string | 否 | 默认：`""` |
| `[].checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Get External Semester Info

```http
GET /api/schedules/external/semester
```

**访问条件：** 需登录

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SemesterInfoResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `periods` | SemesterPeriod[] | 否 | 各学期的周次范围，按开始日期排序 |
| `periods[].week_start` | string (date) | 是 | 编号基准：第 1 周的周一 |
| `periods[].first_day` | string (date) | 是 | 覆盖到的第一天 |
| `periods[].last_day` | string (date) | 是 | 覆盖到的最后一天，即最后一课所在周的周日 |

[通用认证与错误处理](api)

---

## Get Schedule

```http
GET /api/schedules/item/{schedule_id}
```

**访问条件：** 需登录；需绑定学生档案

获取单条日程详情

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `schedule_id` | path | 是 | integer | — |
| `instance_date` | query | 是 | string (date) | 实例日期（重复日程用） |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `template_id` | integer | 是 | — |
| `title` | string | 是 | — |
| `event_type` | string | 否 | 默认：`""` |
| `location` | string | 否 | 默认：`""` |
| `lat` | number / null | 否 | — |
| `lng` | number / null | 否 | — |
| `description` | string | 否 | 默认：`""` |
| `related_items` | ScheduleRelatedItem[] | 否 | — |
| `related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `related_items[].id` | integer | 是 | 须大于：`0.0` |
| `start_time` | string (date-time) | 是 | — |
| `end_time` | string (date-time) | 是 | — |
| `all_day` | boolean | 否 | 默认：`false` |
| `repeat_type` | string | 否 | 默认：`"none"` |
| `repeat_end_date` | string (date) / null | 否 | — |
| `notify_enabled` | boolean | 否 | 默认：`false` |
| `notify_minutes_before` | integer | 否 | 默认：`10` |
| `source_type` | string | 否 | 默认：`"personal"` |
| `source_batch_id` | integer / null | 否 | — |
| `share_count` | integer | 否 | 默认：`1` |
| `instance_date` | string (date) | 是 | — |
| `checkin` | ScheduleCheckinResult / null | 否 | — |
| `checkin.id` | integer | 否 | 默认：`0` |
| `checkin.code` | string | 否 | 默认：`""` |
| `checkin.link` | string | 否 | 默认：`""` |
| `checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Update Schedule

```http
PUT /api/schedules/item/{schedule_id}
```

**访问条件：** 需登录；需绑定学生档案

编辑日程

scope 参数控制编辑范围：
- single：仅本次
- forward：本次及以后
- all：全部（默认）

share 为真时，同一条原始日程在其他学生表里的副本一起改（见 schedule_service）。
放 query 而不是 body：下面 update_data 会把 body 里所有非 scope 字段当业务
字段写进模型，混一个控制参数进去早晚要出事。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `schedule_id` | path | 是 | integer | — |
| `instance_date` | query | 是 | string (date) | 要编辑的实例日期 |
| `share` | query | 否 | boolean | 是否一并改掉其他学生的表（仅限分配者）；默认：`false` |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ScheduleUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string / null | 否 | — |
| `event_type` | string / null | 否 | — |
| `location` | string / null | 否 | — |
| `lat` | number / null | 否 | — |
| `lng` | number / null | 否 | — |
| `description` | string / null | 否 | — |
| `related_items` | ScheduleRelatedItem[] / null | 否 | — |
| `related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `related_items[].id` | integer | 是 | 须大于：`0.0` |
| `start_time` | string (date-time) / null | 否 | — |
| `end_time` | string (date-time) / null | 否 | — |
| `all_day` | boolean / null | 否 | — |
| `repeat_type` | string / null | 否 | — |
| `repeat_end_date` | string (date) / null | 否 | — |
| `notify_enabled` | boolean / null | 否 | — |
| `notify_minutes_before` | integer / null | 否 | — |
| `scope` | string | 否 | 编辑范围：single/forward/all；默认：`"all"` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `template_id` | integer | 是 | — |
| `title` | string | 是 | — |
| `event_type` | string | 否 | 默认：`""` |
| `location` | string | 否 | 默认：`""` |
| `lat` | number / null | 否 | — |
| `lng` | number / null | 否 | — |
| `description` | string | 否 | 默认：`""` |
| `related_items` | ScheduleRelatedItem[] | 否 | — |
| `related_items[].kind` | string | 是 | 可选：`notice`、`vote`、`collect`、`checkin`、`attendance`、`resource` |
| `related_items[].id` | integer | 是 | 须大于：`0.0` |
| `start_time` | string (date-time) | 是 | — |
| `end_time` | string (date-time) | 是 | — |
| `all_day` | boolean | 否 | 默认：`false` |
| `repeat_type` | string | 否 | 默认：`"none"` |
| `repeat_end_date` | string (date) / null | 否 | — |
| `notify_enabled` | boolean | 否 | 默认：`false` |
| `notify_minutes_before` | integer | 否 | 默认：`10` |
| `source_type` | string | 否 | 默认：`"personal"` |
| `source_batch_id` | integer / null | 否 | — |
| `share_count` | integer | 否 | 默认：`1` |
| `instance_date` | string (date) | 是 | — |
| `checkin` | ScheduleCheckinResult / null | 否 | — |
| `checkin.id` | integer | 否 | 默认：`0` |
| `checkin.code` | string | 否 | 默认：`""` |
| `checkin.link` | string | 否 | 默认：`""` |
| `checkin.error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## Delete Schedule

```http
DELETE /api/schedules/item/{schedule_id}
```

**访问条件：** 需登录；需绑定学生档案

删除日程

share 为真时，同一条原始日程在其他学生表里的副本一起删。
delete_attendance 为真时，把这场挂着的签到与考勤一并删掉；为假则只解开关联，
那些签到与考勤照旧存在、链接照旧能用。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `schedule_id` | path | 是 | integer | — |
| `scope` | query | 否 | string | 删除范围：single/forward/all；默认：`"all"` |
| `instance_date` | query | 是 | string (date) | 实例日期 |
| `share` | query | 否 | boolean | 是否一并从其他学生的表里删掉（仅限分配者）；默认：`false` |
| `delete_attendance` | query | 否 | boolean | 是否连带删除这场日程关联的签到与考勤；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 这条日程关联的签到与考勤

```http
GET /api/schedules/item/{schedule_id}/attendance-links
```

**访问条件：** 需登录；需绑定学生档案

删除日程前先问一声：这场还挂着哪些签到和考勤

只给操作人自己的那条日程算，别人的表与他无关。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `schedule_id` | path | 是 | integer | — |
| `scope` | query | 否 | string | 删除范围：single/forward/all；默认：`"all"` |
| `instance_date` | query | 是 | string (date) | 实例日期 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 创建考勤时可选的日程实例及参与范围

```http
GET /api/schedules/attendance-options
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `day` | query | 是 | string (date) | 选择日程发生日期 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceScheduleOption[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].start_time` | string (date-time) | 是 | — |
| `[].end_time` | string (date-time) | 是 | — |
| `[].all_day` | boolean | 否 | 默认：`false` |
| `[].instance_date` | string (date) | 是 | — |
| `[].target_student_nos` | string[] | 是 | — |

[通用认证与错误处理](api)

---

## 可关联的现有内容

```http
GET /api/schedules/related/options
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `kind` | query | 是 | string | — |
| `keyword` | query | 否 | string | 默认：`""`；最长长度：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 日程关联内容及我的进度

```http
GET /api/schedules/item/{schedule_id}/related
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `schedule_id` | path | 是 | integer | — |
| `instance_date` | query | 否 | string (date) / null | 具体日程日期，用于展示本场关联考勤 |
| `view_student_id` | query | 否 | integer / null | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## Import Preview

```http
POST /api/schedules/import/preview
```

**访问条件：** 班委及以上

上传日程 Excel 并预览解析结果（班委及以上）

anchor_monday 不给就先按表头日期猜一个建议值返回（响应里带回来）；页面让用户
确认或改过之后，带上来再解析一次，所有日期都以它为准。

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_import_preview_api_schedules_import_preview_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | — |
| `anchor_monday` | string (date) / null | 否 | 周次锚点：文件里最小周次那一周的周一 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleImportPreviewResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | 预览令牌，确认导入时用 |
| `week_count` | integer | 否 | 识别到的周数（sheet 数）；默认：`0` |
| `week_first` | integer | 否 | 文件里最小的周次，锚点指的就是这一周；默认：`0` |
| `week_last` | integer | 否 | 文件里最大的周次；默认：`0` |
| `anchor_monday` | string (date) / null | 否 | 本次解析用的周次锚点（最小周次那一周的周一）。为空说明还没定（表头也读不出日期），页面得先让用户选，日期才算得出来 |
| `schedule_count` | integer | 否 | 识别出的日程块数；默认：`0` |
| `all_day_count` | integer | 否 | 全天事件数；默认：`0` |
| `items` | ScheduleImportPreviewItem[] | 否 | — |
| `items[].title` | string | 是 | — |
| `items[].event_type` | string | 否 | 默认：`""` |
| `items[].location` | string | 否 | 默认：`""` |
| `items[].description` | string | 否 | 默认：`""` |
| `items[].weekday` | integer | 是 | 星期几，1=周一 ... 7=周日 |
| `items[].start_date` | string (date) / null | 否 | 该块落到的具体日期 |
| `items[].start_time` | string | 是 | 开始时间 HH:MM |
| `items[].end_time` | string | 是 | 结束时间 HH:MM |
| `items[].all_day` | boolean | 否 | 默认：`false` |
| `items[].repeat_type` | string | 否 | 默认：`"none"` |
| `items[].repeat_end_date` | string (date) / null | 否 | — |
| `items[].notify_enabled` | boolean | 否 | 默认：`false` |
| `items[].notify_minutes_before` | integer | 否 | 默认：`10` |
| `items[].sheet` | string | 否 | 默认：`""` |
| `items[].cell_ref` | string | 否 | 默认：`""` |
| `warnings` | string[] | 否 | 解析警告 |

[通用认证与错误处理](api)

---

## Import Confirm

```http
POST /api/schedules/import
```

**访问条件：** 班委及以上

确认导入日程（班委及以上）

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ScheduleImportConfirm`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | 预览令牌 |
| `batch_name` | string | 否 | 批次名称；默认：`""`；最长长度：`200` |
| `target_all` | boolean | 否 | 是否导入给全部学生；默认：`false` |
| `target_student_ids` | integer[] | 否 | 目标学生 ID 列表（target_all=false 时生效） |
| `selected_indices` | integer[] | 否 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleImportResultResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `batch_id` | integer | 是 | — |
| `batch_name` | string | 是 | — |
| `target_count` | integer | 否 | 目标学生数；默认：`0` |
| `schedule_per_student` | integer | 否 | 每个学生的日程数；默认：`0` |
| `total_created` | integer | 否 | 总共创建的日程条目数；默认：`0` |
| `warnings` | string[] | 否 | — |

[通用认证与错误处理](api)

---

## List Batches

```http
GET /api/schedules/batches
```

**访问条件：** 班委及以上

查看批次（分页）：默认只看自己的；管理员可传 all=true 看全站

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `all` | query | 否 | boolean | 管理员查看全站批次（系统管理用）；默认：`false` |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ScheduleBatchListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | ScheduleBatchResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].name` | string | 是 | — |
| `items[].target_count` | integer | 否 | 默认：`0` |
| `items[].schedule_count` | integer | 否 | 默认：`0` |
| `items[].min_schedule_count` | integer | 否 | 默认：`0` |
| `items[].total_count` | integer | 否 | 默认：`0` |
| `items[].operator_name` | string / null | 否 | 默认：`""` |
| `items[].created_at` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## Delete Batch

```http
DELETE /api/schedules/batches/{batch_id}
```

**访问条件：** 班委及以上

撤销整个导入/分配批次（删除该批次下所有日程，域外账号也可用）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `batch_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## Get Ical Token

```http
GET /api/schedules/ical/token
```

**访问条件：** 需登录；需绑定学生档案

获取当前学生的 iCal 订阅链接

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ICalTokenResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | — |
| `url` | string | 是 | 完整订阅 URL |
| `last_accessed_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## Reset Ical Token

```http
POST /api/schedules/ical/token/reset
```

**访问条件：** 需登录；需绑定学生档案

重置 iCal 订阅令牌（旧链接立即失效）

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ICalTokenResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | — |
| `url` | string | 是 | 完整订阅 URL |
| `last_accessed_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## Ical Feed

```http
GET /api/schedules/ical/{token}.ics
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

iCal 订阅端点（公开接口，通过 URL 中的 token 鉴权）

返回标准 .ics 文件内容。默认内联返回，日历客户端按订阅 URL 拉取；在链接后
加 `?download=1` 才按附件下载。支持 ETag / If-None-Match 返回 304。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `token` | path | 是 | string | — |
| `download` | query | 否 | boolean | 默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
