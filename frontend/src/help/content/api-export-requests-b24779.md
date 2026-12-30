# API · 学生信息导出

[返回 API 总览](api) · 9 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 导出字段分组（前端渲染用）

```http
GET /api/export-requests/field-groups
```

**访问条件：** 班委及以上

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 导出申请列表

```http
GET /api/export-requests
```

**访问条件：** 班委及以上

班委能看全部申请列表（只读），管理员能审批。

班委也能看别人的申请（姓名和类型），这样大家知道导出申请的进度，
但只有自己的能下载（下载接口另外做权限控制）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string | 按状态筛选，空=全部；默认：`""` |
| `keyword` | query | 否 | string / null | 按提交人姓名或学号模糊搜索 |
| `start` | query | 否 | string (date) / null | 提交日期起始，含当天 |
| `end` | query | 否 | string (date) / null | 提交日期结束，含当天 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ExportRequestListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | ExportRequestResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].student_id` | integer / null | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].export_type` | string | 是 | — |
| `items[].scope_type` | string | 是 | — |
| `items[].scope_param` | object / null | 否 | — |
| `items[].fields` | string[] / null | 否 | — |
| `items[].photo_types` | string[] / null | 否 | — |
| `items[].pdf_sections` | string[] / null | 否 | — |
| `items[].pdf_section_labels` | string[] / null | 否 | — |
| `items[].reason` | string / null | 否 | — |
| `items[].file_original_name` | string / null | 否 | — |
| `items[].status` | string | 是 | — |
| `items[].reviewer_name` | string / null | 否 | — |
| `items[].reviewer_no` | string / null | 否 | — |
| `items[].reject_reason` | string / null | 否 | — |
| `items[].reviewed_at` | string (date-time) / null | 否 | — |
| `items[].expires_at` | string (date-time) / null | 否 | — |
| `items[].is_expired` | boolean | 否 | 默认：`false` |
| `items[].error_msg` | string / null | 否 | — |
| `items[].created_at` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## 提交导出申请

```http
POST /api/export-requests
```

**访问条件：** 班委及以上

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ExportRequestCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `export_type` | string | 是 | 导出类型：excel_list / pdf_individual / photo_zip |
| `scope_type` | string | 是 | 范围类型：all / filtered / selected / id_range |
| `scope_param` | object / null | 否 | 范围参数（JSON） |
| `fields` | string[] / null | 否 | 导出字段列表（Excel 用） |
| `photo_types` | string[] / null | 否 | 照片类型列表（photo_zip 用） |
| `pdf_sections` | string[] / null | 否 | PDF 包含栏：attendance/dockets/grades/remark |
| `reason` | string | 是 | 申请事由（必填，给审核人看）；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ExportRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer / null | 否 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `export_type` | string | 是 | — |
| `scope_type` | string | 是 | — |
| `scope_param` | object / null | 否 | — |
| `fields` | string[] / null | 否 | — |
| `photo_types` | string[] / null | 否 | — |
| `pdf_sections` | string[] / null | 否 | — |
| `pdf_section_labels` | string[] / null | 否 | — |
| `reason` | string / null | 否 | — |
| `file_original_name` | string / null | 否 | — |
| `status` | string | 是 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewer_no` | string / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `expires_at` | string (date-time) / null | 否 | — |
| `is_expired` | boolean | 否 | 默认：`false` |
| `error_msg` | string / null | 否 | — |
| `created_at` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## 我的导出申请

```http
GET /api/export-requests/mine
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ExportRequestListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | ExportRequestResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].student_id` | integer / null | 否 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].export_type` | string | 是 | — |
| `items[].scope_type` | string | 是 | — |
| `items[].scope_param` | object / null | 否 | — |
| `items[].fields` | string[] / null | 否 | — |
| `items[].photo_types` | string[] / null | 否 | — |
| `items[].pdf_sections` | string[] / null | 否 | — |
| `items[].pdf_section_labels` | string[] / null | 否 | — |
| `items[].reason` | string / null | 否 | — |
| `items[].file_original_name` | string / null | 否 | — |
| `items[].status` | string | 是 | — |
| `items[].reviewer_name` | string / null | 否 | — |
| `items[].reviewer_no` | string / null | 否 | — |
| `items[].reject_reason` | string / null | 否 | — |
| `items[].reviewed_at` | string (date-time) / null | 否 | — |
| `items[].expires_at` | string (date-time) / null | 否 | — |
| `items[].is_expired` | boolean | 否 | 默认：`false` |
| `items[].error_msg` | string / null | 否 | — |
| `items[].created_at` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## 导出申请详情（审批页用）

```http
GET /api/export-requests/{req_id}/detail
```

**访问条件：** 管理员

审批前看清这次导出到底包含谁、导出哪些字段，以及是否越权

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ExportRequestDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `request` | ExportRequestResponse | 是 | — |
| `request.id` | integer | 是 | — |
| `request.student_id` | integer / null | 否 | — |
| `request.student_no` | string | 是 | — |
| `request.student_name` | string | 是 | — |
| `request.export_type` | string | 是 | — |
| `request.scope_type` | string | 是 | — |
| `request.scope_param` | object / null | 否 | — |
| `request.fields` | string[] / null | 否 | — |
| `request.photo_types` | string[] / null | 否 | — |
| `request.pdf_sections` | string[] / null | 否 | — |
| `request.pdf_section_labels` | string[] / null | 否 | — |
| `request.reason` | string / null | 否 | — |
| `request.file_original_name` | string / null | 否 | — |
| `request.status` | string | 是 | — |
| `request.reviewer_name` | string / null | 否 | — |
| `request.reviewer_no` | string / null | 否 | — |
| `request.reject_reason` | string / null | 否 | — |
| `request.reviewed_at` | string (date-time) / null | 否 | — |
| `request.expires_at` | string (date-time) / null | 否 | — |
| `request.is_expired` | boolean | 否 | 默认：`false` |
| `request.error_msg` | string / null | 否 | — |
| `request.created_at` | string (date-time) | 是 | — |
| `students` | ExportTargetStudent[] | 是 | — |
| `students[].student_no` | string | 是 | — |
| `students[].name` | string | 是 | — |
| `fields` | ExportDetailField[] | 是 | — |
| `fields[].prop` | string | 是 | — |
| `fields[].label` | string | 是 | — |
| `field_summary` | string | 是 | — |
| `pdf_sections` | ExportDetailField[] | 否 | 默认：`[]` |
| `pdf_sections[].prop` | string | 是 | — |
| `pdf_sections[].label` | string | 是 | — |
| `sensitive_fields` | ExportDetailField[] | 否 | 默认：`[]` |
| `sensitive_fields[].prop` | string | 是 | — |
| `sensitive_fields[].label` | string | 是 | — |
| `sensitive_notice` | string | 否 | 默认：`""` |
| `total` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 下载已通过的导出文件

```http
GET /api/export-requests/{req_id}/download
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 导出文件哈希（md5 / sha1 / sha256）

```http
GET /api/export-requests/{req_id}/download/hash
```

**访问条件：** 班委及以上

权限、状态和过期口径同下载；只算哈希，不记下载日志、不清理已读

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FileHashResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string | 是 | 原始文件名（下载时的显示名） |
| `size` | integer | 是 | 文件字节数 |
| `md5` | string | 是 | MD5，32 位小写十六进制 |
| `sha1` | string | 是 | SHA-1，40 位小写十六进制 |
| `sha256` | string | 是 | SHA-256，64 位小写十六进制 |

[通用认证与错误处理](api)

---

## 通过导出申请

```http
POST /api/export-requests/{req_id}/approve
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ExportRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer / null | 否 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `export_type` | string | 是 | — |
| `scope_type` | string | 是 | — |
| `scope_param` | object / null | 否 | — |
| `fields` | string[] / null | 否 | — |
| `photo_types` | string[] / null | 否 | — |
| `pdf_sections` | string[] / null | 否 | — |
| `pdf_section_labels` | string[] / null | 否 | — |
| `reason` | string / null | 否 | — |
| `file_original_name` | string / null | 否 | — |
| `status` | string | 是 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewer_no` | string / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `expires_at` | string (date-time) / null | 否 | — |
| `is_expired` | boolean | 否 | 默认：`false` |
| `error_msg` | string / null | 否 | — |
| `created_at` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## 驳回导出申请

```http
POST /api/export-requests/{req_id}/reject
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ExportRejectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 驳回理由；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ExportRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer / null | 否 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `export_type` | string | 是 | — |
| `scope_type` | string | 是 | — |
| `scope_param` | object / null | 否 | — |
| `fields` | string[] / null | 否 | — |
| `photo_types` | string[] / null | 否 | — |
| `pdf_sections` | string[] / null | 否 | — |
| `pdf_section_labels` | string[] / null | 否 | — |
| `reason` | string / null | 否 | — |
| `file_original_name` | string / null | 否 | — |
| `status` | string | 是 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewer_no` | string / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `expires_at` | string (date-time) / null | 否 | — |
| `is_expired` | boolean | 否 | 默认：`false` |
| `error_msg` | string / null | 否 | — |
| `created_at` | string (date-time) | 是 | — |

[通用认证与错误处理](api)
