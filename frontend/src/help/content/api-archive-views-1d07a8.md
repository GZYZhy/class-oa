# API · 档案查看

[返回 API 总览](api) · 5 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 完整档案查看申请列表（仅管理员）

```http
GET /api/archive-views/requests
```

**访问条件：** 管理员

审批用的列表。待审的排前面，其余按时间倒序

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string / null | 按状态筛选：pending / approved / rejected |
| `keyword` | query | 否 | string / null | 按提交人姓名或学号模糊搜索 |
| `start` | query | 否 | string (date) / null | 提交日期起始，含当天 |
| `end` | query | 否 | string (date) / null | 提交日期结束，含当天 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ArchiveViewRequestListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | ArchiveViewRequestResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].student_id` | integer | 是 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].applicant_no` | string | 是 | — |
| `items[].applicant_name` | string | 是 | — |
| `items[].status` | string | 是 | — |
| `items[].reason` | string / null | 否 | — |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].reviewed_at` | string (date-time) / null | 否 | — |
| `items[].reviewer_name` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 申请查看完整档案（班委及以上）

```http
POST /api/archive-views/requests
```

**访问条件：** 班委及以上

班委申请看某个学生的完整档案，等管理员批

同一个学生对同一个申请人只留一条有效的：待审的不许重复提交，批下来还没过期的
也不必再申请（否则自己反复申请就能把有效期无限往后滚）。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ArchiveViewRequestCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_id` | integer | 是 | 被查看档案的学生 ID |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ArchiveViewRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `applicant_no` | string | 是 | — |
| `applicant_name` | string | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 我对某学生完整档案的状态（班委及以上）

```http
GET /api/archive-views/status/{student_id}
```

**访问条件：** 班委及以上

详情页「申请查看完整档案」按钮的状态

管理员不用申请：状态直接是 approved。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ArchiveViewStatusResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `status` | string | 是 | — |
| `expires_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 通过完整档案查看申请（仅管理员）

```http
POST /api/archive-views/requests/{request_id}/approve
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `request_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ArchiveViewRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `applicant_no` | string | 是 | — |
| `applicant_name` | string | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 驳回完整档案查看申请（仅管理员）

```http
POST /api/archive-views/requests/{request_id}/reject
```

**访问条件：** 管理员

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

媒体类型：`application/json`；模型：`ArchiveViewRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `applicant_no` | string | 是 | — |
| `applicant_name` | string | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |

[通用认证与错误处理](api)

---
