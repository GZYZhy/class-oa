# API · 签到

[返回 API 总览](api) · 19 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 预览或下载本场考勤签字记录 PDF（仅管理员）

```http
GET /api/checkins/{checkin_id}/pdf
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | 默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/pdf`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 验证滚动码并领取签到资格

```http
POST /api/checkins/public/{code}/claim
```

**访问条件：** 可匿名访问；登录后可附加本人状态

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `code` | path | 是 | string | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CheckinClaim`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | 最短长度：`1`；最长长度：`512` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinPublicResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `remark` | string | 否 | 默认：`""` |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `target_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `is_login` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_sign` | boolean | 否 | 默认：`false` |
| `scan_required` | boolean | 否 | 默认：`false` |
| `grace_until` | string (date-time) / null | 否 | 已有进入凭证的弱网保护终点，与新增宽限期独立 |
| `signed_at` | string (date-time) / null | 否 | — |
| `arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `my_status` | string | 否 | 本人最终考勤：present、late、leave、absent；人工更正优先，无记录时为空；默认：`""` |
| `sign_status` | string | 否 | 当前仍有效的资格对应 present 或 late，实际结果以提交响应为准；默认：`""` |
| `my_distance_m` | integer / null | 否 | — |
| `on_leave` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 获取管理端投屏滚动码（当前码和上一轮有效）

```http
GET /api/checkins/{checkin_id}/qr
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinQrResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `remark` | string | 否 | 默认：`""` |
| `end_at` | string (date-time) | 是 | — |
| `present_until` | string (date-time) | 是 | — |
| `close_at` | string (date-time) | 是 | — |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `status` | string | 是 | — |
| `link` | string | 否 | 默认：`""` |
| `server_time` | number | 是 | — |
| `refresh_at` | number / null | 否 | — |
| `expires_at` | number / null | 否 | — |
| `signed_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `title` | string | 是 | — |
| `interval` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 签到列表（班委及以上）

```http
GET /api/checkins
```

**访问条件：** 班委及以上

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | CheckinListItem[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].code` | string | 是 | — |
| `items[].mode` | string | 否 | 默认：`"fixed"` |
| `items[].qr_interval` | integer | 否 | 默认：`30` |
| `items[].title` | string | 是 | — |
| `items[].status` | string | 是 | — |
| `items[].created_by_name` | string | 否 | 默认：`""` |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].start_at` | string (date-time) / null | 否 | — |
| `items[].end_at` | string (date-time) | 是 | — |
| `items[].grace_minutes` | integer | 否 | 默认：`0` |
| `items[].late_minutes` | integer | 否 | 默认：`0` |
| `items[].present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `items[].close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `items[].notify_on_start` | boolean | 否 | 默认：`true` |
| `items[].start_notified_at` | string (date-time) / null | 否 | — |
| `items[].target_count` | integer | 否 | 默认：`0` |
| `items[].signed_count` | integer | 否 | 默认：`0` |
| `items[].link` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 发布签到（班委及以上）

```http
POST /api/checkins
```

**访问条件：** 班委及以上

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CheckinCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `schedule` | ScheduleOccurrenceRef / null | 否 | 可选关联一条具体日程 |
| `schedule.schedule_id` | integer | 是 | 关联日程模板ID；须大于：`0.0` |
| `schedule.instance_date` | string (date) | 是 | 关联的具体发生日期，重复日程只关联这一次 |
| `mode` | string | 否 | 签到方式：fixed 固定链接；rolling 现场滚动二维码；可选：`fixed`、`rolling`；默认：`"fixed"` |
| `qr_interval` | integer | 否 | 滚动码刷新间隔（秒），可选20、30、45，默认30；可选：`20`、`30`、`45`；默认：`30` |
| `title` | string | 是 | 标题；最短长度：`1`；最长长度：`100` |
| `remark` | string | 否 | 备注，空串 = 没写；默认：`""`；最长长度：`500` |
| `targets` | string[] | 是 | 范围内学生的学号；最少项数：`1`；最多项数：`500` |
| `start_at` | string (date-time) / null | 否 | 开始时间，为空 = 发布即可签 |
| `end_at` | string (date-time) | 是 | 截止时间 |
| `grace_minutes` | integer | 否 | 独立宽限期（分钟），截止后仍记到；0关闭；默认：`0`；最小值：`0.0`；最大值：`1440.0` |
| `late_minutes` | integer | 否 | 独立迟到期（分钟），接在宽限期之后；0关闭；默认：`0`；最小值：`0.0`；最大值：`1440.0` |
| `require_photo` | boolean | 否 | 是否要求上传一张照片；默认：`false` |
| `camera_only` | boolean | 否 | 照片是否只能现场拍摄（关闭则可从相册/文件选）；默认：`true` |
| `notify_on_start` | boolean | 否 | 到开始时间是否提醒范围内的人；默认：`true` |
| `location` | CheckinLocationIn / null | 否 | — |
| `location.lat` | number | 是 | 纬度；最小值：`-90.0`；最大值：`90.0` |
| `location.lng` | number | 是 | 经度；最小值：`-180.0`；最大值：`180.0` |
| `location.radius_m` | integer | 否 | 允许的偏移范围（米）；默认：`500`；最小值：`100.0`；最大值：`10000.0` |
| `location.name` | string | 否 | 地点名称，可手填；默认：`""`；最长长度：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `target_count` | integer | 否 | 默认：`0` |
| `signed_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `scope_label` | string | 否 | 范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）；默认：`""` |
| `remark` | string | 否 | 默认：`""` |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `created_by_no` | string | 否 | 默认：`""` |
| `closed_at` | string (date-time) / null | 否 | — |
| `finalized_at` | string (date-time) / null | 否 | — |
| `can_extend` | boolean | 否 | 正常时段内是否允许延长；默认：`false` |
| `attendance_record_id` | integer / null | 否 | — |
| `targets` | CheckinTargetResponse[] | 否 | — |
| `targets[].student_no` | string | 是 | — |
| `targets[].student_name` | string | 是 | — |
| `targets[].signed_at` | string (date-time) / null | 否 | — |
| `targets[].arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `targets[].distance_m` | integer / null | 否 | — |
| `targets[].on_leave` | boolean | 否 | 默认：`false` |
| `targets[].status` | string | 否 | 默认：`""` |
| `targets[].photo_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 签到公开信息（凭链接，无需登录）

```http
GET /api/checkins/public/{code}
```

**访问条件：** 可匿名访问；登录后可附加本人状态

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `code` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinPublicResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `remark` | string | 否 | 默认：`""` |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `target_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `is_login` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_sign` | boolean | 否 | 默认：`false` |
| `scan_required` | boolean | 否 | 默认：`false` |
| `grace_until` | string (date-time) / null | 否 | 已有进入凭证的弱网保护终点，与新增宽限期独立 |
| `signed_at` | string (date-time) / null | 否 | — |
| `arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `my_status` | string | 否 | 本人最终考勤：present、late、leave、absent；人工更正优先，无记录时为空；默认：`""` |
| `sign_status` | string | 否 | 当前仍有效的资格对应 present 或 late，实际结果以提交响应为准；默认：`""` |
| `my_distance_m` | integer / null | 否 | — |
| `on_leave` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 暂停签到（班委及以上）

```http
POST /api/checkins/{checkin_id}/pause
```

**访问条件：** 班委及以上

暂停收签到。**暂停不是结束**：恢复后照样能签；到截止时间还没恢复则照常自动结束

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `target_count` | integer | 否 | 默认：`0` |
| `signed_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `scope_label` | string | 否 | 范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）；默认：`""` |
| `remark` | string | 否 | 默认：`""` |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `created_by_no` | string | 否 | 默认：`""` |
| `closed_at` | string (date-time) / null | 否 | — |
| `finalized_at` | string (date-time) / null | 否 | — |
| `can_extend` | boolean | 否 | 正常时段内是否允许延长；默认：`false` |
| `attendance_record_id` | integer / null | 否 | — |
| `targets` | CheckinTargetResponse[] | 否 | — |
| `targets[].student_no` | string | 是 | — |
| `targets[].student_name` | string | 是 | — |
| `targets[].signed_at` | string (date-time) / null | 否 | — |
| `targets[].arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `targets[].distance_m` | integer / null | 否 | — |
| `targets[].on_leave` | boolean | 否 | 默认：`false` |
| `targets[].status` | string | 否 | 默认：`""` |
| `targets[].photo_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 恢复签到（班委及以上）

```http
POST /api/checkins/{checkin_id}/resume
```

**访问条件：** 班委及以上

恢复收签到。

和投票一样**不判当前状态、无条件清空**：暂停中过了截止时间的签到，
这时候状态已经是「已结束」了，按状态判会回一句「没有暂停」；清掉没副作用。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `target_count` | integer | 否 | 默认：`0` |
| `signed_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `scope_label` | string | 否 | 范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）；默认：`""` |
| `remark` | string | 否 | 默认：`""` |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `created_by_no` | string | 否 | 默认：`""` |
| `closed_at` | string (date-time) / null | 否 | — |
| `finalized_at` | string (date-time) / null | 否 | — |
| `can_extend` | boolean | 否 | 正常时段内是否允许延长；默认：`false` |
| `attendance_record_id` | integer / null | 否 | — |
| `targets` | CheckinTargetResponse[] | 否 | — |
| `targets[].student_no` | string | 是 | — |
| `targets[].student_name` | string | 是 | — |
| `targets[].signed_at` | string (date-time) / null | 否 | — |
| `targets[].arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `targets[].distance_m` | integer / null | 否 | — |
| `targets[].on_leave` | boolean | 否 | 默认：`false` |
| `targets[].status` | string | 否 | 默认：`""` |
| `targets[].photo_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 提前结束签到（班委及以上）

```http
POST /api/checkins/{checkin_id}/close
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `target_count` | integer | 否 | 默认：`0` |
| `signed_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `scope_label` | string | 否 | 范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）；默认：`""` |
| `remark` | string | 否 | 默认：`""` |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `created_by_no` | string | 否 | 默认：`""` |
| `closed_at` | string (date-time) / null | 否 | — |
| `finalized_at` | string (date-time) / null | 否 | — |
| `can_extend` | boolean | 否 | 正常时段内是否允许延长；默认：`false` |
| `attendance_record_id` | integer / null | 否 | — |
| `targets` | CheckinTargetResponse[] | 否 | — |
| `targets[].student_no` | string | 是 | — |
| `targets[].student_name` | string | 是 | — |
| `targets[].signed_at` | string (date-time) / null | 否 | — |
| `targets[].arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `targets[].distance_m` | integer / null | 否 | — |
| `targets[].on_leave` | boolean | 否 | 默认：`false` |
| `targets[].status` | string | 否 | 默认：`""` |
| `targets[].photo_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 延长签到截止时间 5 分钟（班委及以上）

```http
POST /api/checkins/{checkin_id}/extend
```

**访问条件：** 班委及以上

正常截止前可反复延长，每次 5 分钟，不设上限；宽限期和迟到期内不允许。

三个边界由 end_at 推导，正常时段延长后记到、迟到和关闭时间整体顺延 5 分钟。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `target_count` | integer | 否 | 默认：`0` |
| `signed_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `scope_label` | string | 否 | 范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）；默认：`""` |
| `remark` | string | 否 | 默认：`""` |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `created_by_no` | string | 否 | 默认：`""` |
| `closed_at` | string (date-time) / null | 否 | — |
| `finalized_at` | string (date-time) / null | 否 | — |
| `can_extend` | boolean | 否 | 正常时段内是否允许延长；默认：`false` |
| `attendance_record_id` | integer / null | 否 | — |
| `targets` | CheckinTargetResponse[] | 否 | — |
| `targets[].student_no` | string | 是 | — |
| `targets[].student_name` | string | 是 | — |
| `targets[].signed_at` | string (date-time) / null | 否 | — |
| `targets[].arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `targets[].distance_m` | integer / null | 否 | — |
| `targets[].on_leave` | boolean | 否 | 默认：`false` |
| `targets[].status` | string | 否 | 默认：`""` |
| `targets[].photo_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 提醒还没签到的同学（班委及以上）

```http
POST /api/checkins/{checkin_id}/remind
```

**访问条件：** 班委及以上

只给还没签到的人发站内信，已签的、范围外的人都不打扰。

和发布时一样，notify 自己会 commit，必须放在这次请求的事务 commit 之后。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 签到详情（班委及以上）

```http
GET /api/checkins/{checkin_id}
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `target_count` | integer | 否 | 默认：`0` |
| `signed_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `scope_label` | string | 否 | 范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）；默认：`""` |
| `remark` | string | 否 | 默认：`""` |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `created_by_no` | string | 否 | 默认：`""` |
| `closed_at` | string (date-time) / null | 否 | — |
| `finalized_at` | string (date-time) / null | 否 | — |
| `can_extend` | boolean | 否 | 正常时段内是否允许延长；默认：`false` |
| `attendance_record_id` | integer / null | 否 | — |
| `targets` | CheckinTargetResponse[] | 否 | — |
| `targets[].student_no` | string | 是 | — |
| `targets[].student_name` | string | 是 | — |
| `targets[].signed_at` | string (date-time) / null | 否 | — |
| `targets[].arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `targets[].distance_m` | integer / null | 否 | — |
| `targets[].on_leave` | boolean | 否 | 默认：`false` |
| `targets[].status` | string | 否 | 默认：`""` |
| `targets[].photo_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 改签到标题（班委及以上）

```http
PATCH /api/checkins/{checkin_id}
```

**访问条件：** 班委及以上

列表的「备注」列显示的、关键词搜索搜的，都是这里改的标题。

标题不能清空：空标题在列表里认不出是哪次签到，也没法搜。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CheckinTitleUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 签到标题，不能为空；最长长度：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `target_count` | integer | 否 | 默认：`0` |
| `signed_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `scope_label` | string | 否 | 范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）；默认：`""` |
| `remark` | string | 否 | 默认：`""` |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `created_by_no` | string | 否 | 默认：`""` |
| `closed_at` | string (date-time) / null | 否 | — |
| `finalized_at` | string (date-time) / null | 否 | — |
| `can_extend` | boolean | 否 | 正常时段内是否允许延长；默认：`false` |
| `attendance_record_id` | integer / null | 否 | — |
| `targets` | CheckinTargetResponse[] | 否 | — |
| `targets[].student_no` | string | 是 | — |
| `targets[].student_name` | string | 是 | — |
| `targets[].signed_at` | string (date-time) / null | 否 | — |
| `targets[].arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `targets[].distance_m` | integer / null | 否 | — |
| `targets[].on_leave` | boolean | 否 | 默认：`false` |
| `targets[].status` | string | 否 | 默认：`""` |
| `targets[].photo_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 删除一次签到（班委及以上）

```http
DELETE /api/checkins/{checkin_id}
```

**访问条件：** 班委及以上

删掉签到本身、签到照片，以及结算时生成的那条考勤记录。

反过来，在考勤列表里删那条生成的考勤也会连这次签到一起删
（见 attendance.delete_attendance），两边都不留指空的数据。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 把某人移出这次签到范围（班委及以上）

```http
DELETE /api/checkins/{checkin_id}/targets/{student_no}
```

**访问条件：** 班委及以上

事后把一个人从这次签到范围里移出，不可恢复。

- 还没结束（含宽限期 / 迟到期）：删掉他的签到目标，他就不能再签；
  已经签过的连同签到记录、照片一起删掉，结算时不会再有这个人；
- 已结算：同时删掉结算生成的那条考勤明细，签到详情与考勤记录的计数、
  「范围」标记一起改成剩余人数；如果签到由本场生成，考勤记录的范围也同步。
  范围标记一律降级成「N人」（「全班/团员/班委」等 → 剩余 N 人，
  本来就是「N人」→「N-1人」）。
- 范围里最后一人不能删除。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `target_count` | integer | 否 | 默认：`0` |
| `signed_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `scope_label` | string | 否 | 范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）；默认：`""` |
| `remark` | string | 否 | 默认：`""` |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `created_by_no` | string | 否 | 默认：`""` |
| `closed_at` | string (date-time) / null | 否 | — |
| `finalized_at` | string (date-time) / null | 否 | — |
| `can_extend` | boolean | 否 | 正常时段内是否允许延长；默认：`false` |
| `attendance_record_id` | integer / null | 否 | — |
| `targets` | CheckinTargetResponse[] | 否 | — |
| `targets[].student_no` | string | 是 | — |
| `targets[].student_name` | string | 是 | — |
| `targets[].signed_at` | string (date-time) / null | 否 | — |
| `targets[].arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `targets[].distance_m` | integer / null | 否 | — |
| `targets[].on_leave` | boolean | 否 | 默认：`false` |
| `targets[].status` | string | 否 | 默认：`""` |
| `targets[].photo_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 打包下载签到照片（班委及以上）

```http
GET /api/checkins/{checkin_id}/photos/export
```

**访问条件：** 班委及以上

把这次签到的照片打成一个 zip：学号_姓名.jpg

为什么要整包下：核对材料时一张张点开太慢，手机上更是十几秒一次。
盘上文件没了的跳过（签到照片会被清理，库里的 photo_file 可能指着旧名字）；
一个都没剩下就明说，别给一个空压缩包让人以为下载失败。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 查看签到照片（班委及以上）

```http
GET /api/checkins/{checkin_id}/targets/{student_no}/photo
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `checkin_id` | path | 是 | integer | — |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 先上传签到照片（需登录且在范围内）

```http
POST /api/checkins/public/{code}/photo
```

**访问条件：** 需登录；需绑定学生档案

选中照片就传上来，不等点「签到」。

在读取请求体前记录上传开始时间；若有仍有效的更早进入凭证，沿用那次资格。
正常截止和配置宽限期内取得资格记到，迟到期内取得资格记迟到；跨阶段上传
不改变仍有效的先前资格。原有5分钟弱网保护从个人取得资格的时刻起计算；过期后仅可在迟到期内续用并记迟到。

不使用 File(...) 参数，避免等请求体收完才记录时间；返回绑定本人和本场签到的
签名令牌，提交签到时再检查资格是否仍有效。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `code` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 学生签到（需登录且在范围内）

```http
POST /api/checkins/public/{code}/sign
```

**访问条件：** 需登录；需绑定学生档案

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `code` | path | 是 | string | — |

### 请求体

媒体类型：`application/x-www-form-urlencoded`；请求体可省略。

模型：`Body_sign_checkin_api_checkins_public__code__sign_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `lat` | number / null | 否 | GCJ-02 纬度 |
| `lng` | number / null | 否 | GCJ-02 经度 |
| `photo_token` | string / null | 否 | 先上传照片拿到的令牌 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CheckinPublicResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `code` | string | 是 | — |
| `mode` | string | 否 | 默认：`"fixed"` |
| `qr_interval` | integer | 否 | 默认：`30` |
| `title` | string | 是 | — |
| `remark` | string | 否 | 默认：`""` |
| `status` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `start_at` | string (date-time) / null | 否 | — |
| `end_at` | string (date-time) | 是 | — |
| `grace_minutes` | integer | 否 | 默认：`0` |
| `late_minutes` | integer | 否 | 默认：`0` |
| `present_until` | string (date-time) / null | 否 | 记到的截止边界（含配置宽限）；提前结束时为提前结束时刻 |
| `close_at` | string (date-time) / null | 否 | 关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算 |
| `require_photo` | boolean | 否 | 默认：`false` |
| `camera_only` | boolean | 否 | 默认：`true` |
| `location` | CheckinLocationResponse / null | 否 | — |
| `location.lat` | number | 是 | — |
| `location.lng` | number | 是 | — |
| `location.radius_m` | integer | 是 | — |
| `location.name` | string | 否 | 默认：`""` |
| `target_count` | integer | 否 | 默认：`0` |
| `link` | string | 否 | 默认：`""` |
| `is_login` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_sign` | boolean | 否 | 默认：`false` |
| `scan_required` | boolean | 否 | 默认：`false` |
| `grace_until` | string (date-time) / null | 否 | 已有进入凭证的弱网保护终点，与新增宽限期独立 |
| `signed_at` | string (date-time) / null | 否 | — |
| `arrival_at` | string (date-time) / null | 否 | 本次提交采用的有效进入或上传资格时间 |
| `my_status` | string | 否 | 本人最终考勤：present、late、leave、absent；人工更正优先，无记录时为空；默认：`""` |
| `sign_status` | string | 否 | 当前仍有效的资格对应 present 或 late，实际结果以提交响应为准；默认：`""` |
| `my_distance_m` | integer / null | 否 | — |
| `on_leave` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)
