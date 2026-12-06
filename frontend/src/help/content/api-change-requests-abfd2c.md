# API · 修改申请

[返回 API 总览](api) · 6 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 申请列表（班委及以上）

```http
GET /api/change-requests
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string / null | pending&#124;approved&#124;rejected，不传为全部 |
| `keyword` | query | 否 | string / null | 按提交人姓名或学号模糊搜索 |
| `start` | query | 否 | string (date) / null | 提交日期起始，含当天 |
| `end` | query | 否 | string (date) / null | 提交日期结束，含当天 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ChangeRequestResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].student_no` | string | 是 | — |
| `[].student_name` | string | 是 | — |
| `[].changes` | object | 是 | — |
| `[].status` | string | 是 | — |
| `[].reason` | string / null | 否 | — |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].reviewed_at` | string (date-time) / null | 否 | — |
| `[].reviewer_name` | string / null | 否 | — |
| `[].current` | object | 否 | 默认：`{}` |
| `[].sensitive_hidden` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 提交信息修改申请

```http
POST /api/change-requests
```

**访问条件：** 需登录；需绑定学生档案

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ChangeRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `changes` | object | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `current` | object | 否 | 默认：`{}` |
| `sensitive_hidden` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 我的申请记录

```http
GET /api/change-requests/me
```

**访问条件：** 需登录；需绑定学生档案

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ChangeRequestResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].student_no` | string | 是 | — |
| `[].student_name` | string | 是 | — |
| `[].changes` | object | 是 | — |
| `[].status` | string | 是 | — |
| `[].reason` | string / null | 否 | — |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].reviewed_at` | string (date-time) / null | 否 | — |
| `[].reviewer_name` | string / null | 否 | — |
| `[].current` | object | 否 | 默认：`{}` |
| `[].sensitive_hidden` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 审核时对照用的照片（班委及以上）

```http
GET /api/change-requests/{request_id}/photo
```

**访问条件：** 班委及以上

给审核页并排展示「原图 / 新图」用。

新照片在通过之前只躺在这条申请的 changes 里（还没写进学生表），
所以取不到 —— 拿 GET /api/students/{id}/photo 来取的话，两个方向都是旧图。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `request_id` | path | 是 | integer | — |
| `side` | query | 否 | string | old=学生当前的照片，new=申请里上传的新照片；默认：`"new"` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 通过申请

```http
POST /api/change-requests/{request_id}/approve
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `request_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ChangeRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `changes` | object | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `current` | object | 否 | 默认：`{}` |
| `sensitive_hidden` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 驳回申请

```http
POST /api/change-requests/{request_id}/reject
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `request_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`RejectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 驳回理由；最长长度：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ChangeRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `changes` | object | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `current` | object | 否 | 默认：`{}` |
| `sensitive_hidden` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---
