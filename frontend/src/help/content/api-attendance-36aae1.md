# API · 考勤记录

[返回 API 总览](api) · 19 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 预览或下载本场考勤签字记录 PDF（仅管理员）

```http
GET /api/attendance/{record_id}/pdf
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `record_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | 默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/pdf`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 统计周期内全勤名单（班委及以上）

```http
GET /api/attendance/full-attendance
```

**访问条件：** 班委及以上

按周期汇总全勤人员

只统计已经落在考勤明细里的记录；签到在结算后同样会生成考勤明细，
未结算的签到不参与。一个人只要在周期内被点到过，且每次状态都在
「到 / 迟到（可选）/ 请假（可选）」范围内，就算全勤。

**没勾「请假算全勤」时，这个周期内请过假的人一律不算全勤 —— 哪怕他一次都没被点到。**
这是「全勤」这两个字的字面意思：请假本身就不是「全勤」的一部分，
只是很多人愿意通融才做成可选项。两种漏算都在这里兜住：
- 被点到过、每次都答「到」，但周期里另有一段已批准请假（正好赶在没点名的日子）；
- 周期里压根没被点到过，却挂着一段已批准请假。
第二种原本就不会出现在名单里（没有明细行），但口径上要说清，免得以后有人
改成「按花名册遍历」时把它漏掉。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `start` | query | 否 | string (date) / null | 起始日期，含当天 |
| `end` | query | 否 | string (date) / null | 结束日期，含当天 |
| `late_counts` | query | 否 | boolean | 迟到是否算全勤；默认：`true` |
| `leave_counts` | query | 否 | boolean | 请假是否算全勤；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FullAttendanceResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `start_date` | string (date) / null | 否 | — |
| `end_date` | string (date) / null | 否 | — |
| `total_records` | integer | 否 | 默认：`0` |
| `checked_students` | integer | 否 | 默认：`0` |
| `items` | FullAttendanceStudent[] | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].name` | string | 是 | — |
| `items[].late_count` | integer | 否 | 默认：`0` |
| `items[].leave_count` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 解析考勤 Excel（班委及以上）

```http
POST /api/attendance/import/preview
```

**访问条件：** 班委及以上

支持场次宽表、表名称行、日期/时间行和本系统导出明细；原名保留，日期可修改。

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_preview_attendance_import_api_attendance_import_preview_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceImportPreviewResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | — |
| `filename` | string | 是 | — |
| `sheet_name` | string | 是 | — |
| `sessions` | AttendanceImportSessionPreview[] | 是 | — |
| `sessions[].key` | string | 是 | — |
| `sessions[].title` | string | 是 | — |
| `sessions[].occurred_at` | string (date-time) / null | 否 | 解析出的场次时间；仅日期默认18:00，未识别为空 |
| `rows` | AttendanceImportRowPreview[] | 是 | — |
| `rows[].row` | integer | 是 | — |
| `rows[].student_no` | string | 是 | — |
| `rows[].name` | string | 是 | — |
| `rows[].values` | object | 是 | — |
| `warnings` | string[] | 否 | — |

[通用认证与错误处理](api)

---

## 确认导入考勤（班委及以上）

```http
POST /api/attendance/import/confirm
```

**访问条件：** 班委及以上

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`AttendanceImportConfirm`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | — |
| `sessions` | AttendanceImportSessionTime[] | 是 | — |
| `sessions[].key` | string | 是 | — |
| `sessions[].title` | string / null | 否 | 预览阶段修改的场次名，不传则沿用原名 |
| `sessions[].occurred_at` | string (date-time) | 是 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceImportResult`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `records_created` | integer | 是 | — |
| `items_created` | integer | 是 | — |
| `skipped_sessions` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 导出考勤记录（班委及以上）

```http
GET /api/attendance/export
```

**访问条件：** 班委及以上

点开导出必须同时拿到点名与签到两种记录，各占一个工作表。

两种导出方式：

- 传了 `record_ids` / `checkin_ids`：只导勾选的记录（另一个页签就空着）；
- 没传：按日期与关键词导出「当前筛选结果」，关键词对点名查备注、
  对签到查标题，和列表页的口径完全一致。

签到结算出来的那几条本来就在「考勤记录」里（和点名记录同表），
这里再单列一张「签到记录」，把本人签到时间、距离和请假情况也带上，
核对时不用两个页签来回翻。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `start` | query | 否 | string (date) / null | 起始日期，含当天 |
| `end` | query | 否 | string (date) / null | 结束日期，含当天 |
| `keyword` | query | 否 | string / null | 按点名备注或签到标题模糊搜索 |
| `record_ids` | query | 否 | integer[] | 只导出选中的点名记录；默认：`[]` |
| `checkin_ids` | query | 否 | integer[] | 只导出选中的签到；默认：`[]` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 导出单次点名明细（班委及以上）

```http
GET /api/attendance/{record_id}/export
```

**访问条件：** 班委及以上

只导这一次点名：抬头说明这场是谁点的、应到多少、各状态几人，下面是逐人明细

列表页那个 `/export` 是「一次导出很多条、两个页签」；核对单场时用这个，
打开就是一张能直接发出去的表。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `record_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 导出单次签到明细（班委及以上）

```http
GET /api/attendance/checkin/{checkin_id}/export
```

**访问条件：** 班委及以上

只导这一次签到：谁签了、几点签的、离地点多远、最终算出什么出勤状态

有照片时返回 **zip**（`签到明细.xlsx` + `照片/学号_姓名.后缀`），和收集
「导出含文件」是同一套做法：表格单元格写包内相对路径，解开就对得上。
照片一张都没有时仍是裸 xlsx，照片列退回「有 / 空」，不逼人去解压。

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

## 点名与签到记录汇总（班委及以上）

```http
GET /api/attendance/overview
```

**访问条件：** 班委及以上

点名与签到合成一张列表，按时间倒序排

关键词对点名查备注、对签到查标题 —— 两边能用来认出这次记录的那句话
不是同一个字段，但都是用户记得住的那句。两类数据量都是班级级，
合并后在内存里排序、分页就够了，不必依赖 UNION。

签到结算后不再新冒出一条「点名」行：这次签到本身那一行直接换成
标准格式的人数字段，一次签到始终只占一行。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `start` | query | 否 | string (date) / null | 起始日期，含当天 |
| `end` | query | 否 | string (date) / null | 结束日期，含当天 |
| `keyword` | query | 否 | string / null | 按点名备注或签到标题模糊搜索 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceOverviewResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | AttendanceOverviewItem[] | 是 | — |
| `items[].type` | string | 是 | attendance / import / checkin |
| `items[].id` | integer | 是 | — |
| `items[].date` | string (date) | 是 | — |
| `items[].time` | string (date-time) / null | 否 | — |
| `items[].title` | string | 否 | 默认：`""` |
| `items[].scope_label` | string | 否 | 默认：`""` |
| `items[].operator_name` | string | 否 | 默认：`""` |
| `items[].operator_no` | string | 否 | 默认：`""` |
| `items[].remark` | string | 否 | 默认：`""` |
| `items[].total` | integer | 否 | 默认：`0` |
| `items[].present` | integer | 否 | 默认：`0` |
| `items[].late` | integer | 否 | 迟到，实到 = present + late；默认：`0` |
| `items[].leave` | integer | 否 | 默认：`0` |
| `items[].absent` | integer | 否 | 默认：`0` |
| `items[].mode` | string | 否 | 默认：`"fixed"` |
| `items[].qr_interval` | integer | 否 | 默认：`30` |
| `items[].status` | string | 否 | 默认：`""` |
| `items[].start_at` | string (date-time) / null | 否 | — |
| `items[].end_at` | string (date-time) / null | 否 | — |
| `items[].grace_minutes` | integer | 否 | 默认：`0` |
| `items[].late_minutes` | integer | 否 | 默认：`0` |
| `items[].present_until` | string (date-time) / null | 否 | — |
| `items[].close_at` | string (date-time) / null | 否 | — |
| `items[].target_count` | integer | 否 | 默认：`0` |
| `items[].signed_count` | integer | 否 | 默认：`0` |
| `items[].link` | string | 否 | 默认：`""` |
| `items[].require_photo` | boolean | 否 | 默认：`false` |
| `items[].location` | object / null | 否 | — |

[通用认证与错误处理](api)

---

## 批量删除点名与签到记录（班委及以上）

```http
POST /api/attendance/batch-delete
```

**访问条件：** 班委及以上

一次删掉勾选的记录。

- 签到：连它的 targets、照片、结算生成的考勤一起删，链接随即失效；
- 点名：连明细一起删；
- 勾了签到生成的考勤却没勾那次签到：把身后的签到也一起删，
  否则会留下指空的签到，那条考勤也会变成删不得的历史记录。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`AttendanceBatchDelete`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `record_ids` | integer[] | 否 | 考勤记录 id |
| `checkin_ids` | integer[] | 否 | 签到 id |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 考勤记录列表（班委及以上）

```http
GET /api/attendance
```

**访问条件：** 班委及以上

列表只带聚合计数，不带明细（明细走 GET /{record_id}）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `start` | query | 否 | string (date) / null | 起始日期，含当天 |
| `end` | query | 否 | string (date) / null | 结束日期，含当天 |
| `keyword` | query | 否 | string / null | 按备注模糊搜索 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | AttendanceRecordResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].call_date` | string (date) | 是 | — |
| `items[].scope` | string | 是 | — |
| `items[].scope_label` | string | 否 | 发起时确定的范围标记；仅在事后把某人移出范围时改成剩余 N 人，其余名单变化不重算；默认：`""` |
| `items[].called_at` | string (date-time) / null | 否 | — |
| `items[].operator_no` | string | 否 | 默认：`""` |
| `items[].operator_name` | string | 否 | 默认：`""` |
| `items[].remark` | string | 否 | 这次点名的一句话备注，空串 = 没写；默认：`""` |
| `items[].total` | integer | 否 | 应到；默认：`0` |
| `items[].present` | integer | 否 | 默认：`0` |
| `items[].late` | integer | 否 | 迟到（只能由班委/管理员手动标记）；默认：`0` |
| `items[].leave` | integer | 否 | 默认：`0` |
| `items[].absent` | integer | 否 | 默认：`0` |
| `items[].items` | AttendanceItemResponse[] | 否 | — |
| `items[].items[].student_no` | string | 是 | — |
| `items[].items[].student_name` | string | 是 | — |
| `items[].items[].status` | string | 是 | — |

[通用认证与错误处理](api)

---

## 上报一次点名（班委及以上）

```http
POST /api/attendance
```

**访问条件：** 班委及以上

点名结束后把每个人的状态落库

权限沿用列表接口的 committee_required：看得到名单的人才点得了名。
同时写一条操作日志（action=点名）—— 「谁在什么时候点了谁的名」这件事
仍然是操作日志的价值所在，只是现在明细也有地方存了。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`AttendanceCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `schedule` | ScheduleOccurrenceRef / null | 否 | 可选关联一条具体日程 |
| `schedule.schedule_id` | integer | 是 | 关联日程模板ID；须大于：`0.0` |
| `schedule.instance_date` | string (date) | 是 | 关联的具体发生日期，重复日程只关联这一次 |
| `scope` | string | 是 | 点名范围：全班 / 男生 / 女生 / 共青团员；最长长度：`10` |
| `remark` | string | 否 | 本次点名标题，可空；默认：`""`；最长长度：`200` |
| `records` | AttendanceItemIn[] | 是 | 被点到的每个人；最少项数：`1` |
| `records[].student_no` | string | 是 | 学号；最长长度：`20` |
| `records[].name` | string | 否 | 姓名；默认：`""`；最长长度：`50` |
| `records[].status` | string | 是 | present/absent/leave；格式：`^(present&#124;absent&#124;leave)$` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceRecordResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `call_date` | string (date) | 是 | — |
| `scope` | string | 是 | — |
| `scope_label` | string | 否 | 发起时确定的范围标记；仅在事后把某人移出范围时改成剩余 N 人，其余名单变化不重算；默认：`""` |
| `called_at` | string (date-time) / null | 否 | — |
| `operator_no` | string | 否 | 默认：`""` |
| `operator_name` | string | 否 | 默认：`""` |
| `remark` | string | 否 | 这次点名的一句话备注，空串 = 没写；默认：`""` |
| `total` | integer | 否 | 应到；默认：`0` |
| `present` | integer | 否 | 默认：`0` |
| `late` | integer | 否 | 迟到（只能由班委/管理员手动标记）；默认：`0` |
| `leave` | integer | 否 | 默认：`0` |
| `absent` | integer | 否 | 默认：`0` |
| `items` | AttendanceItemResponse[] | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].status` | string | 是 | — |

[通用认证与错误处理](api)

---

## 补点：把新一轮结果并进同一场点名（班委及以上）

```http
POST /api/attendance/{record_id}/records
```

**访问条件：** 班委及以上

「重点无应答」「重点全部」都走这里，而不是再 POST 一条新记录

同一个人后一轮的结果覆盖前一轮：只改状态、不新增明细行，所以
一场点名在列表里始终只占一行，应到人数也不会因为补点翻倍。
请求里没提到的人维持原状态（例如自动请假的人仍留在明细里）。

`removed` 是点名时按「不涉及」挪出范围的人：他们要从本场明细里删掉，
此后这一场就跟他们没关系了（不算应到、不算无应答）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `record_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`AttendanceMerge`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `records` | AttendanceItemIn[] | 否 | 这一轮点到的人 |
| `records[].student_no` | string | 是 | 学号；最长长度：`20` |
| `records[].name` | string | 否 | 姓名；默认：`""`；最长长度：`50` |
| `records[].status` | string | 是 | present/absent/leave；格式：`^(present&#124;absent&#124;leave)$` |
| `removed` | string[] | 否 | 要从本场移除的学号 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceRecordResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `call_date` | string (date) | 是 | — |
| `scope` | string | 是 | — |
| `scope_label` | string | 否 | 发起时确定的范围标记；仅在事后把某人移出范围时改成剩余 N 人，其余名单变化不重算；默认：`""` |
| `called_at` | string (date-time) / null | 否 | — |
| `operator_no` | string | 否 | 默认：`""` |
| `operator_name` | string | 否 | 默认：`""` |
| `remark` | string | 否 | 这次点名的一句话备注，空串 = 没写；默认：`""` |
| `total` | integer | 否 | 应到；默认：`0` |
| `present` | integer | 否 | 默认：`0` |
| `late` | integer | 否 | 迟到（只能由班委/管理员手动标记）；默认：`0` |
| `leave` | integer | 否 | 默认：`0` |
| `absent` | integer | 否 | 默认：`0` |
| `items` | AttendanceItemResponse[] | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].status` | string | 是 | — |

[通用认证与错误处理](api)

---

## 我的考勤情况（学生本人）

```http
GET /api/attendance/mine
```

**访问条件：** 需登录；需绑定学生档案

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`MyAttendanceListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | MyAttendanceItem[] | 是 | — |
| `items[].type` | string | 是 | attendance / checkin |
| `items[].id` | integer | 是 | — |
| `items[].occurred_at` | string (date-time) / null | 否 | — |
| `items[].title` | string | 否 | 默认：`""` |
| `items[].category` | string | 否 | 点名 / 签到；默认：`""` |
| `items[].scope` | string | 否 | 全班 / 团员 / 班委 / N人；默认：`""` |
| `items[].status` | string | 否 | present/late/leave/absent/pending/unsigned；默认：`""` |
| `items[].status_label` | string | 否 | 到 / 迟到 / 请假 / 无应答 / 未签到 / 未开始；默认：`""` |

[通用认证与错误处理](api)

---

## 某个学生的考勤情况（班委及以上）

```http
GET /api/attendance/student/{student_id}
```

**访问条件：** 班委及以上

学生详情卡片里的「考勤情况」，内容与学生端自己看到的一致

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`MyAttendanceListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | MyAttendanceItem[] | 是 | — |
| `items[].type` | string | 是 | attendance / checkin |
| `items[].id` | integer | 是 | — |
| `items[].occurred_at` | string (date-time) / null | 否 | — |
| `items[].title` | string | 否 | 默认：`""` |
| `items[].category` | string | 否 | 点名 / 签到；默认：`""` |
| `items[].scope` | string | 否 | 全班 / 团员 / 班委 / N人；默认：`""` |
| `items[].status` | string | 否 | present/late/leave/absent/pending/unsigned；默认：`""` |
| `items[].status_label` | string | 否 | 到 / 迟到 / 请假 / 无应答 / 未签到 / 未开始；默认：`""` |

[通用认证与错误处理](api)

---

## 考勤详情（班委及以上）

```http
GET /api/attendance/{record_id}
```

**访问条件：** 班委及以上

带明细，供「查看明细 / 改状态」的对话框用

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `record_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceRecordResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `call_date` | string (date) | 是 | — |
| `scope` | string | 是 | — |
| `scope_label` | string | 否 | 发起时确定的范围标记；仅在事后把某人移出范围时改成剩余 N 人，其余名单变化不重算；默认：`""` |
| `called_at` | string (date-time) / null | 否 | — |
| `operator_no` | string | 否 | 默认：`""` |
| `operator_name` | string | 否 | 默认：`""` |
| `remark` | string | 否 | 这次点名的一句话备注，空串 = 没写；默认：`""` |
| `total` | integer | 否 | 应到；默认：`0` |
| `present` | integer | 否 | 默认：`0` |
| `late` | integer | 否 | 迟到（只能由班委/管理员手动标记）；默认：`0` |
| `leave` | integer | 否 | 默认：`0` |
| `absent` | integer | 否 | 默认：`0` |
| `items` | AttendanceItemResponse[] | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].status` | string | 是 | — |

[通用认证与错误处理](api)

---

## 写某次点名的备注（班委及以上）

```http
PATCH /api/attendance/{record_id}
```

**访问条件：** 班委及以上

给这一次点名补一句话说明，例如「学院临时集合，迟到 5 人」。

整条替换、传空即清掉，所以不另开「删除备注」的接口。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `record_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`AttendanceRemarkUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `remark` | string | 否 | 备注，空串表示清掉；默认：`""`；最长长度：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceRecordResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `call_date` | string (date) | 是 | — |
| `scope` | string | 是 | — |
| `scope_label` | string | 否 | 发起时确定的范围标记；仅在事后把某人移出范围时改成剩余 N 人，其余名单变化不重算；默认：`""` |
| `called_at` | string (date-time) / null | 否 | — |
| `operator_no` | string | 否 | 默认：`""` |
| `operator_name` | string | 否 | 默认：`""` |
| `remark` | string | 否 | 这次点名的一句话备注，空串 = 没写；默认：`""` |
| `total` | integer | 否 | 应到；默认：`0` |
| `present` | integer | 否 | 默认：`0` |
| `late` | integer | 否 | 迟到（只能由班委/管理员手动标记）；默认：`0` |
| `leave` | integer | 否 | 默认：`0` |
| `absent` | integer | 否 | 默认：`0` |
| `items` | AttendanceItemResponse[] | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].status` | string | 是 | — |

[通用认证与错误处理](api)

---

## 删除一条考勤记录（班委及以上）

```http
DELETE /api/attendance/{record_id}
```

**访问条件：** 班委及以上

整条删掉（含明细）。点错范围、重复上报时用

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `record_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 改某人状态（班委及以上）

```http
PATCH /api/attendance/{record_id}/items/{student_no}
```

**访问条件：** 班委及以上

当场点名难免点错，事后要能改回来

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `record_id` | path | 是 | integer | — |
| `student_no` | path | 是 | string | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`AttendanceItemUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `status` | string | 是 | 格式：`^(present&#124;absent&#124;leave&#124;late)$` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceRecordResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `call_date` | string (date) | 是 | — |
| `scope` | string | 是 | — |
| `scope_label` | string | 否 | 发起时确定的范围标记；仅在事后把某人移出范围时改成剩余 N 人，其余名单变化不重算；默认：`""` |
| `called_at` | string (date-time) / null | 否 | — |
| `operator_no` | string | 否 | 默认：`""` |
| `operator_name` | string | 否 | 默认：`""` |
| `remark` | string | 否 | 这次点名的一句话备注，空串 = 没写；默认：`""` |
| `total` | integer | 否 | 应到；默认：`0` |
| `present` | integer | 否 | 默认：`0` |
| `late` | integer | 否 | 迟到（只能由班委/管理员手动标记）；默认：`0` |
| `leave` | integer | 否 | 默认：`0` |
| `absent` | integer | 否 | 默认：`0` |
| `items` | AttendanceItemResponse[] | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].status` | string | 是 | — |

[通用认证与错误处理](api)

---

## 把某人移出这次考勤范围（班委及以上）

```http
DELETE /api/attendance/{record_id}/items/{student_no}
```

**访问条件：** 班委及以上

事后把人从这次考勤范围里移出：删除他的明细行，并把范围标记改成剩余人数

和「改状态为无应答/请假」不同：那是把结果改了，这还是本人不在本次应到范围内。
不可恢复；范围标记一律降级成「N人」（「全班/团员/班委」等 → 剩余 N 人，
本来就是「N人」→「N-1人」），否则删了人还写着「全班」。
范围里最后一人不能删除。签到结算生成的那条考勤要从签到接口移出
（那边还要同步删签到目标），这里拦住。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `record_id` | path | 是 | integer | — |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AttendanceRecordResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `call_date` | string (date) | 是 | — |
| `scope` | string | 是 | — |
| `scope_label` | string | 否 | 发起时确定的范围标记；仅在事后把某人移出范围时改成剩余 N 人，其余名单变化不重算；默认：`""` |
| `called_at` | string (date-time) / null | 否 | — |
| `operator_no` | string | 否 | 默认：`""` |
| `operator_name` | string | 否 | 默认：`""` |
| `remark` | string | 否 | 这次点名的一句话备注，空串 = 没写；默认：`""` |
| `total` | integer | 否 | 应到；默认：`0` |
| `present` | integer | 否 | 默认：`0` |
| `late` | integer | 否 | 迟到（只能由班委/管理员手动标记）；默认：`0` |
| `leave` | integer | 否 | 默认：`0` |
| `absent` | integer | 否 | 默认：`0` |
| `items` | AttendanceItemResponse[] | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].status` | string | 是 | — |

[通用认证与错误处理](api)
