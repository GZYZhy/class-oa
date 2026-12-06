# API · 文件公开

[返回 API 总览](api) · 4 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 文件列表（按发布时间降序）

```http
GET /api/announcements
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `keyword` | query | 否 | string / null | 按标题或文号模糊搜索 |
| `start_date` | query | 否 | string / null | 发布时间起始（YYYY-MM-DD） |
| `end_date` | query | 否 | string / null | 发布时间截止（YYYY-MM-DD） |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AnnouncementResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].doc_number` | string / null | 否 | — |
| `[].publish_date` | string (date) | 是 | — |
| `[].file_path` | string | 是 | — |
| `[].file_name` | string / null | 否 | — |
| `[].publisher` | string / null | 否 | — |
| `[].is_public` | boolean | 否 | 默认：`true` |
| `[].view_count` | integer | 否 | 默认：`0` |
| `[].created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 上传PDF并发布公告（班委及以上）

```http
POST /api/announcements
```

**访问条件：** 班委及以上

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_upload_announcement_api_announcements_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 文件标题 |
| `doc_number` | string | 否 | 文号；默认：`""` |
| `publish_date` | string (date) | 是 | 发布时间 |
| `is_public` | boolean | 否 | 是否向班委以外公开；默认：`true` |
| `file` | string | 是 | PDF 文件 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AnnouncementResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `title` | string | 是 | — |
| `doc_number` | string / null | 否 | — |
| `publish_date` | string (date) | 是 | — |
| `file_path` | string | 是 | — |
| `file_name` | string / null | 否 | — |
| `publisher` | string / null | 否 | — |
| `is_public` | boolean | 否 | 默认：`true` |
| `view_count` | integer | 否 | 默认：`0` |
| `created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 查看/下载公告文件（需登录）

```http
GET /api/announcements/file/{file_name}
```

**访问条件：** 需登录

按文件名下发 PDF；只取文件名，杜绝路径穿越

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `file_name` | path | 是 | string | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 删除公告（班委及以上）

```http
DELETE /api/announcements/{announcement_id}
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `announcement_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---
